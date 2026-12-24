# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The shared calendar (#2477): what the calendar pages of the cockpits and the ophice read.

Mailcow (SOGo) is the master. Appointments come from there through the five-minute `slot_cache`,
always with the login of the person looking, and are never stored in the database. ERPNext Events
that are not in SOGo are added, so nothing is missing while a calendar is not connected.

So far only my own calendar, read-only (#2479). Who may see whose calendar, and asking for it, is in
`calendar_access` (#2480).
"""

from __future__ import annotations

import html
import re
from datetime import datetime, time, timedelta

import frappe
import pytz
import requests
from frappe import _
from frappe.query_builder import DocType
from frappe.utils import cint, get_absolute_url, getdate, strip_html

from phamos.api.personal_cockpit import check_app_permission
from phamos.cockpits.workdays import _employee
from phamos.mailcow_integration.caldav import slot_cache
from phamos.mailcow_integration.caldav.client import CalendarNotConnected, CalendarUnavailable
from phamos.mailcow_integration.caldav.ics_read import expand, overlaps
from phamos.mailcow_integration.caldav.sync_event import _event_recurrence_rule, read_slots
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
)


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
		`sharing` is None while the site doesn't show colleagues' calendars, else `requests` in it
		is the number of people waiting for my answer (`phamos.api.calendar_access`).
		Times are in the site's time zone, like every Frappe datetime.
	"""
	_only_cockpit_users()
	first, last = getdate(start), getdate(end)
	days = (last - first).days + 1
	if not 1 <= days <= MAX_DAYS:
		frappe.throw(_("Please ask for 1 to {0} days.").format(MAX_DAYS))

	user_tz = _user_timezone()
	range_start = user_tz.localize(datetime.combine(first, time.min))
	range_end = user_tz.localize(datetime.combine(last + timedelta(days=1), time.min))

	mailbox = _my_mailbox()
	slots, read_at, reason = _mailcow_slots(mailbox, range_start, range_end, refresh=cint(refresh))
	entries = _merge(slots, range_start, range_end, available=not reason)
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


def _merge(slots: list[dict], start: datetime, end: datetime, available: bool) -> list[dict]:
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

	entries = [_entry_from_slot(slot, by_uid.get(slot["uid"])) for slot in slots]
	for event in events:
		if in_mailcow.intersection(_uids(event)):
			continue
		sent = event.custom_mailcow_synched and not event.custom_mailcow_sync_error
		if available and sent and event.owner == frappe.session.user:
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


def _entry_from_slot(slot: dict, event) -> dict:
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
				private=False,
				free=False,
				cancelled=False,
				busy_only=False,
			)
		)
	return entries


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


HTML_TAG = re.compile(
	r"</?(?:p|div|br|span|a|ul|ol|li|b|i|u|strong|em|table|tr|td|h\d|html|body)\b[^>]*>", re.I
)
HTML_LINK = re.compile(r"<a\b[^>]*\bhref=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
HTML_LINE_END = re.compile(r"<br\s*/?>|</(?:p|div|li|tr|h\d)>", re.I)
# what our own sync writes into descriptions, of no use to a reader
SYNC_MARKERS = re.compile(r"\*{5} Auto Generated \*{5}|\[MAILCOW-UID: [^\]]*\]")


def _plain_text(description: str | None, record: dict | None) -> str:
	"""A description as text. Events and some calendar programs write HTML; its links stay as
	addresses. The link to `record` goes, because the page has its own button for it."""
	text = description or ""
	if HTML_TAG.search(text):
		text = HTML_LINK.sub(lambda m: m[2] if m[1] in m[2] else f"{m[2]} {m[1]}", text)
		text = html.unescape(HTML_TAG.sub("", HTML_LINE_END.sub("\n", text)))
	text = SYNC_MARKERS.sub("", text)
	if record:
		# whatever the site was called when the Event was written
		path = re.escape(get_absolute_url(record["doctype"], record["name"]))
		text = re.sub(rf"https?://[^\s/]+{path}(?!\S)", "", text)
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
