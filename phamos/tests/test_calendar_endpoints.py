# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Who may read whose calendar through the calendar endpoints (#2478).

SOGo is replaced by FakeSOGo, which stands in for every HTTP request, so no test reaches a mail
server.
bench --site <site> run-tests --module phamos.tests.test_calendar_endpoints
"""

import base64
import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.mailcow_integration import dav_password, hybrid_meeting
from phamos.mailcow_integration.availability import caldav_read, next_free_slot
from phamos.mailcow_integration.caldav import sync_event
from phamos.patches.v1_0 import delete_employee_availability


VIEWER = "cal-viewer@example.com"
COLLEAGUE = "cal-colleague@example.com"
MANAGER = "cal-manager@example.com"
NO_PASSWORD = "cal-no-password@example.com"
MAILBOX = "cal-team-mailbox@example.com"  # an Email Account, but no User
DAY = "2031-03-04"  # a Tuesday
BASE_URL = "https://mail.example.com"

# One appointment, 10:00 to 11:00 UTC.
MULTISTATUS = """<?xml version="1.0" encoding="utf-8"?>
<D:multistatus xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">
<D:response><D:href>/SOGo/dav/x/Calendar/personal/secret-1.ics</D:href><D:propstat><D:prop>
<C:calendar-data>BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
BEGIN:VEVENT
UID:secret-1
DTSTAMP:20310101T000000Z
DTSTART:20310304T100000Z
DTEND:20310304T110000Z
SUMMARY:Secret meeting
END:VEVENT
END:VCALENDAR
</C:calendar-data></D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>
</D:multistatus>"""


class FakeSOGo:
	"""Answers every HTTP request and remembers who logged in for which URL."""

	def __init__(self):
		self.status = 207
		self.body = MULTISTATUS
		self.calls = []

	def request(self, method, url, headers=None, auth=None, **kwargs):
		if not auth and "Authorization" in (headers or {}):
			auth = base64.b64decode(headers["Authorization"].split()[1]).decode().split(":", 1)
		self.calls.append(SimpleNamespace(method=method, url=url, login=auth and tuple(auth)))
		status, body = (self.status, self.body) if method == "REPORT" else (404, "")
		return SimpleNamespace(status_code=status, text=body, content=body.encode())

	@property
	def logins(self):
		return {call.login for call in self.calls}


def _password(email):
	return f"dav-{email}"


def _ensure_user(email, *roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	frappe.get_doc("User", email).add_roles("Employee", *roles)


def _ensure_dav_password(email):
	if not frappe.db.exists("Mailcow DAV Password", {"user": email}):
		frappe.get_doc(
			{"doctype": "Mailcow DAV Password", "user": email, "dav_password": _password(email)}
		).insert(ignore_permissions=True)


class CalendarEndpointCase(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		for email in (VIEWER, COLLEAGUE, NO_PASSWORD):
			_ensure_user(email)
		_ensure_user(MANAGER, "System Manager")
		for email in (VIEWER, COLLEAGUE, MANAGER, MAILBOX):
			_ensure_dav_password(email)
		if not frappe.db.exists("Email Account", MAILBOX):
			# A real insert would try to log in to the mailbox.
			account = frappe.new_doc("Email Account")
			account.update({"name": MAILBOX, "email_account_name": MAILBOX, "email_id": MAILBOX})
			account.db_insert()

	def setUp(self):
		self.sogo = FakeSOGo()
		settings = frappe._dict(base_url=BASE_URL)
		# The settings are patched, never written: the site may point at a real mail server.
		for patcher in (
			patch(
				"requests.sessions.Session.request",
				lambda session, method, url, **kwargs: self.sogo.request(method, url, **kwargs),
			),
			patch.object(caldav_read, "_settings", return_value=settings),
			patch.object(sync_event, "settings", return_value=settings),
		):
			patcher.start()
			self.addCleanup(patcher.stop)
		self.addCleanup(frappe.set_user, "Administrator")


class TestFreeSlots(CalendarEndpointCase):
	"""`free_slots_for_day` and the Raven bot's slot search."""

	def assert_free_around_the_appointment(self, slots):
		self.assertTrue(slots)
		for slot in slots:
			self.assertTrue(
				slot["end"] <= f"{DAY}T10:00:00+00:00" or slot["start"] >= f"{DAY}T11:00:00+00:00", slot
			)

	def test_my_own_calendar_without_email_account(self):
		frappe.set_user(VIEWER)
		self.assert_free_around_the_appointment(next_free_slot.free_slots_for_day(DAY))
		self.assertEqual(self.sogo.logins, {(VIEWER, _password(VIEWER))})
		self.assertEqual(self.sogo.calls[0].url, f"{BASE_URL}/SOGo/dav/{VIEWER}/Calendar/personal/")

	def test_shared_mailbox_is_read_with_the_viewers_login(self):
		self.assertFalse(frappe.db.exists("User", MAILBOX))
		frappe.set_user(VIEWER)
		self.assert_free_around_the_appointment(next_free_slot.free_slots_for_day(DAY, email_account=MAILBOX))
		self.assertEqual(self.sogo.logins, {(VIEWER, _password(VIEWER))})
		self.assertEqual(self.sogo.calls[0].url, f"{BASE_URL}/SOGo/dav/{MAILBOX}/Calendar/personal/")

	def test_unshared_mailbox_gives_a_message_and_no_slots(self):
		self.sogo.body = ""
		for user in (VIEWER, MANAGER):
			for status in (403, 404):
				with self.subTest(user=user, status=status):
					self.sogo.status = status
					self.sogo.calls.clear()
					frappe.clear_messages()
					frappe.set_user(user)
					with self.assertRaises(caldav_read.CalendarNotSharedError):
						next_free_slot.free_slots_for_day(DAY, email_account=MAILBOX)
					self.assertIn("not shared with you", str(frappe.get_message_log()))
					# No second try with the mailbox's own login.
					self.assertEqual(self.sogo.logins, {(user, _password(user))})

	def test_a_login_page_is_not_a_free_day(self):
		self.sogo.status, self.sogo.body = 200, "<html>Log in</html>"
		frappe.set_user(VIEWER)
		with self.assertRaises(caldav_read.CalDAVReadError):
			next_free_slot.free_slots_for_day(DAY, email_account=MAILBOX)

	def test_viewer_without_dav_password(self):
		frappe.clear_messages()
		frappe.set_user(NO_PASSWORD)
		with self.assertRaises(caldav_read.CalDAVReadError):
			next_free_slot.free_slots_for_day(DAY, email_account=MAILBOX)
		self.assertIn("No DAV app password", str(frappe.get_message_log()))
		self.assertEqual(self.sogo.calls, [])

	def test_unknown_email_account_never_falls_back_to_my_calendar(self):
		frappe.set_user(VIEWER)
		with self.assertRaises(frappe.ValidationError):
			next_free_slot.free_slots_for_day(DAY, email_account="no-such-account")
		self.assertEqual(self.sogo.calls, [])

	def test_raven_bot_reads_the_recipient_with_the_recipients_login(self):
		frappe.set_user(VIEWER)
		self.assertEqual(len(next_free_slot.next_three_free_slots_for_user(COLLEAGUE)), 3)
		self.assertEqual(self.sogo.logins, {(COLLEAGUE, _password(COLLEAGUE))})


class TestGenerateDavPassword(CalendarEndpointCase):
	def setUp(self):
		super().setUp()
		mailbox = SimpleNamespace(json=lambda: {"username": NO_PASSWORD})
		for name, value in (("get_mailbox", mailbox), ("create_app_password", None)):
			patcher = patch.object(dav_password, name, return_value=value)
			setattr(self, name, patcher.start())
			self.addCleanup(patcher.stop)

	def test_without_permission_mailcow_is_never_called(self):
		frappe.set_user(VIEWER)
		for email in (VIEWER, NO_PASSWORD):  # with and without an existing record
			with self.subTest(email=email):
				self.assertRaises(frappe.PermissionError, dav_password.generate_dav_password, email)
		self.get_mailbox.assert_not_called()
		self.create_app_password.assert_not_called()
		self.assertEqual(self.sogo.calls, [])

	def test_the_password_is_stored_but_not_returned(self):
		frappe.db.savepoint("dav_password")
		self.addCleanup(frappe.db.rollback, save_point="dav_password")
		frappe.set_user(MANAGER)
		result = dav_password.generate_dav_password(NO_PASSWORD)
		self.assertEqual(result, {"status": "ok", "user": NO_PASSWORD})
		sent = self.create_app_password.call_args.kwargs["app_password"]
		self.assertEqual(caldav_read._dav_pw(NO_PASSWORD), sent)


class TestPullEventsIsGone(FrappeTestCase):
	def test_no_endpoint_and_no_list_button(self):
		self.assertFalse(hasattr(sync_event, "pull_events"))
		self.assertNotIn("Event", frappe.get_module("phamos.hooks").doctype_list_js)


class TestProposals(CalendarEndpointCase):
	def test_a_broken_list_is_refused_before_anything_is_sent(self):
		good = {"start": f"{DAY} 10:00:00", "end": f"{DAY} 11:00:00"}
		frappe.set_user(VIEWER)
		for proposals in (5, "abc", {"a": 1}, [good, 5], [good, {"start": good["start"]}]):
			with self.subTest(proposals):
				payload = json.dumps({"proposals": proposals, "recipients": COLLEAGUE})
				with self.assertRaisesRegex(frappe.ValidationError, "needs a start and an end"):
					hybrid_meeting.create_proposals_and_send_email(payload)
		self.assertEqual(self.sogo.calls, [])

	def test_a_date_that_does_not_work_is_refused_before_anything_is_sent(self):
		good = {"start": f"{DAY} 10:00:00", "end": f"{DAY} 11:00:00"}
		broken = [
			{"start": good["end"], "end": good["start"]},
			{**good, "end": 5},
			*({**good, "start": start} for start in ("tomorrow", "2026-02-30 10:00:00")),
			# the ISO parser reads these, the Event refuses them
			*({**good, "end": f"{DAY}{end}"} for end in ("T11:00:00+01:00", "T11:00:00Z", " 24:00")),
		]
		frappe.set_user(VIEWER)
		for proposal in broken:
			with self.subTest(proposal):
				payload = json.dumps({"proposals": [good, proposal], "recipients": COLLEAGUE})
				with self.assertRaisesRegex(frappe.ValidationError, "start and end of proposal 2"):
					hybrid_meeting.create_proposals_and_send_email(payload)
		self.assertEqual(self.sogo.calls, [])

	def test_dates_that_work_are_read(self):
		for value in (f"{DAY} 10:00:00", f"{DAY}T10:00", f"{DAY} 10:00:00.000000", str(DAY)):
			with self.subTest(value):
				self.assertEqual(str(hybrid_meeting._moment(value).date()), str(DAY))


class TestOldCalendarPagesAreGone(FrappeTestCase):
	"""The patch that removes what #2481 replaced."""

	PAGES = ("mailcow-calander", "employee-appointment-1")

	def _run(self):
		# dropping a table commits, a test must not
		# in_migrate: Frappe 16 deletes a standard page only in a migration
		with patch.object(frappe.db, "sql_ddl") as sql_ddl, patch.dict(frappe.flags, in_migrate=True):
			delete_employee_availability.execute()
		sql_ddl.assert_called_once_with("drop table if exists `tabEmployee Availability`")

	def test_the_pages_are_deleted_and_a_second_run_does_nothing(self):
		for name in self.PAGES:
			if not frappe.db.exists("Page", name):
				# db_insert: a real insert writes the files of a standard page
				page = frappe.new_doc("Page", page_name=name, title=name, module="Phamos", standard="Yes")
				page.name = name
				page.db_insert()
		for _run in range(2):
			self._run()
			self.assertEqual(frappe.get_all("Page", {"name": ("in", self.PAGES)}), [])
