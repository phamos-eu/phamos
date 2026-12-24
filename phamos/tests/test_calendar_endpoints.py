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
from frappe.tests.utils import FrappeTestCase

from phamos.mailcow_integration import dav_password
from phamos.mailcow_integration.availability import caldav_read, next_free_slot
from phamos.mailcow_integration.caldav import sync_event
from phamos.phamos.doctype.employee_availability import employee_availability
from phamos.phamos.page.employee_appointment_1 import employee_appointment_1
from phamos.phamos.page.mailcow_calander import mailcow_calander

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


def _ensure_employee(email):
	"""A bare row is enough: the endpoints only read user_id."""
	name = f"_T-{email}"
	if not frappe.db.exists("Employee", name):
		employee = frappe.new_doc("Employee")
		employee.update({"name": name, "employee_name": name, "user_id": email, "status": "Active"})
		employee.db_insert()
	return name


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
		cls.employees = {email: _ensure_employee(email) for email in (VIEWER, COLLEAGUE)}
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


class TestEmployeeCalendars(CalendarEndpointCase):
	"""Endpoints that log in as the calendar's owner: my own calendar, or System Manager."""

	def endpoints(self, email):
		employee = self.employees[email]
		availability = employee_availability
		return {
			"pull_mailcow_events": lambda: availability.pull_mailcow_events(employee, DAY),
			"get_booked_slots_for_day": lambda: availability.get_booked_slots_for_day(employee, DAY),
			"get_employee_availability_calendar_events": lambda: (
				availability.get_employee_availability_calendar_events(DAY, DAY, {"employee": employee})
			),
			"get_busy_slots": lambda: availability.get_busy_slots(employee, DAY, DAY),
			"get_free_slots": lambda: availability.get_free_slots(employee, DAY, DAY),
			"get_calendar_events": lambda: mailcow_calander.get_calendar_events(employee, DAY, DAY),
			"get_common_free_slots": lambda: (
				employee_appointment_1.get_common_free_slots(email, email, DAY, DAY)
			),
		}

	def assert_all_readable(self, user, owner):
		for name, call in self.endpoints(owner).items():
			with self.subTest(endpoint=name):
				self.sogo.calls.clear()
				frappe.set_user(user)
				self.assertTrue(call())
				self.assertEqual(self.sogo.logins, {(owner, _password(owner))})
				self.assertEqual(frappe.session.user, user)

	def test_my_own_calendar(self):
		self.assert_all_readable(VIEWER, VIEWER)
		frappe.set_user(VIEWER)
		payload = employee_availability.pull_mailcow_events(self.employees[VIEWER], DAY)
		self.assertEqual([e["title"] for e in payload["events"]], ["Secret meeting"])

	def test_a_colleagues_calendar_is_closed(self):
		for name, call in self.endpoints(COLLEAGUE).items():
			with self.subTest(endpoint=name):
				frappe.set_user(VIEWER)
				self.assertRaises(frappe.PermissionError, call)
		self.assertEqual(self.sogo.calls, [])

	def test_common_free_slots_need_access_to_both_calendars(self):
		frappe.set_user(VIEWER)
		for pair in ((VIEWER, COLLEAGUE), (COLLEAGUE, VIEWER)):
			with self.subTest(pair=pair):
				self.assertRaises(
					frappe.PermissionError, employee_appointment_1.get_common_free_slots, *pair, DAY, DAY
				)
		self.assertEqual(self.sogo.calls, [])

	def test_system_manager_reads_any_calendar(self):
		self.assert_all_readable(MANAGER, COLLEAGUE)

	def test_unknown_employee_and_address_look_like_a_closed_calendar(self):
		frappe.set_user(VIEWER)
		self.assertRaises(frappe.PermissionError, employee_availability.get_busy_slots, "no-such", DAY, DAY)
		self.assertRaises(
			frappe.PermissionError,
			employee_appointment_1.get_common_free_slots,
			"no-such@example.com",
			VIEWER,
			DAY,
			DAY,
		)

	def test_mailcow_calander_page_is_for_system_managers(self):
		path = frappe.get_app_path("phamos", "phamos", "page", "mailcow_calander", "mailcow_calander.json")
		with open(path) as f:
			self.assertEqual([row["role"] for row in json.load(f)["roles"]], ["System Manager"])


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
