# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Event → Mailcow (SOGo) calendar sync (#1558) and the milestone-68 groundwork: all-day
events, STATUS, URL, METHOD, the owner as organizer, `pull_event_slots` all-day flag and timeout,
and the slot cache. SOGo is replaced by patched `requests` calls."""

import re
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
import requests
from phamos.tests.compat import FrappeTestCase

from phamos.mailcow_integration.caldav import client
from phamos.mailcow_integration.caldav import sync_event
from phamos.mailcow_integration.caldav import slot_cache
from phamos.mailcow_integration.caldav.client import CalendarNotConnected, CalendarUnavailable

OWNER = "mc-owner@example.com"
OTHER = "mc-other@example.com"
BASE_URL = "https://mail.example.com"


def _ensure_user(email):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	if "Employee" not in frappe.get_roles(email):
		frappe.get_doc("User", email).add_roles("Employee")


def _response(status):
	return SimpleNamespace(status_code=status, text="")


def _ensure_status_field():
	"""The fixture adds `custom_mailcow_status`; a test site that has not migrated it yet gets it here."""
	if frappe.get_meta("Event").has_field("custom_mailcow_status"):
		return
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(
		{
			"Event": [
				{
					"fieldname": "custom_mailcow_status",
					"label": "Calendar Status",
					"fieldtype": "Select",
					"options": "\nCONFIRMED\nTENTATIVE",
					"insert_after": "custom_mailcow_sync_error",
					"hidden": 1,
					"read_only": 1,
					"no_copy": 1,
				}
			]
		},
		ignore_validate=True,
	)
	frappe.clear_cache(doctype="Event")


MULTISTATUS = """<?xml version="1.0" encoding="utf-8"?>
<D:multistatus xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">
<D:response><D:href>/SOGo/dav/x/Calendar/personal/leave-1.ics</D:href><D:propstat><D:prop>
<C:calendar-data>BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
BEGIN:VEVENT
UID:leave-1
DTSTAMP:20261001T000000Z
DTSTART;VALUE=DATE:20261103
DTEND;VALUE=DATE:20261106
SUMMARY:Leave: Vacation
END:VEVENT
END:VCALENDAR
</C:calendar-data></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>
<D:response><D:href>/SOGo/dav/x/Calendar/personal/meet-1.ics</D:href><D:propstat><D:prop>
<C:calendar-data>BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
BEGIN:VEVENT
UID:meet-1
DTSTAMP:20261001T000000Z
DTSTART:20261104T090000Z
DTEND:20261104T100000Z
SUMMARY:Standup
END:VEVENT
END:VCALENDAR
</C:calendar-data></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>
</D:multistatus>"""


# A weekly event as SOGo keeps it: start Thu 3 Dec, then Mondays and Wednesdays (#1991). No RDATE,
# as in invites sent before #1991 and from other clients.
WEEKLY_FROM_THURSDAY = """<?xml version="1.0" encoding="utf-8"?>
<D:multistatus xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">
<D:response><D:href>/SOGo/dav/x/Calendar/personal/weekly-1.ics</D:href><D:propstat><D:prop>
<C:calendar-data>BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
BEGIN:VEVENT
UID:weekly-1
DTSTAMP:20261001T000000Z
DTSTART:20261203T090000Z
DTEND:20261203T100000Z
RRULE:FREQ=WEEKLY;BYDAY=MO,WE
SUMMARY:Weekly
END:VEVENT
END:VCALENDAR
</C:calendar-data></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>
</D:multistatus>"""


class TestMailcowEventSync(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		_ensure_user(OWNER)
		_ensure_user(OTHER)
		self.put = MagicMock(return_value=_response(201))
		self.get = MagicMock(return_value=_response(404))
		self.delete = MagicMock(return_value=_response(204))
		self.passwords = {OWNER: "owner-pw", OTHER: "other-pw"}
		for patcher in (
			patch.object(client.requests, "put", self.put),
			patch.object(client.requests, "get", self.get),
			patch.object(client.requests, "delete", self.delete),
			patch.object(client, "settings", lambda: SimpleNamespace(base_url=BASE_URL)),
			patch.object(sync_event, "settings", lambda: SimpleNamespace(base_url=BASE_URL)),
			patch.object(client, "dav_password", lambda email: self.passwords.get(email)),
			# pull_event_slots looks the password up through its own module namespace
			patch.object(sync_event, "dav_password", lambda email: self.passwords.get(email)),
		):
			patcher.start()
			self.addCleanup(patcher.stop)
		_ensure_status_field()
		slot_cache.invalidate(OWNER)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _event(self, **values):
		frappe.set_user(OWNER)
		doc = frappe.get_doc(
			{
				"doctype": "Event",
				"subject": "Sync test",
				"event_type": "Private",
				"starts_on": "2026-10-20 09:00:00",
				"ends_on": "2026-10-20 10:00:00",
				**values,
			}
		)
		doc.flags.mailcow_sync_now = True
		doc.insert()
		return doc

	def _headers(self, call):
		return call.kwargs["headers"]

	def test_new_event_is_pushed_once_and_create_only(self):
		doc = self._event()
		self.assertEqual(self.put.call_count, 1)  # no second push from an after_insert hook
		call = self.put.call_args
		self.assertEqual(call.args[0], f"{BASE_URL}/SOGo/dav/{OWNER}/Calendar/personal/{doc.name}.ics")
		self.assertEqual(self._headers(call).get("If-None-Match"), "*")
		self.assertEqual(frappe.db.get_value("Event", doc.name, "custom_mailcow_synched"), 1)

	def test_update_is_sent_without_precondition(self):
		doc = self._event()
		doc.reload()
		doc.subject = "Moved"
		doc.flags.mailcow_sync_now = True
		doc.save()
		self.assertEqual(self.put.call_count, 2)
		self.assertNotIn("If-None-Match", self._headers(self.put.call_args))
		self.assertEqual(frappe.db.get_value("Event", doc.name, "custom_mailcow_seq"), 2)

	def test_marker_uid_updates_the_existing_object(self):
		self._event(description="Proposal [MAILCOW-UID: abc123]")
		call = self.put.call_args
		self.assertTrue(call.args[0].endswith("/abc123.ics"))
		self.assertNotIn("If-None-Match", self._headers(call))

	def test_someone_else_saving_pushes_to_the_owners_calendar(self):
		doc = self._event()
		frappe.set_user("Administrator")
		self.assertEqual(sync_event.push_event(doc.name), None)
		self.assertIn(f"/dav/{OWNER}/", self.put.call_args.args[0])

	def test_missing_password_is_kept_on_the_event_and_cleared_later(self):
		del self.passwords[OWNER]
		doc = self._event()
		self.put.assert_not_called()
		error = frappe.db.get_value("Event", doc.name, sync_event.SYNC_ERROR_FIELD)
		self.assertIn("No DAV app password", error)
		self.passwords[OWNER] = "owner-pw"
		self.assertIsNone(sync_event.push_event(doc.name))
		self.assertEqual(frappe.db.get_value("Event", doc.name, sync_event.SYNC_ERROR_FIELD), "")

	def test_sogo_refusal_is_reported(self):
		self.put.return_value = _response(412)
		doc = self._event()
		self.assertIn("412", frappe.db.get_value("Event", doc.name, sync_event.SYNC_ERROR_FIELD))
		self.assertFalse(frappe.db.get_value("Event", doc.name, "custom_mailcow_synched"))

	def test_save_enqueues_one_job_after_commit(self):
		frappe.set_user(OWNER)
		with patch.object(sync_event.frappe, "enqueue") as enqueue:
			doc = frappe.get_doc(
				{
					"doctype": "Event",
					"subject": "Queued",
					"event_type": "Private",
					"starts_on": "2026-10-20 09:00:00",
				}
			).insert()
		self.put.assert_not_called()
		enqueue.assert_called_once()
		self.assertTrue(enqueue.call_args.kwargs["enqueue_after_commit"])
		self.assertEqual(enqueue.call_args.kwargs["event_name"], doc.name)

	def test_skip_flag_pushes_nothing(self):
		frappe.set_user(OWNER)
		doc = frappe.get_doc(
			{"doctype": "Event", "subject": "Pulled", "event_type": "Private", "starts_on": "2026-10-20 09:00:00"}
		)
		doc.flags.skip_mailcow_push = True
		with patch.object(sync_event.frappe, "enqueue") as enqueue:
			doc.insert()
		enqueue.assert_not_called()
		self.put.assert_not_called()

	def test_delete_uses_the_owners_calendar(self):
		doc = self._event()
		frappe.set_user("Administrator")
		doc = frappe.get_doc("Event", doc.name)
		doc.flags.mailcow_sync_now = True
		doc.delete()
		self.assertEqual(self.delete.call_count, 1)
		self.assertIn(f"/dav/{OWNER}/Calendar/personal/{doc.name}.ics", self.delete.call_args.args[0])
		self.assertEqual(self.delete.call_args.kwargs["auth"], (OWNER, "owner-pw"))

	def test_weekly_rule_without_weekday_uses_the_start_day(self):
		doc = frappe.get_doc(
			{
				"doctype": "Event",
				"repeat_this_event": 1,
				"repeat_on": "Weekly",
				"starts_on": "2026-10-21 09:00:00",  # a Wednesday
			}
		)
		self.assertEqual(sync_event._event_recurrence_rule(doc), "FREQ=WEEKLY;BYDAY=WE")

	# --- #1991: the chosen start is always the first appointment ---------------------------
	# 2026-12-03 is a Thursday. Weekly on Monday + Wednesday: Thu 3, then Mon 7, Wed 9, …

	def _weekly_event(self, **values):
		return self._event(
			**{
				"starts_on": "2026-12-03 10:00:00",
				"ends_on": "2026-12-03 11:00:00",
				"repeat_this_event": 1,
				"repeat_on": "Weekly",
				"monday": 1,
				"wednesday": 1,
				**values,
			}
		)

	def test_a_start_outside_the_weekdays_stays_and_is_an_occurrence(self):
		doc = self._weekly_event()
		self.assertEqual(str(frappe.db.get_value("Event", doc.name, "starts_on")), "2026-12-03 10:00:00")
		body = self._body()
		self.assertIn("RRULE:FREQ=WEEKLY;BYDAY=MO,WE", body)
		self.assertRegex(body, r"(?m)^DTSTART;TZID=([^:]+):20261203T100000\r$")
		tz = re.search(r"(?m)^DTSTART;TZID=([^:]+):", body).group(1)
		self.assertIn(f"RDATE;TZID={tz}:20261203T100000\r\n", body)

	def test_an_all_day_start_outside_the_weekdays_gets_a_date_rdate(self):
		self._weekly_event(all_day=1, starts_on="2026-12-03 00:00:00", ends_on="2026-12-03 00:00:00")
		self.assertIn("RDATE;VALUE=DATE:20261203\r\n", self._body())

	def test_a_start_inside_the_weekdays_needs_no_rdate(self):
		for values in ({"thursday": 1}, {"monday": 0, "wednesday": 0}, {"repeat_on": "Daily"}):
			self.put.reset_mock()
			self._weekly_event(**values)
			self.assertNotIn("RDATE", self._body(), values)

	def test_the_calendar_read_back_keeps_a_start_outside_the_weekdays(self):
		frappe.set_user(OWNER)
		with patch("requests.Session.request", self._report(content=WEEKLY_FROM_THURSDAY)):
			slots = sync_event.pull_event_slots("2026-12-01T00:00:00", "2026-12-11T00:00:00")
		days = [s["start"][:10] for s in slots if s["uid"] == "weekly-1"]
		self.assertEqual(days, ["2026-12-03", "2026-12-07", "2026-12-09"])

	# --- milestone 68, Phase 0: all-day, status, url, method, organizer ---------------------

	def _body(self):
		return self.put.call_args.kwargs["data"].decode("utf-8")

	def test_all_day_event_uses_date_values_with_an_exclusive_end(self):
		self._event(all_day=1, starts_on="2026-11-03 00:00:00", ends_on="2026-11-05 23:59:59")
		body = self._body()
		self.assertIn("DTSTART;VALUE=DATE:20261103", body)
		self.assertIn("DTEND;VALUE=DATE:20261106", body)
		self.assertNotIn("TZID", body)

	def test_timed_event_keeps_tzid_values(self):
		self._event()
		body = self._body()
		self.assertIn("DTSTART;TZID=", body)
		self.assertNotIn("VALUE=DATE", body)

	def test_status_url_and_method_without_attendees(self):
		doc = self._event(
			custom_mailcow_status="TENTATIVE", reference_doctype="User", reference_docname=OWNER
		)
		frappe.db.set_value("Event", doc.name, "custom_mailcow_status", "TENTATIVE", update_modified=False)
		sync_event.push_event(doc.name)
		body = self._body()
		self.assertIn("STATUS:TENTATIVE", body)
		self.assertIn("METHOD:PUBLISH", body)
		self.assertIn(f"URL:{frappe.utils.get_url_to_form('User', OWNER)}", body)

	def test_default_status_is_confirmed_and_attendees_make_it_a_request(self):
		self._event(custom_attendees_to=OTHER)
		body = self._body()
		self.assertIn("STATUS:CONFIRMED", body)
		self.assertIn("METHOD:REQUEST", body)
		self.assertIn(f"ATTENDEE;ROLE=OPT-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:{OTHER}", body)
		self.assertNotIn("URL:", body)

	def test_organizer_is_the_owner_in_a_queued_push(self):
		doc = self._event()
		frappe.set_user("Administrator")  # the worker that runs the queued job
		sync_event.push_event(doc.name)
		self.assertIn(f"ORGANIZER;CN={OWNER}:mailto:{OWNER}", self._body())
		self.assertNotIn("Administrator", self._body())

	# --- #2483: private in SOGo stays private -------------------------------------------------

	def _in_sogo(self, *lines):
		text = "\r\n".join(["BEGIN:VCALENDAR", "BEGIN:VEVENT", "UID:x", *lines, "END:VEVENT", "END:VCALENDAR", ""])
		self.get.return_value = SimpleNamespace(status_code=200, text=text)

	def _save_again(self, doc, **values):
		doc = frappe.get_doc("Event", doc.name)
		doc.update({"subject": "Changed in ERPNext", **values})
		doc.flags.mailcow_sync_now = True
		doc.save()
		return frappe.db.get_value("Event", doc.name, [sync_event.PRIVATE_FIELD, sync_event.SYNC_ERROR_FIELD])

	def test_a_mark_set_in_sogo_survives_every_push(self):
		for mark in ("PRIVATE", "CONFIDENTIAL"):
			doc = self._event()
			self.assertNotIn("CLASS", self._body())
			self._in_sogo(f"CLASS:{mark}")
			self.assertEqual(self._save_again(doc), (1, ""))
			self.assertIn(f"CLASS:{mark}\r\n", self._body())
			self.assertIn("SUMMARY:Changed in ERPNext", self._body())

	def test_private_is_sent_and_only_unticking_takes_it_away(self):
		doc = self._event(**{sync_event.PRIVATE_FIELD: 1})
		self.assertIn("CLASS:PRIVATE\r\n", self._body())
		self._in_sogo("CLASS:PRIVATE")
		self.assertEqual(self._save_again(doc, **{sync_event.PRIVATE_FIELD: 0}), (0, ""))
		self.assertNotIn("CLASS", self._body())

	def test_unticking_that_did_not_arrive_does_not_look_public(self):
		doc = self._event(**{sync_event.PRIVATE_FIELD: 1})
		self.put.return_value = _response(503)
		private, error = self._save_again(doc, **{sync_event.PRIVATE_FIELD: 0})
		self.assertEqual(private, 1)
		self.assertIn("503", error)

	def test_nothing_is_sent_while_sogo_does_not_say_whether_it_is_private(self):
		doc = self._event()
		self.get.return_value = _response(503)
		self.assertIn("503", self._save_again(doc)[1])
		self.assertEqual(self.put.call_count, 1)

	def test_a_queued_push_knows_that_the_field_was_unticked(self):
		doc = self._event(**{sync_event.PRIVATE_FIELD: 1})
		doc = frappe.get_doc("Event", doc.name)
		doc.set(sync_event.PRIVATE_FIELD, 0)
		with patch.object(sync_event.frappe, "enqueue") as enqueue:
			doc.save()
		self.assertTrue(enqueue.call_args.kwargs["make_public"])

	def test_lines_and_signs_of_a_description_arrive(self):
		self._event(description='<div class="ql-editor read-mode"><p>A &amp; B</p><p>1 &lt; 2</p></div>')
		self.assertIn("DESCRIPTION:A & B\\n1 < 2\r\n", self._body())

	# --- pull_event_slots: all-day flag and timeout, slot cache ----------------------------

	def _report(self, status=207, content=MULTISTATUS):
		return MagicMock(return_value=SimpleNamespace(status_code=status, content=content.encode("utf-8"), text=content))

	def test_pull_event_slots_marks_all_day_and_forwards_the_timeout(self):
		frappe.set_user(OWNER)
		report = self._report()
		with patch("requests.Session.request", report):
			slots = sync_event.pull_event_slots("2026-11-02T00:00:00", "2026-11-08T00:00:00", timeout=8)
		self.assertEqual(report.call_args.kwargs["timeout"], 8)
		by_uid = {s["uid"]: s for s in slots}
		self.assertTrue(by_uid["leave-1"]["all_day"])
		self.assertFalse(by_uid["meet-1"]["all_day"])
		self.assertEqual(by_uid["leave-1"]["start_date"], "2026-11-03")
		self.assertEqual(by_uid["leave-1"]["end_date"], "2026-11-05")  # DTEND 6 Nov is exclusive
		self.assertIsNone(by_uid["meet-1"]["start_date"])

	def test_pull_event_slots_timeout_is_clamped(self):
		frappe.set_user(OWNER)
		report = self._report()
		with patch("requests.Session.request", report):
			sync_event.pull_event_slots("2026-11-02T00:00:00", "2026-11-08T00:00:00", timeout="0")
		self.assertEqual(report.call_args.kwargs["timeout"], 30)

	# --- #2479: single dates of a repeat, flags, and calendars of others ---------------------

	def _slots(self, *vevents, start="2026-12-01T00:00:00", end="2026-12-31T00:00:00"):
		"""Slots read from one calendar object with these VEVENTs (their inner lines)."""
		blocks = "".join(f"BEGIN:VEVENT\nDTSTAMP:20261001T000000Z\n{lines}\nEND:VEVENT\n" for lines in vevents)
		data = f"BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//test//EN\n{blocks}END:VCALENDAR\n"
		content = MULTISTATUS.split("<D:response>")[0] + (
			"<D:response><D:href>/x.ics</D:href><D:propstat><D:prop><C:calendar-data>"
			f"{data}</C:calendar-data></D:prop></D:propstat></D:response></D:multistatus>"
		)
		with patch("requests.Session.request", self._report(content=content)):
			return sync_event.read_slots(OWNER, OWNER, start, end)

	WEEKLY = (
		"UID:w\nSUMMARY:Weekly\nRRULE:FREQ=WEEKLY;UNTIL=20261231T000000Z\n"
		"DTSTART;TZID=Europe/Berlin:20261203T100000\nDTEND;TZID=Europe/Berlin:20261203T110000"
	)

	def test_a_moved_date_shows_only_at_its_new_time(self):
		slots = self._slots(
			self.WEEKLY,
			"UID:w\nSUMMARY:Moved\nRECURRENCE-ID;TZID=Europe/Berlin:20261210T100000\n"
			"DTSTART;TZID=Europe/Berlin:20261211T150000\nDTEND;TZID=Europe/Berlin:20261211T160000",
		)
		self.assertEqual(
			[(s["start"][:16], s["subject"]) for s in slots],
			[
				("2026-12-03T09:00", "Weekly"),
				("2026-12-11T14:00", "Moved"),
				("2026-12-17T09:00", "Weekly"),
				("2026-12-24T09:00", "Weekly"),
			],
		)

	def test_a_date_moved_out_of_the_range_leaves_no_trace(self):
		slots = self._slots(
			self.WEEKLY,
			"UID:w\nSUMMARY:Moved\nRECURRENCE-ID:20261210T090000Z\nDTSTART:20270111T090000Z\nDTEND:20270111T100000Z",
			end="2026-12-12T00:00:00",
		)
		self.assertEqual([s["start"][:10] for s in slots], ["2026-12-03"])

	def test_a_cancelled_date_and_an_excluded_date_are_gone(self):
		slots = self._slots(
			self.WEEKLY + "\nEXDATE;TZID=Europe/Berlin:20261217T100000",
			"UID:w\nSTATUS:CANCELLED\nRECURRENCE-ID;TZID=Europe/Berlin:20261210T100000\n"
			"DTSTART;TZID=Europe/Berlin:20261210T100000\nDTEND;TZID=Europe/Berlin:20261210T110000",
		)
		self.assertEqual([s["start"][:10] for s in slots], ["2026-12-03", "2026-12-24"])

	def test_a_repeat_keeps_its_hour_when_the_clocks_change(self):
		slots = self._slots(
			"UID:w\nRRULE:FREQ=WEEKLY;COUNT=60\nDTSTART;TZID=Europe/Berlin:20260105T100000\n"
			"DTEND;TZID=Europe/Berlin:20260105T110000",
			start="2026-03-23T00:00:00",
			end="2026-04-01T00:00:00",
		)
		self.assertEqual([s["start"][:16] for s in slots], ["2026-03-23T09:00", "2026-03-30T08:00"])

	def test_a_repeat_with_a_date_as_its_end_still_shows(self):
		slots = self._slots(
			"UID:w\nRRULE:FREQ=DAILY;UNTIL=20261205\nDTSTART:20261203T090000Z\nDTEND:20261203T100000Z"
		)
		self.assertEqual([s["start"][:10] for s in slots], ["2026-12-03", "2026-12-04", "2026-12-05"])

	def test_an_all_day_repeat_lasts_whole_days(self):
		slots = self._slots(
			"UID:w\nRRULE:FREQ=WEEKLY;COUNT=2\nDTSTART;VALUE=DATE:20261203\nDTEND;VALUE=DATE:20261205"
		)
		self.assertEqual(
			[(s["start_date"], s["end_date"]) for s in slots],
			[("2026-12-03", "2026-12-04"), ("2026-12-10", "2026-12-11")],
		)

	def test_private_free_and_cancelled(self):
		base = "UID:a\nDTSTART:20261203T090000Z\nDTEND:20261203T100000Z"
		for lines, flags in (
			("", (False, False, False)),
			("\nCLASS:PUBLIC\nTRANSP:OPAQUE\nSTATUS:CONFIRMED", (False, False, False)),
			("\nCLASS:PRIVATE", (True, False, False)),
			("\nCLASS:CONFIDENTIAL", (True, False, False)),
			("\nTRANSP:TRANSPARENT", (False, True, False)),
			("\nSTATUS:CANCELLED", (False, False, True)),
		):
			(slot,) = self._slots(base + lines)
			self.assertEqual((slot["private"], slot["free"], slot["cancelled"]), flags, lines)

	def test_another_calendar_is_read_with_the_viewers_login(self):
		report = self._report()
		with patch("requests.Session.request", report):
			sync_event.read_slots(OWNER, OTHER, "2026-11-02T00:00:00", "2026-11-08T00:00:00")
		self.assertIn(f"/SOGo/dav/{OWNER}/Calendar/personal/", report.call_args.args[1])
		self.assertEqual(report.call_args.kwargs["auth"], (OTHER, "other-pw"))

	def test_a_long_error_page_or_a_long_network_error_is_logged_not_raised(self):
		page = SimpleNamespace(status_code=502, text="x" * 500, content=b"")
		for requested in (MagicMock(return_value=page), MagicMock(side_effect=requests.ConnectionError("x" * 500))):
			with patch("requests.Session.request", requested), self.assertRaises(CalendarUnavailable):
				sync_event.read_slots(OWNER, OWNER, "2026-11-02T00:00:00", "2026-11-08T00:00:00")

	def test_a_rejected_password_counts_as_not_connected(self):
		with patch("requests.Session.request", MagicMock(return_value=SimpleNamespace(status_code=401, text=""))):
			with self.assertRaises(CalendarNotConnected):
				sync_event.read_slots(OWNER, OWNER, "2026-11-02T00:00:00", "2026-11-08T00:00:00")

	def test_the_cache_keeps_viewers_apart(self):
		args = (OWNER, "2026-11-02T00:00:00", "2026-11-08T00:00:00")
		report = self._report()
		with patch("requests.Session.request", report):
			for viewer in (OWNER, OTHER):
				frappe.set_user(viewer)
				slot_cache.get_slots(*args)
		self.assertEqual([c.kwargs["auth"][0] for c in report.call_args_list], [OWNER, OTHER])

	def test_slot_cache_reuses_one_report_until_refreshed_or_invalidated(self):
		frappe.set_user(OWNER)
		report = self._report()
		args = (OWNER, "2026-11-02T00:00:00", "2026-11-08T00:00:00")
		with patch("requests.Session.request", report):
			first = slot_cache.get_slots(*args)
			slot_cache.get_slots(*args)
			self.assertEqual(report.call_count, 1)
			slot_cache.get_slots(*args, refresh=True)
			self.assertEqual(report.call_count, 2)
			slot_cache.invalidate(OWNER)
			slot_cache.get_slots(*args)
			self.assertEqual(report.call_count, 3)
		self.assertEqual([s["uid"] for s in first], ["leave-1", "meet-1"])

	def test_a_push_drops_the_owners_cached_slots(self):
		frappe.set_user(OWNER)
		args = (OWNER, "2026-11-02T00:00:00", "2026-11-08T00:00:00")
		with patch("requests.Session.request", self._report()):
			slot_cache.get_slots(*args)
		self.assertIsNotNone(frappe.cache.get_value(slot_cache._key(*args), expires=True))
		self._event()  # pushes to OWNER's calendar
		self.assertIsNone(frappe.cache.get_value(slot_cache._key(*args), expires=True))
