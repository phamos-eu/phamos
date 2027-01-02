# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Calendars of several people at once (#2481), for the ophice and "Add people" in My Calendar.

SOGo decides what I see: every calendar is read with my own login (`caldav.read_many`), who may see
what is asked and approved in `calendar_access` (#2480). `get_calendars` never waits for Mailcow. It
answers with the five-minute copies there are; a job reads what is missing and sends each calendar
to me, and only to me, over realtime as soon as it is there.

A calendar is named by its mailbox, for a person also the user id. My own is not read here:
`shared_calendar.get_my_calendar` also knows my ERPNext Events. Teams and departments with a mailbox
(#2482) are read like people; they only can't be invited.
"""

from __future__ import annotations

from datetime import datetime

import frappe
import pytz
from frappe import _
from frappe.utils import cint, getdate

from phamos.api import calendar_access, group_calendars, ophice_fog, shared_calendar
from phamos.cockpits.workdays import _employee
from phamos.phamos.hr.holiday_lists import employee_lists
from phamos.mailcow_integration.caldav import read_many, sharing, slot_cache


MAX_PEOPLE = 10
# Event name of the realtime message, see `load_calendars`
EVENT = "people_calendars"
# A job that has not started after this long is not coming; the next question starts another one.
LOADING_SECONDS = 30
# How long a mailbox that did not answer is left alone, unless somebody clicks Refresh.
PAUSE_SECONDS = 60


@frappe.whitelist()
def get_colleagues() -> list[dict]:
	"""Whose calendars I can add, see `calendar_access.shared_calendars`. Asks no mailbox."""
	calendar_access.require_colleagues_calendars()
	return calendar_access.shared_calendars()


@frappe.whitelist()
def get_members(calendar: str) -> dict:
	"""The people of a team or department, for "Show members" in the ophice.

	Returns:
		dict:
		- `people`: calendar, full_name, image, without me, by name; as many as fit beside the team
		- `more`: there are more than that
		- `hidden`: some are left out because I have not met them in the ophice yet (#2090)
	"""
	calendar_access.require_colleagues_calendars()
	group = group_calendars.mailboxes().get(calendar)
	if not group:
		frappe.throw(_("This calendar belongs to no team or department."))
	members = group_calendars.members(group)
	people = [person for person in calendar_access._colleagues() if person.calendar in members]
	known = ophice_fog.known_people()
	met = [person for person in people if known is None or person.calendar in known]
	return {
		"people": [
			{"calendar": person.calendar, "full_name": person.full_name, "image": person.image or ""}
			for person in met[: MAX_PEOPLE - 1]
		],
		"more": len(met) > MAX_PEOPLE - 1,
		"hidden": len(met) < len(people),
	}


@frappe.whitelist()
def get_calendars(calendars: str | list, start: str, end: str, refresh: int = 0) -> dict:
	"""Appointments of colleagues from `start` to `end`, as far as SOGo shows them to me.

	Args:
		calendars: mailboxes, at most ten.
		start, end: "YYYY-MM-DD" in my time zone, both included.
		refresh: 1 reads every calendar again. The copies are still in the answer.

	Returns:
		dict:
		- `people`: one row per calendar in the order asked for, see `_row`. A row with `loading`
		  comes again over realtime, event "people_calendars": {start, end, person: row}.
		- `days_off`: public holidays of any of us in these days, "YYYY-MM-DD".
	"""
	mailbox = calendar_access.require_colleagues_calendars()
	wanted = list(dict.fromkeys(shared_calendar.list_of_people(calendars)))
	if not 1 <= len(wanted) <= MAX_PEOPLE:
		frappe.throw(_("Please choose 1 to {0} people.").format(MAX_PEOPLE))
	first, last = getdate(start), getdate(end)
	span = _span(first, last)

	known = {row.calendar: row for row in calendar_access.shared_calendars()}
	readable = [calendar for calendar in wanted if calendar in known and known[calendar].connected]
	roles = slot_cache.peek_my_roles(readable, mailbox)
	levels = calendar_access.describe_levels(readable, mailbox, roles)

	people, missing = [], []
	for calendar in wanted:
		if calendar not in levels:
			# the same answer for "no such person", "not a colleague" and "no calendar"
			people.append(_row(calendar, known.get(calendar), reason="no_calendar"))
			continue
		copy = slot_cache.peek(calendar, mailbox, *span)
		reason = slot_cache.note(calendar, mailbox, *span)
		if levels[calendar]["level"] == sharing.NONE:
			copy = None
			reason = slot_cache.LOADING if reason == slot_cache.LOADING else "not_shared"
		if reason != slot_cache.LOADING and (cint(refresh) or not (copy or reason)):
			missing.append(calendar)
			reason = slot_cache.LOADING
		people.append(_row(calendar, known[calendar], levels[calendar], copy, reason))

	if missing:
		_start_loading(missing, mailbox, start, end, span)
	return {"people": people, "days_off": _days_off([mailbox, *levels], first, last)}


def load_calendars(calendars: list[str], start: str, end: str):
	"""Job: read these calendars side by side with the session user's login, keep them for five
	minutes and tell the user about each one as soon as it is there."""
	if not calendar_access.shows_colleagues_calendars():
		return
	mailbox = frappe.session.user
	span = _span(getdate(start), getdate(end))
	known = {row.calendar: row for row in calendar_access.shared_calendars()}
	calendars = [calendar for calendar in calendars if calendar in known]

	for calendar, found in read_many.read_many(calendars, mailbox, *span):
		copy = reason = None
		slot_cache.store_my_roles(calendar, mailbox, found.roles)
		if found.error:
			reason = found.error.reason
			# "not shared" is remembered with my rights, and forgotten when the owner approves
			pause = None if reason == "not_shared" else reason
			slot_cache.set_note(calendar, mailbox, *span, pause, PAUSE_SECONDS)
		else:
			copy = slot_cache.store(calendar, mailbox, *span, found.slots)
			slot_cache.set_note(calendar, mailbox, *span, None)
		level = calendar_access.describe_levels([calendar], mailbox, {calendar: found.roles})[calendar]
		row = _row(calendar, known[calendar], level, copy, reason)
		frappe.publish_realtime(EVENT, {"start": start, "end": end, "person": row}, user=mailbox)


def _start_loading(calendars: list[str], mailbox: str, start: str, end: str, span: tuple[str, str]):
	for calendar in calendars:
		slot_cache.set_note(calendar, mailbox, *span, slot_cache.LOADING, LOADING_SECONDS)
	# at the front: somebody is looking at an empty calendar
	frappe.enqueue(
		"phamos.api.people_calendars.load_calendars",
		queue="short",
		at_front=True,
		calendars=calendars,
		start=start,
		end=end,
	)


def _span(first, last) -> tuple[str, str]:
	"""The days as UTC moments, the way `slot_cache` names its copies."""
	begin, finish = shared_calendar.day_range(first, last)
	return begin.astimezone(pytz.UTC).isoformat(), finish.astimezone(pytz.UTC).isoformat()


def _row(calendar: str, person, level: dict | None = None, copy: dict | None = None, reason=None) -> dict:
	"""One person:

	- `calendar`, `full_name`, `image`, `connected`; the last three are empty for an unknown one
	- `colleague`: a person who can be invited, with or without a connected calendar
	- `level`, `complete`, `requested`: see `calendar_access.get_levels`
	- `available`: `entries` are there. Only then a gap can mean "free", and only with `complete`
	- `loading`: more is on its way over realtime
	- `reason` when not available: "not_shared", "no_calendar", "slow", "down", or "not_connected"
	  when it is my own calendar that is not connected
	- `updated_at`, and `entries` like in `get_my_calendar`, with `person` and an id of their own
	"""
	loading = reason == slot_cache.LOADING
	return {
		"calendar": calendar,
		"full_name": person.full_name if person else "",
		"image": (person.image or "") if person else "",
		"colleague": bool(person) and not person.kind,
		"connected": bool(person and person.connected),
		**(level or {"level": None, "complete": False, "requested": False}),
		"available": bool(copy),
		"loading": loading,
		"reason": None if copy or loading else reason,
		"updated_at": _updated_at(copy) if copy else None,
		"entries": [_entry(calendar, slot) for slot in copy["slots"]] if copy else [],
	}


def _entry(calendar: str, slot: dict) -> dict:
	entry = shared_calendar._entry_from_slot(slot, None)
	# two people in one meeting have the same UID
	return {**entry, "id": f"{calendar}:{entry['id']}", "person": calendar}


def _updated_at(copy: dict) -> str:
	return shared_calendar._site_string(datetime.fromtimestamp(copy["read_at"], pytz.UTC))


def _days_off(users: list[str], first, last) -> list[str]:
	"""Public holidays of any of these people. Whose they are is not said."""
	lists = {name for employee in map(_employee, users) if employee for name in employee_lists(employee, first, last)}
	days = frappe.get_all(
		"Holiday",
		filters={
			"parent": ["in", list(lists)],
			"holiday_date": ["between", [first, last]],
			"weekly_off": 0,
		},
		pluck="holiday_date",
	)
	return sorted({day.isoformat() for day in days})
