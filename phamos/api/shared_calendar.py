# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The shared calendar (#2477): what the calendar pages of the cockpits and the ophice read.

Mailcow (SOGo) is the master. Appointments come from there through the five-minute `slot_cache`,
always with the login of the person looking, and are never stored in the database. ERPNext Events
that are not in SOGo are added, so nothing is missing while a calendar is not connected.

My own calendar can be changed (#2483). A new appointment is an Event and goes through its sync. One
that is in Mailcow already is changed there, in its own calendar object and only if nobody else changed
it since it was read; its Event, if there is one, is brought in line in the same step. Whether an
appointment is mine to change is decided here for each call, never taken from the browser.

Who may see whose calendar, and asking for it, is in `calendar_access` (#2480). Several people's
calendars at once are read by `people_calendars` (#2481).
"""

from __future__ import annotations

import re
import uuid
from contextlib import contextmanager
from datetime import datetime, time, timedelta

import frappe
import pytz
import requests
from frappe import _
from frappe.query_builder import DocType
from frappe.utils import cint, escape_html, get_absolute_url, get_datetime, getdate, strip_html

from phamos.api.personal_cockpit import check_app_permission
from phamos.cockpits.workdays import _employee
from phamos.mailcow_integration.caldav import slot_cache
from phamos.mailcow_integration.caldav.client import (
	AppointmentChanged,
	CalendarNotConnected,
	CalendarUnavailable,
)
from phamos.mailcow_integration.caldav.ics import html_to_text
from phamos.mailcow_integration.caldav.ics_change import change_appointment as change_ics
from phamos.mailcow_integration.caldav.ics_read import expand, overlaps, slots_from_ics
from phamos.mailcow_integration.caldav.sync_event import (
	MAX_PLACE,
	PRIVATE_FIELD,
	_event_recurrence_rule,
	find_appointment,
	push_event,
	read_slots,
	remove_appointment,
	replace_appointment,
)
from phamos.mailcow_integration.dav_password import create_app_password
from phamos.mailcow_integration.utils import generate_password, get_mailbox, get_site_timezone


MAX_DAYS = 42
# How long Mailcow may take (seconds), so that the page has its answer within 8.
READ_TIMEOUT = 7
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
EVENT_FIELDS = (
	"name",
	"owner",
	"subject",
	"description",
	"location",
	"starts_on",
	"ends_on",
	"all_day",
	"reference_doctype",
	"reference_docname",
	"repeat_this_event",
	"repeat_on",
	"repeat_till",
	*WEEKDAYS,
	"custom_mailcow_uid",
	"custom_mailcow_synched",
	"custom_mailcow_sync_error",
	PRIVATE_FIELD,
)
# Why an appointment can't be changed here
READ_ONLY = {
	"other": "This appointment is in someone else's calendar.",
	"invitation": "Someone else invited to this appointment. Only they can change it.",
	"repeating": "Repeating appointments can only be changed in SOGo.",
	"record": "This appointment was made from another record. Please change it there.",
	"unavailable": "This appointment can be changed once Mailcow answers again.",
}
# Not allowed in XML: with one of them in a title, SOGo's answers about the whole calendar can't be read
CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
# Event.location is a Data field


@frappe.whitelist()
def get_my_calendar(start: str, end: str, refresh: int = 0) -> dict:
	"""My appointments from `start` to `end` (dates in my time zone, both included).

	Args:
		start, end: "YYYY-MM-DD", at most six weeks.
		refresh: 1 asks Mailcow again instead of using the five-minute copy.

	Returns:
		dict: `entries` in order of time; `available` says whether they include my Mailcow
		calendar, and if not `reason` is "not_connected", "slow" or "down". `updated_at` is the
		time of the Mailcow copy and `sogo_url` my calendar in SOGo; both None without one.
		Of each entry `read_only` says why I can't change it ("other", "invitation", "repeating",
		"record", "unavailable"), None if I can; `etag` is its version, needed to change it;
		`attendees` are the people invited besides me. `event` is my Event behind it and
		`sync_error` why its last change didn't reach Mailcow (`send_again`).
		`sharing` is None while the site doesn't show colleagues' calendars, else `requests` in it
		is the number of people waiting for my answer (`phamos.api.calendar_access`).
		Times are in the site's time zone, like every Frappe datetime.
	"""
	_only_cockpit_users()
	range_start, range_end = day_range(getdate(start), getdate(end))
	mailbox = _my_mailbox()
	slots, read_at, reason = _mailcow_slots(mailbox, range_start, range_end, refresh=cint(refresh))
	entries = _merge(slots, range_start, range_end, mailbox, available=not reason)
	return {
		"entries": sorted(entries, key=lambda e: (e["start"], e["end"], e["title"])),
		"available": not reason,
		"reason": reason,
		"updated_at": _site_string(datetime.fromtimestamp(read_at, pytz.UTC)) if read_at else None,
		"sogo_url": None if reason == "not_connected" else _sogo_url(mailbox),
		"sharing": _sharing(mailbox),
	}


@frappe.whitelist(methods=["POST"])
def connect_my_calendar() -> dict:
	"""Create the app password that lets this site read my own Mailcow calendar.

	Only for the session user's mailbox, so there is no user argument. The password is stored
	encrypted and never returned. A password that still works is kept.
	"""
	_only_cockpit_users()
	mailbox = _my_mailbox()
	if not mailbox:
		frappe.throw(_("Your user has no mailbox to connect."))
	now = datetime.now(pytz.UTC)
	tomorrow = now + timedelta(days=1)
	try:
		read_slots(mailbox, mailbox, now.isoformat(), tomorrow.isoformat(), timeout=READ_TIMEOUT)
	except CalendarNotConnected:
		_create_dav_password(mailbox)
		slot_cache.invalidate(mailbox)
	except CalendarUnavailable:
		frappe.throw(_("Mailcow is not answering. Please try again later."))
	return {"connected": True}


# --- changing my own appointments (#2483) -----------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def create_appointment(key: str, values: str | dict, attendees: str | list | None = None, notify: int = 0) -> dict:
	"""Make a new appointment in my calendar: a Private Event, sent to Mailcow at once.

	Args:
		key: a new UUID made by the page. It becomes the appointment's UID, so the same call sent
			twice makes one appointment.
		values: `title`, `start`, `end`, and optionally `all_day`, `location`, `description`,
			`private`. Times are "YYYY-MM-DD HH:MM:SS" in the site's time zone; for whole days
			`start` and `end` are the first and last day, "YYYY-MM-DD".
		attendees: user ids of colleagues to invite. Mailcow sends the invitations.
		notify: how many people I agreed to invite.

	Returns:
		dict: {"ask": number of people} when that isn't `notify`; nothing was done then. Else `id`
		of the entry and `error`, None once it is in Mailcow. With an error the Event is kept.
	"""
	_only_cockpit_users()
	_my_mailbox_or_throw()
	uid = _uuid(key)
	event = _event_behind(uid)
	if not event:
		values = _clean(values)
		if not {"title", "start"} <= values.keys():
			frappe.throw(_("An appointment needs a title and a time."))
		people = _colleagues_among(list_of_people(attendees))
		if len(people) != cint(notify):
			return {"ask": len(people)}
		event = frappe.new_doc("Event")
		event.update({"event_type": "Private", "send_reminder": 0, "custom_mailcow_uid": uid})
		_put_into_event(event, values)
		for user in people:
			event.append(
				"event_participants",
				{
					"reference_doctype": "User",
					"reference_docname": user,
					"email": user,
					"custom_participation": "Required",
				},
			)
		event.flags.skip_mailcow_push = True  # it is sent below, so the page learns how that went
		event.insert()
	elif event.owner != frappe.session.user:
		_refuse("other")
	return {"id": _event_entry_id(event), "error": push_event(event.name)}


@frappe.whitelist(methods=["POST"])
def change_appointment(uid: str, start: str, changes: str | dict, etag: str = "", notify: int = 0) -> dict:
	"""Change an appointment of my own calendar.

	Args:
		uid, start, etag: from the entry (`get_my_calendar`). An entry that isn't in Mailcow has no etag.
		changes: any of the values of `create_appointment`; `start`, `end` and `all_day` go together.
		notify: how many people I agreed to tell about it. Mailcow sends them the update.

	Returns:
		dict: {"ask": number of people} when that isn't `notify`; nothing was done then. Else the new
		`id` of the entry and `error`, None once it is in Mailcow.

	Raises AppointmentChanged when somebody changed it since it was read, CalendarUnavailable and
	others when it didn't work. Nothing was changed then; only after a timeout Mailcow may still have
	taken the change, and the page learns that when it reads again.
	"""
	_only_cockpit_users()
	mailbox = _my_mailbox_or_throw()
	changes = _clean(changes)
	event = _event_behind(uid)
	if not etag:
		_check_event_only(event)
		people = _invited_by_event(event)
		if len(people) != cint(notify):
			return {"ask": len(people)}
		_put_into_event(event, changes)
		event.flags.skip_mailcow_push = True
		event.save()
		error = push_event(event.name, make_public=changes.get("private") is False)
		return {"id": _event_entry_id(event), "error": error}

	found, slot = _my_appointment(mailbox, uid, start, etag, event)
	people = _others(slot["attendees"], mailbox)
	if len(people) != cint(notify):
		return {"ask": len(people)}
	ics = change_ics(found.ics, _for_ics(changes))
	slot = _only_slot(ics)
	if event:
		_follow_mailcow(event, slot)
	# last: if this fails, the Event is rolled back with the request
	with _reasons_shown():
		replace_appointment(mailbox, found, ics)
	return {"id": _entry_from_slot(slot, event, mailbox)["id"], "error": None}


@frappe.whitelist(methods=["POST"])
def delete_appointment(uid: str, start: str, etag: str = "", notify: int = 0) -> dict:
	"""Delete an appointment of my own calendar, in Mailcow and in ERPNext.

	Arguments, {"ask": …} and AppointmentChanged as in `change_appointment`. Mailcow tells the
	attendees that it is cancelled.
	"""
	_only_cockpit_users()
	mailbox = _my_mailbox_or_throw()
	event = _event_behind(uid)
	if etag:
		found, slot = _my_appointment(mailbox, uid, start, etag, event)
		people = _others(slot["attendees"], mailbox)
	else:
		_check_event_only(event)
		people = _invited_by_event(event) if event.custom_mailcow_synched else []
	if len(people) != cint(notify):
		return {"ask": len(people)}
	if event:
		# only System Managers may delete Events in general; that this one is mine was checked above
		event.flags.skip_mailcow_push = bool(etag)
		event.delete(ignore_permissions=True)
	if etag:
		with _reasons_shown():
			remove_appointment(mailbox, found)
	return {"deleted": True}


@frappe.whitelist(methods=["POST"])
def send_again(event: str, notify: int = 0) -> dict:
	"""Send my Event to Mailcow again after its last change didn't arrive.

	Returns {"ask": number of people} like `create_appointment`, else {"error": reason or None}.
	"""
	_only_cockpit_users()
	_my_mailbox_or_throw()
	# one answer for "not yours" and "doesn't exist"
	if frappe.db.get_value("Event", event, "owner") != frappe.session.user:
		_refuse("other")
	people = _invited_by_event(frappe.get_doc("Event", event))
	if len(people) != cint(notify):
		return {"ask": len(people)}
	return {"error": push_event(event)}


def _my_mailbox_or_throw() -> str:
	mailbox = _my_mailbox()
	if not mailbox:
		frappe.throw(_("Your user has no mailbox to connect."))
	return mailbox


@contextmanager
def _reasons_shown():
	"""Why Mailcow couldn't be read or changed, as a message; else people see "Internal Server Error"."""
	try:
		yield
	except CalendarUnavailable as error:
		frappe.throw(str(error), type(error))


def _refuse(reason: str):
	frappe.throw(_(READ_ONLY[reason]), frappe.PermissionError)


def _uuid(key: str) -> str:
	try:
		return str(uuid.UUID(key))
	except (ValueError, TypeError, AttributeError):
		frappe.throw(_("An appointment needs a title and a time."))


def _clean(values: str | dict) -> dict:
	"""What the page sent, checked and with real types. `start` and `end` are naive site times, or
	dates for whole days."""
	sent = frappe.parse_json(values) or {}
	clean = {}
	for key in ("title", "location", "description"):
		if key in sent:
			text = str(sent[key] or "").replace("\r\n", "\n").replace("\v", "\n").replace("\r", "\n")
			clean[key] = CONTROL_CHARACTERS.sub("", text).strip()
			if key != "description":
				clean[key] = " ".join(clean[key].split())
	if "title" in clean:
		if not clean["title"]:
			frappe.throw(_("Please enter a title."))
	if "private" in sent:
		clean["private"] = bool(cint(sent["private"]))
	if sent.get("start"):
		all_day = bool(cint(sent.get("all_day")))
		read = getdate if all_day else get_datetime
		try:
			start, end = read(sent["start"]), read(sent.get("end") or sent["start"])
		except (ValueError, TypeError, OverflowError):
			frappe.throw(_("An appointment needs a title and a time."))
		if end < start or (end == start and not all_day):
			frappe.throw(_("The end must be after the start."))
		clean.update(start=start, end=end, all_day=all_day)
	return clean


def _for_ics(changes: dict) -> dict:
	"""The same with aware times, as `ics_change` wants them."""
	if "start" not in changes or changes["all_day"]:
		return changes
	site_tz = _site_timezone()
	return {**changes, **{key: site_tz.localize(changes[key]) for key in ("start", "end")}}


def list_of_people(sent: str | list | None) -> list[str]:
	"""User ids or mailboxes as the page sent them, a list or its JSON. Anything else is refused."""
	try:
		people = frappe.parse_json(sent) if sent else []
	except ValueError:
		people = None
	if not isinstance(people, list) or not all(isinstance(person, str) for person in people):
		frappe.throw(_("This list of people is not valid."))
	return people


def _colleagues_among(users: list[str]) -> list[str]:
	from phamos.api.calendar_access import _colleagues  # it needs this module too

	if not users:
		return []
	known = {row.calendar for row in _colleagues()}
	wanted = [user for user in dict.fromkeys(users) if user != frappe.session.user]
	if not set(wanted) <= known:
		frappe.throw(_("Only colleagues can be invited here."))
	return wanted


def _event_behind(uid: str):
	"""The Event of an appointment, whoever owns it; mine first."""
	event = DocType("Event")
	rows = (
		frappe.qb.from_(event)
		.select(event.name, event.owner)
		.where((event.custom_mailcow_uid == uid) | (event.name == uid))
		.run(as_dict=True)
	)
	rows.sort(key=lambda row: row.owner != frappe.session.user)
	return frappe.get_doc("Event", rows[0].name) if rows else None


def _my_appointment(mailbox: str, uid: str, start: str, etag: str, event):
	"""(calendar object, its slot) of an appointment I may change, read from Mailcow just now."""
	near = _site_timezone().localize(get_datetime(start))
	with _reasons_shown():
		found = find_appointment(mailbox, uid, near, etag, timeout=READ_TIMEOUT)
	slot = _only_slot(found.ics, near)
	reason = _why_read_only(slot, event, mailbox)
	if reason:
		_refuse(reason)
	return found, slot


def _only_slot(ics: str, near: datetime | None = None) -> dict:
	"""The slot of an object with one appointment. For a repeating one any date does: it is refused."""
	first, last = (pytz.UTC.localize(datetime(year, 1, 1)) for year in (1971, 2200))
	if near:
		first, last = near - timedelta(days=1), near + timedelta(days=1)
	slots = slots_from_ics(ics, first, last, _site_timezone())
	if not slots:
		raise AppointmentChanged(_("This appointment was changed elsewhere"))
	return slots[0]


def _check_event_only(event):
	"""An Event that isn't in Mailcow is mine to change; one that was sent has to come with its etag."""
	reason = _why_event_read_only(event) if event else None
	if reason:
		_refuse(reason)
	if not event or _was_sent(event):
		raise AppointmentChanged(_("This appointment was changed elsewhere"))


def _why_read_only(slot: dict, event, mailbox: str | None) -> str | None:
	"""Why I can't change an appointment of the calendar `mailbox`, which is mine, or None."""
	if not mailbox:
		return "other"
	reason = _why_event_read_only(event) if event else None
	if reason:
		return reason
	organizer = slot.get("organizer")
	if organizer and organizer != mailbox.lower():
		return "invitation"
	return "repeating" if slot.get("repeating") else None


def _why_event_read_only(event) -> str | None:
	# "[HYBRID-GROUP: …]": one of several proposed times, handled by hybrid_meeting.py
	if event.reference_doctype or "[HYBRID-GROUP: " in (event.description or ""):
		return "record"
	if event.owner != frappe.session.user:
		return "invitation"
	return "repeating" if event.repeat_this_event else None


def _was_sent(event) -> bool:
	return bool(event.custom_mailcow_synched and not event.custom_mailcow_sync_error)


def _others(attendees: list[dict], mailbox: str) -> list[dict]:
	return [person for person in attendees if person["email"] != mailbox.lower()]


def _invited_by_event(event) -> list[str]:
	"""Addresses the sync invites for an Event, see `push_event`."""
	from phamos.mailcow_integration.caldav import sync_event

	invited = sync_event._merge_attendees(
		f"{event.get('custom_attendees_to') or ''}, {event.get('custom_attendees_cc') or ''}",
		sync_event._collect_event_participant_emails(event),
	)
	return [email for email in invited.split(", ") if email and email.lower() != event.owner.lower()]


def _put_into_event(event, values: dict):
	"""Values as `_clean` returns them, into an Event that isn't saved yet."""
	for key, fieldname in (("title", "subject"), ("private", PRIVATE_FIELD)):
		if key in values:
			event.set(fieldname, values[key])
	if values.get("private") and event.event_type == "Public":
		event.event_type = "Private"  # else every user could read the title in ERPNext
	if "location" in values:
		event.location = values["location"][:MAX_PLACE]
	if "description" in values:
		event.description = _html(values["description"])
	if "start" in values:
		event.all_day = int(values["all_day"])
		if values["all_day"]:
			event.starts_on = f"{values['start']} 00:00:00"
			event.ends_on = f"{values['end']} 23:59:59"
		else:
			event.starts_on, event.ends_on = values["start"], values["end"]


def _html(text: str) -> str:
	return "<p>" + "<br>".join(escape_html(line) for line in text.split("\n")) + "</p>" if text else ""


def _follow_mailcow(event, slot: dict):
	"""Bring an Event in line with its appointment in Mailcow, also with earlier changes from there."""
	values = {"title": slot["subject"] or event.subject, "location": slot["location"], "private": slot["private"]}
	if html_to_text(event.description).split() != slot["description"].split():
		values["description"] = slot["description"]
	if slot["all_day"]:
		values.update(all_day=True, start=slot["start_date"], end=slot["end_date"])
	else:
		start, end = (_site_string(datetime.fromisoformat(slot[key])) for key in ("start", "end"))
		values.update(all_day=False, start=start, end=end)
	_put_into_event(event, values)
	event.update(
		{
			"custom_mailcow_uid": slot["uid"],
			"custom_mailcow_synched": 1,
			"custom_mailcow_sync_error": "",
			"custom_mailcow_seq": max(slot["sequence"], cint(event.custom_mailcow_seq)),
		}
	)
	event.flags.skip_mailcow_push = True
	event.save()


def _event_entry_id(event) -> str:
	return f"{event.custom_mailcow_uid or event.name}:{get_datetime(event.starts_on):{DATETIME_FORMAT}}"


# --- who I am -------------------------------------------------------------------------------------


def _only_cockpit_users():
	"""System Users, the same people who may open the Personal Cockpit."""
	if frappe.session.user == "Guest" or not check_app_permission():
		frappe.throw(_("You do not have permission to open the calendar."), frappe.PermissionError)


def _my_mailbox() -> str | None:
	"""The session user's own mailbox; Administrator has none."""
	return None if frappe.session.user in ("Administrator", "Guest") else frappe.session.user


def _sharing(mailbox: str | None) -> dict | None:
	from phamos.api import calendar_access  # it needs this module too

	if not mailbox or not calendar_access.is_switched_on():
		return None
	return {"requests": calendar_access.count_open_requests()}


def day_range(first, last) -> tuple[datetime, datetime]:
	"""These days (dates, both included) as moments in the session user's time zone."""
	if not 1 <= (last - first).days + 1 <= MAX_DAYS:
		frappe.throw(_("Please ask for 1 to {0} days.").format(MAX_DAYS))
	user_tz = _user_timezone()
	return (
		user_tz.localize(datetime.combine(first, time.min)),
		user_tz.localize(datetime.combine(last + timedelta(days=1), time.min)),
	)


def _user_timezone():
	zone = frappe.db.get_value("User", frappe.session.user, "time_zone")
	return pytz.timezone(zone or get_site_timezone())


def _site_timezone():
	return pytz.timezone(get_site_timezone())


def _site_string(moment: datetime) -> str:
	return moment.astimezone(_site_timezone()).strftime(DATETIME_FORMAT)


def _sogo_url(mailbox: str) -> str | None:
	base_url = (frappe.db.get_single_value("Mailcow Settings", "base_url") or "").rstrip("/")
	return f"{base_url}/SOGo/so/{mailbox}/Calendar/view" if base_url else None


# --- reading --------------------------------------------------------------------------------------


def _mailcow_slots(mailbox, start, end, refresh=False) -> tuple[list[dict], float | None, str | None]:
	"""(slots, time of the read, reason why there are none)."""
	if not mailbox:
		return [], None, CalendarNotConnected.reason
	try:
		result = slot_cache.read(
			mailbox,
			start.astimezone(pytz.UTC).isoformat(),
			end.astimezone(pytz.UTC).isoformat(),
			timeout=READ_TIMEOUT,
			refresh=bool(refresh),
		)
	except CalendarUnavailable as error:
		return [], None, error.reason
	return result["slots"], result["read_at"], None


def _merge(slots: list[dict], start: datetime, end: datetime, mailbox: str | None, available: bool) -> list[dict]:
	"""Mailcow's appointments plus my Events that are not among them; each appointment once.

	An Event of mine that was sent to Mailcow is shown only from there: when it is missing, it was
	moved or deleted in SOGo, and SOGo is right. Where I only take part I may never have got the
	invitation into my calendar, so that Event shows unless its UID is there.
	"""
	in_mailcow = {slot["uid"] for slot in slots}
	events = _my_events(start, end, in_mailcow)
	by_uid = {}
	for event in events:
		for uid in _uids(event):
			by_uid.setdefault(uid, event)

	entries = [_entry_from_slot(slot, by_uid.get(slot["uid"]), mailbox) for slot in slots]
	for event in events:
		if in_mailcow.intersection(_uids(event)):
			continue
		if available and _was_sent(event) and event.owner == frappe.session.user:
			continue
		entries += _entries_from_event(event, start, end)
	return entries


def _uids(event) -> set[str]:
	"""The UIDs an Event can have in SOGo (see sync_event._resolve_sync_uid)."""
	return {uid for uid in (event.custom_mailcow_uid, event.name) if uid}


def _my_events(start: datetime, end: datetime, uids: set[str]) -> list[frappe._dict]:
	"""Events I own or take part in that touch the range, and those behind the given UIDs."""
	event = DocType("Event")
	site_tz = _site_timezone()
	first, last = (moment.astimezone(site_tz).replace(tzinfo=None) for moment in (start, end))

	mine = event.owner == frappe.session.user
	taking_part = _events_i_take_part_in()
	if taking_part:
		mine = mine | event.name.isin(taking_part)

	once = (event.repeat_this_event == 0) & (
		(event.ends_on >= first) | (event.ends_on.isnull() & (event.starts_on >= first.date()))
	)
	repeating = (event.repeat_this_event == 1) & (
		event.repeat_till.isnull() | (event.repeat_till >= first.date())
	)
	wanted = (event.starts_on < last) & (once | repeating) & (event.status != "Cancelled")
	if uids:
		wanted = wanted | event.custom_mailcow_uid.isin(list(uids)) | event.name.isin(list(uids))

	query = frappe.qb.from_(event).select(*(event[field] for field in EVENT_FIELDS))
	return query.where(mine & wanted).orderby(event.creation).run(as_dict=True)


def _events_i_take_part_in() -> list[str]:
	participant = DocType("Event Participants")
	user = frappe.session.user
	me = (participant.email == user) | (
		(participant.reference_doctype == "User") & (participant.reference_docname == user)
	)
	employee = _employee(user)
	if employee:
		me = me | (
			(participant.reference_doctype == "Employee") & (participant.reference_docname == employee)
		)
	query = frappe.qb.from_(participant).select(participant.parent).distinct()
	return query.where((participant.parenttype == "Event") & me).run(pluck=True)


# --- entries --------------------------------------------------------------------------------------


def _entry_from_slot(slot: dict, event, mailbox: str | None = None) -> dict:
	"""`mailbox` only when the slot is from my own calendar; without it the entry is someone else's."""
	start, end = (datetime.fromisoformat(slot[key]) for key in ("start", "end"))
	return _entry(
		uid=slot["uid"],
		start=_site_string(start),
		end=_site_string(end),
		title=slot["subject"],
		description=slot["description"],
		location=slot["location"],
		record=_record(event) if event else None,
		in_mailcow=True,
		busy_only=slot.get("busy_only", False),
		read_only=_why_read_only(slot, event, mailbox),
		etag=slot.get("etag", ""),
		attendees=_others(slot.get("attendees", []), mailbox) if mailbox else [],
		**_sync_state(event),
		**{key: slot[key] for key in ("all_day", "start_date", "end_date", "private", "free", "cancelled")},
	)


def _entries_from_event(event, start: datetime, end: datetime) -> list[dict]:
	"""One entry per date of an ERPNext Event, repeats counted like in the invite we send."""
	site_tz = _site_timezone()
	first, last = event.starts_on, event.ends_on or event.starts_on
	if event.all_day:
		# whole days, whatever times the Event carries
		first = datetime.combine(first.date(), time.min)
		last = datetime.combine(last.date() + timedelta(days=1), time.min)
	length = max(last - first, timedelta(0))

	rule = _event_recurrence_rule(event)
	starts = [first]
	if rule:
		local_range = (m.astimezone(site_tz).replace(tzinfo=None) for m in (start, end))
		# our own rules end with "T235959Z", meant as the end of that day in local time
		starts = expand(first, rule.replace("T235959Z", "T235959"), *local_range, length)

	entries = []
	for begin in starts:
		finish = begin + length
		if not overlaps(site_tz.localize(begin), site_tz.localize(finish), start, end):
			continue
		entries.append(
			_entry(
				uid=event.custom_mailcow_uid or event.name,
				start=begin.strftime(DATETIME_FORMAT),
				end=finish.strftime(DATETIME_FORMAT),
				title=event.subject,
				description=event.description,
				location=event.location,
				record=_record(event),
				in_mailcow=False,
				all_day=bool(event.all_day),
				start_date=begin.date().isoformat() if event.all_day else None,
				end_date=(finish.date() - timedelta(days=1)).isoformat() if event.all_day else None,
				private=bool(event.get(PRIVATE_FIELD)),
				free=False,
				cancelled=False,
				busy_only=False,
				read_only=_why_event_read_only(event) or ("unavailable" if _was_sent(event) else None),
				etag="",
				attendees=[],
				**_sync_state(event),
			)
		)
	return entries


def _sync_state(event) -> dict:
	mine = event and event.owner == frappe.session.user
	return {
		"event": event.name if mine else None,
		"sync_error": (event.custom_mailcow_sync_error or None) if mine else None,
	}


def _entry(*, uid, start, title, description, location, record, **values) -> dict:
	return {
		"id": f"{uid}:{start}",
		"uid": uid,
		"start": start,
		"title": strip_html(title or "").strip(),
		"description": _plain_text(description, record),
		"location": (location or "").strip(),
		"record": record,
		**values,
	}


def _record(event) -> dict:
	"""The record an Event was created for (a Leave Application, an Issue …), else the Event."""
	if event.reference_doctype and event.reference_docname:
		return {"doctype": event.reference_doctype, "name": event.reference_docname}
	return {"doctype": "Event", "name": event.name}


# what our own sync writes into descriptions, of no use to a reader
SYNC_MARKERS = re.compile(r"\*{5} Auto Generated \*{5}|\[MAILCOW-UID: [^\]]*\]")


def _plain_text(description: str | None, record: dict | None) -> str:
	"""A description as text. Events and some calendar programs write HTML; its links stay as
	addresses. The link to `record` goes, because the page has its own button for it."""
	text = SYNC_MARKERS.sub("", html_to_text(description))
	if record:
		# whatever the site was called when the Event was written
		# ("/app/…" up to Frappe 15, "/desk/…" since)
		path = re.escape(re.sub("^/(app|desk)/", "", get_absolute_url(record["doctype"], record["name"])))
		text = re.sub(rf"https?://[^\s/]+/(?:app|desk)/{path}(?!\S)", "", text)
	return re.sub(r"\n{3,}", "\n\n", text).strip()


# --- connecting -----------------------------------------------------------------------------------


def _create_dav_password(mailbox: str):
	"""Make a new app password in Mailcow and keep it, encrypted, in Mailcow DAV Password.

	Employees have no rights on that DocType; the caller has made sure it is their own mailbox.
	"""
	failed = _("Mailcow could not connect your calendar. Please ask your administrator.")
	password = generate_password(24)
	try:
		response = get_mailbox(mailbox)
		response.raise_for_status()
		if not response.json():
			frappe.throw(_("There is no mailbox {0} in Mailcow yet.").format(mailbox))
		answer = create_app_password(user_email=mailbox, app_name="ERPNext", app_password=password)
	except (requests.RequestException, ValueError) as error:
		frappe.log_error(title="Mailcow app password", message=f"{type(error).__name__}: {error}")
		frappe.throw(failed)

	# Mailcow answers 200 also when it refuses; its "log" can repeat what we sent, so only "msg"
	results = [row for row in (answer if isinstance(answer, list) else [answer]) if isinstance(row, dict)]
	if not any(row.get("type") == "success" for row in results):
		frappe.log_error(title="Mailcow app password", message=str([row.get("msg") for row in results]))
		frappe.throw(failed)

	name = frappe.db.get_value("Mailcow DAV Password", {"user": mailbox}, "name")
	doc = frappe.get_doc("Mailcow DAV Password", name) if name else frappe.new_doc("Mailcow DAV Password")
	doc.user = mailbox
	doc.dav_password = password
	doc.save(ignore_permissions=True)
