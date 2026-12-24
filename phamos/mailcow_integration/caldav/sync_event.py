'''
EVENT Handlers 
(ERPNext --> VEVENT)

'''


from __future__ import annotations
import threading
import time
from xml.etree import ElementTree

import frappe
import requests
from dateutil.parser import isoparse
from frappe import _
from datetime import datetime
import pytz
from email.utils import getaddresses
from .client import (
	CalDAVError,
	CalendarNotConnected,
	CalendarNotShared,
	CalendarSlow,
	CalendarUnavailable,
	dav_password,
	delete_ics,
	organizer_email,
	put_ics,
	settings,
)
from .ics import vevent
from .ics_read import slots_from_ics
from . import sharing, slot_cache
from ..utils import get_site_timezone
from frappe.utils import cint, get_datetime, get_url_to_form



def _uid_from_description_marker(description: str | None) -> str | None:
	"""Extract Mailcow UID marker used by hybrid flow, if present."""
	desc = description or ""
	marker = "[MAILCOW-UID: "
	idx = desc.find(marker)
	if idx < 0:
		return None
	uid = desc[idx + len(marker):].split("]")[0].strip()
	return uid or None


def _uid_belongs_to_other_event(uid: str | None, current_event_name: str | None) -> bool:
	"""True when UID is already linked to another Event record."""
	uid = (uid or "").strip()
	if not uid:
		return False

	filters = {"custom_mailcow_uid": uid}
	if current_event_name:
		filters["name"] = ["!=", current_event_name]

	other = frappe.db.get_value("Event", filters, "name")
	return bool(other)


def _resolve_sync_uid(doc) -> str:
	"""Choose a stable UID while preventing duplicate records from reusing another Event UID."""
	current_name = doc.get("name") or None

	stored_uid = (doc.get("custom_mailcow_uid") or "").strip()
	if stored_uid and not _uid_belongs_to_other_event(stored_uid, current_name):
		return stored_uid

	marker_uid = _uid_from_description_marker(doc.get("description"))
	if marker_uid and not _uid_belongs_to_other_event(marker_uid, current_name):
		return marker_uid

	# Fallback for duplicates/new docs: use this Event's own identity.
	return doc.name


def _get_linked_email(doctype: str | None, docname: str | None) -> str | None:
	"""Resolve an email for a linked participant reference."""
	if not (doctype and docname):
		return None

	if doctype == "User":
		return frappe.db.get_value("User", docname, "email")

	if doctype == "Lead":
		return (
			frappe.db.get_value("Lead", docname, "email_id")
			or frappe.db.get_value("Lead", docname, "email")
			or frappe.db.get_value("Lead", docname, "lead_email")
		)

	if doctype == "Contact":
		# Contact email is usually in child table `Contact Email`; fall back to direct field if present.
		email = frappe.db.sql(
			"""
			SELECT ce.email_id
			FROM `tabContact Email` ce
			WHERE ce.parent = %s
			ORDER BY ce.is_primary DESC, ce.idx ASC
			LIMIT 1
			""",
			(docname,),
			as_dict=False,
		)
		if email and email[0] and email[0][0]:
			return email[0][0]
		return frappe.db.get_value("Contact", docname, "email_id")

	# Best-effort fallback for doctypes that expose an email_id field.
	try:
		meta = frappe.get_meta(doctype)
		if meta.has_field("email_id"):
			return frappe.db.get_value(doctype, docname, "email_id")
	except Exception:
		pass

	return None


def _collect_event_participant_emails(doc) -> list[str]:
	"""Collect attendee emails from Event Participants rows."""
	emails: list[str] = []
	for row in (doc.get("event_participants") or []):
		candidate = None

		# If customizations added a direct email field on child table, prefer it.
		for fieldname in ("email", "email_id"):
			val = (row.get(fieldname) or "").strip()
			if val:
				candidate = val
				break

		if not candidate:
			candidate = _get_linked_email(row.get("reference_doctype"), row.get("reference_docname"))

		if not candidate:
			continue

		for _, addr in getaddresses([candidate]):
			if addr:
				emails.append(addr)

	# Deduplicate while preserving order.
	seen = set()
	uniq = []
	for e in emails:
		k = e.lower()
		if k in seen:
			continue
		seen.add(k)
		uniq.append(e)
	return uniq


def _collect_event_participant_roles(doc) -> dict[str, str]:
	"""Build attendee role map from Event Participants custom_participation."""
	roles: dict[str, str] = {}

	for row in (doc.get("event_participants") or []):
		candidate = None

		for fieldname in ("email", "email_id"):
			val = (row.get(fieldname) or "").strip()
			if val:
				candidate = val
				break

		if not candidate:
			candidate = _get_linked_email(row.get("reference_doctype"), row.get("reference_docname"))

		if not candidate:
			continue

		parsed = getaddresses([candidate])
		if not parsed:
			continue

		_, addr = parsed[0]
		if not addr:
			continue

		participation = (row.get("custom_participation") or "Optional").strip().lower()
		role = "REQ-PARTICIPANT" if participation == "required" else "OPT-PARTICIPANT"
		roles[addr.lower()] = role

	return roles


def _merge_attendees(existing_csv: str, new_emails: list[str]) -> str:
	"""Merge comma-separated attendees with new emails without duplicates."""
	merged: list[str] = []
	seen = set()

	for _, addr in getaddresses([existing_csv or ""]):
		if not addr:
			continue
		k = addr.lower()
		if k in seen:
			continue
		seen.add(k)
		merged.append(addr)

	for addr in (new_emails or []):
		k = addr.lower()
		if k in seen:
			continue
		seen.add(k)
		merged.append(addr)

	return ", ".join(merged)


def _event_location(doc) -> str:
	"""Get Event location from the standard Event field."""
	return (doc.get("location") or "").strip()


def _event_recurrence_rule(doc) -> str | None:
	"""Map Event repeat fields to RFC5545 RRULE for Mailcow sync."""
	if not doc.get("repeat_this_event"):
		return None

	repeat_on = (doc.get("repeat_on") or "").strip().lower()
	freq = {
		"daily": "DAILY",
		"weekly": "WEEKLY",
		"monthly": "MONTHLY",
		"yearly": "YEARLY",
	}.get(repeat_on)
	if not freq:
		return None

	parts: list[str] = [f"FREQ={freq}"]

	if freq == "WEEKLY":
		weekday_flags = [
			("monday", "MO"),
			("tuesday", "TU"),
			("wednesday", "WE"),
			("thursday", "TH"),
			("friday", "FR"),
			("saturday", "SA"),
			("sunday", "SU"),
		]
		selected_days = [abbr for fieldname, abbr in weekday_flags if doc.get(fieldname)]

		# Fallback for old data/UI states where no weekday checkbox is set.
		if not selected_days and doc.get("starts_on"):
			try:
				weekday = get_datetime(doc.get("starts_on")).weekday()
				selected_days = [["MO", "TU", "WE", "TH", "FR", "SA", "SU"][weekday]]
			except Exception:
				selected_days = []

		if selected_days:
			parts.append(f"BYDAY={','.join(selected_days)}")

	if doc.get("repeat_till"):
		try:
			until_date = get_datetime(doc.get("repeat_till"))
			parts.append(f"UNTIL={until_date.strftime('%Y%m%d')}T235959Z")
		except Exception:
			pass

	return ";".join(parts)

SYNC_ERROR_FIELD = "custom_mailcow_sync_error"


def _owner_email(owner: str | None) -> str | None:
	"""Mailbox of the Event owner.

	A queued push runs as Administrator, so the session user must never stand in for the
	organizer or the cache key (milestone 68, Phase 0).
	"""
	if not owner:
		return None
	return frappe.db.get_value("User", owner, "email") or owner


def _reference_url(doc) -> str | None:
	"""Desk URL of the record the Event was created for, shown as a link in SOGo."""
	if doc.get("reference_doctype") and doc.get("reference_docname"):
		return get_url_to_form(doc.reference_doctype, doc.reference_docname)
	return None


def _invalidate_slot_cache(owner: str | None):
	slot_cache.invalidate(_owner_email(owner))


def on_upsert(doc, method=None):
	"""Event on_update (also runs after insert): push to the owner's SOGo calendar.

	The push runs in a background job after the commit, so saving an Event never waits for
	SOGo and a rolled-back save pushes nothing. `doc.flags.mailcow_sync_now` pushes in the
	request instead (manual sync, tests); `doc.flags.skip_mailcow_push` skips the push for
	Events whose calendar object was just written or read by us (pull, hybrid proposals).
	"""
	if doc.flags.skip_mailcow_push:
		return
	if doc.flags.mailcow_sync_now or frappe.flags.mailcow_sync_now:
		push_event(doc.name)
		return
	frappe.enqueue(
		"phamos.mailcow_integration.caldav.sync_event.push_event",
		queue="short",
		enqueue_after_commit=True,
		event_name=doc.name,
	)


def push_event(event_name: str) -> str | None:
	"""Build the ICS for an Event and upsert it in its owner's calendar.

	Returns the error message, or None on success. The message is also kept on the Event
	(`custom_mailcow_sync_error`), so a missing DAV password is visible instead of only
	landing in the Error Log.
	"""
	if not frappe.db.exists("Event", event_name):
		return None
	doc = frappe.get_doc("Event", event_name)
	error = None
	try:
		sync_uid = _resolve_sync_uid(doc)
		# Only a UID we generated from the Event name and never pushed is new for SOGo; stored
		# and marker UIDs may already exist there and must be updated, not refused.
		create_only = not doc.get("custom_mailcow_synched") and sync_uid == doc.name

		# bump sequence to force client refresh
		seq = int(doc.get("custom_mailcow_seq") or 0) + 1

		# Extract attendees from custom fields if available
		attendees_to = doc.get("custom_attendees_to") or ""
		attendees_cc = doc.get("custom_attendees_cc") or ""
		attendees_bcc = doc.get("custom_attendees_bcc") or ""
		participant_emails = _collect_event_participant_emails(doc)
		participant_roles = _collect_event_participant_roles(doc)
		attendees_to = _merge_attendees(attendees_to, participant_emails)

		# Use the standard Event.location field.
		location = _event_location(doc)
		recurrence_rule = _event_recurrence_rule(doc)

		ics = vevent(
			uid=sync_uid,
			seq=seq,
			subject=doc.subject,
			starts_on=doc.starts_on,
			ends_on=doc.ends_on,
			description=doc.description or "",
			location=location,
			attendees_to=attendees_to,
			attendees_cc=attendees_cc,
			attendees_bcc=attendees_bcc,
			attendee_role_map=participant_roles,
			organizer_email=_owner_email(doc.owner),
			recurrence_rule=recurrence_rule,
			all_day=bool(doc.get("all_day")),
			status=doc.get("custom_mailcow_status") or "CONFIRMED",
			url=_reference_url(doc),
		)
		put_ics(sync_uid, ics, acting_user_id=doc.owner, create_only=create_only)
		_invalidate_slot_cache(doc.owner)
		values = {
			"custom_mailcow_seq": seq,
			"custom_mailcow_uid": sync_uid,
			"custom_mailcow_synched": 1,
		}
	except Exception as e:
		error = str(e) or e.__class__.__name__
		frappe.log_error(frappe.get_traceback(), "Event CalDAV Sync Error")
		values = {}
	if frappe.get_meta("Event").has_field(SYNC_ERROR_FIELD):
		values[SYNC_ERROR_FIELD] = (error or "")[:1000]
	if values:
		frappe.db.set_value("Event", doc.name, values, update_modified=False)
	return error


def on_delete(doc, method=None):
	"""Event on_trash: remove the object from the owner's calendar after the commit."""
	uid = (doc.get("custom_mailcow_uid") or "").strip() or _uid_from_description_marker(doc.get("description"))
	if uid and _uid_belongs_to_other_event(uid, doc.get("name")):
		# Safety: don't delete a calendar object that is still referenced by another Event.
		return
	kwargs = {"uid": uid or doc.name, "owner": doc.owner}
	if doc.flags.mailcow_sync_now or frappe.flags.mailcow_sync_now:
		delete_event_object(**kwargs)
		return
	frappe.enqueue(
		"phamos.mailcow_integration.caldav.sync_event.delete_event_object",
		queue="short",
		enqueue_after_commit=True,
		**kwargs,
	)


def delete_event_object(uid: str, owner: str):
	try:
		delete_ics(uid, acting_user_id=owner)
		_invalidate_slot_cache(owner)
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Event CalDAV Delete Error")


@frappe.whitelist()
def manual_sync_event(event_name: str):
	"""Manually sync a single Event by name (docname)"""
	doc = frappe.get_doc("Event", event_name)
	doc.check_permission("write")
	error = push_event(doc.name)
	return {"status": "error" if error else "ok", "event": event_name, "error": error}


@frappe.whitelist()
def pull_event_slots(start: str, end: str, timeout: int = 30) -> list[dict]:
	"""
	Read events from Mailcow/SOGo CalDAV for the current user.

	`start` and `end` are ISO strings, at most 90 days apart; see `read_slots` for the result.
	Does NOT create or update ERPNext Events.
	"""
	email = organizer_email()
	try:
		return read_slots(email, email, start, end, timeout=timeout)
	except CalDAVError as error:
		frappe.throw(str(error), type(error))


MAX_SLOT_DAYS = 90
DAV_NAMESPACES = {"D": "DAV:", "C": "urn:ietf:params:xml:ns:caldav"}

# Keep the time-range filter: without it SOGo returns the whole calendar.
SLOTS_REPORT = """<?xml version="1.0" encoding="utf-8" ?>
<C:calendar-query xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">
	<D:prop><D:getetag/><C:calendar-data/></D:prop>
	<C:filter>
		<C:comp-filter name="VCALENDAR">
			<C:comp-filter name="VEVENT">
				<C:time-range start="{start}" end="{end}"/>
			</C:comp-filter>
		</C:comp-filter>
	</C:filter>
</C:calendar-query>"""


def read_slots(calendar: str, viewer: str, start: str, end: str, timeout: int = 30) -> list[dict]:
	"""The appointments in one mailbox's "personal" calendar, read with the viewer's login (#2479).

	Both are email addresses. SOGo decides what the viewer gets to see, so never pass the owner as
	`viewer` when somebody else is looking. Not whitelisted: the caller decides who the viewer is.

	Each slot has `uid`, `subject`, `start` / `end` (UTC, ISO), `duration_minutes`, `slot`,
	`description`, `location`, `all_day` with `start_date` / `end_date` (both days included, None
	for timed ones), `private`, `free`, `cancelled` and `busy_only` (SOGo shows the viewer date and
	time only; subject, description and location are empty). Repeats are expanded, see `ics_read`.
	Somebody else's calendar comes without free and cancelled appointments (#2480).

	The whole request takes at most `timeout` seconds (1 to 120).

	Raises CalendarNotConnected, CalendarNotShared, CalendarSlow or CalendarUnavailable.
	"""
	started = time.monotonic()
	others = calendar.lower() != viewer.lower()
	timeout = min(max(cint(timeout) or 30, 1), 120)
	range_start, range_end = _utc_moment(start), _utc_moment(end)
	if (range_end - range_start).days > MAX_SLOT_DAYS:
		raise CalDAVError(_("Date range too large; max {0} days").format(MAX_SLOT_DAYS))

	password = dav_password(viewer)
	if not password:
		raise CalendarNotConnected(_("Missing DAV password for {0}").format(viewer))
	base_url = (settings().base_url or "").rstrip("/")
	if not base_url:
		raise CalendarUnavailable(_("Mailcow Settings have no Base URL."))

	body = SLOTS_REPORT.format(
		start=range_start.strftime("%Y%m%dT%H%M%SZ"), end=range_end.strftime("%Y%m%dT%H%M%SZ")
	)
	response = _request_within(
		timeout,
		"REPORT",
		f"{base_url}/SOGo/dav/{calendar}/Calendar/personal/",
		auth=(viewer, password),
		headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
		data=body.encode("utf-8"),
	)
	if response.status_code == 401:
		raise CalendarNotConnected(_("Mailcow no longer accepts the DAV password of {0}").format(viewer))
	if others and response.status_code in (403, 404):
		raise CalendarNotShared(_("This calendar is not shared with you in SOGo."))
	if response.status_code != 207:
		frappe.log_error(title="Mailcow CalDAV REPORT Failed", message=response.text[:5000])
		raise CalendarUnavailable(_("Mailcow calendar REPORT failed: {0}").format(response.status_code))
	slots = _slots_from_multistatus(response.content, range_start, range_end)
	if not others:
		return slots
	if not slots:
		_make_sure_it_is_shared(calendar, viewer, timeout - (time.monotonic() - started))
	return [slot for slot in slots if not slot["free"] and not slot["cancelled"]]


def _make_sure_it_is_shared(calendar: str, viewer: str, seconds: float):
	"""An empty answer can also mean that the viewer has no right to see any appointment, for example
	only the right to add some. That must not look like a free week."""
	roles = sharing.read_my_roles([calendar], viewer, timeout=max(seconds, 1))[calendar]
	if roles is None:
		raise CalendarUnavailable(_("SOGo did not say whether this calendar is shared with you."))
	if sharing.level(roles) == sharing.NONE:
		raise CalendarNotShared(_("This calendar is not shared with you in SOGo."))


def _utc_moment(value: str) -> datetime:
	moment = isoparse(value)
	return pytz.UTC.localize(moment) if moment.tzinfo is None else moment.astimezone(pytz.UTC)


def _request_within(timeout: int, method: str, url: str, **kwargs):
	"""One request that is over after `timeout` seconds.

	The timeout of `requests` counts connecting and every single wait for data on its own, so a slow
	server can take a multiple of it. The request runs in a thread that is left behind instead.
	"""
	result = {}

	def run():
		try:
			result["response"] = requests.request(method, url, timeout=timeout, **kwargs)
		except Exception as error:
			result["error"] = error

	thread = threading.Thread(target=run, daemon=True)
	thread.start()
	thread.join(timeout)
	error = result.get("error")
	if isinstance(error, requests.Timeout) or not result:
		raise CalendarSlow(_("Mailcow did not answer within {0} seconds.").format(timeout))
	if error:
		# by name: a title over 140 characters makes the logging itself fail
		frappe.log_error(
			title="Mailcow CalDAV REPORT Request Error", message=f"{type(error).__name__}: {error}"
		)
		raise CalendarUnavailable(_("Could not connect to Mailcow CalDAV."))
	return result["response"]


def _slots_from_multistatus(content: bytes, start: datetime, end: datetime) -> list[dict]:
	"""Slots of every calendar object in a REPORT answer, each once, in order of time."""
	try:
		root = ElementTree.fromstring(content)
	except ElementTree.ParseError:
		frappe.log_error(frappe.get_traceback(), "Mailcow CalDAV XML Parse Error")
		raise CalendarUnavailable(_("Invalid XML returned by Mailcow."))

	site_tz = pytz.timezone(get_site_timezone())
	slots = {}
	for data in root.iterfind("D:response/D:propstat/D:prop/C:calendar-data", DAV_NAMESPACES):
		if not data.text:
			continue
		try:
			found = slots_from_ics(data.text, start, end, site_tz)
		except Exception:
			# one unreadable appointment must not hide the others
			frappe.log_error(frappe.get_traceback(), "Mailcow Calendar Event Parsing Error")
			continue
		for slot in found:
			slots.setdefault((slot["uid"], slot["start"], slot["end"]), slot)
	return sorted(slots.values(), key=lambda slot: (slot["start"], slot["end"]))
