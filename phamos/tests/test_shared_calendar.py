# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""My Calendar (#2479): `phamos.api.shared_calendar` against the fake SOGo of this folder."""

import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import shared_calendar
from phamos.mailcow_integration.caldav import slot_cache, sync_event
from phamos.mailcow_integration.caldav.client import CalendarSlow
from phamos.mailcow_integration.caldav.client import dav_password as stored_password
from phamos.tests.fake_sogo import FakeSogo, ics


ME = "cal-me@example.com"
OTHER = "cal-other@example.com"
WEEK = ("2026-12-07", "2026-12-13")
SLOTS = "phamos.mailcow_integration.caldav.sync_event"
CLIENT = "phamos.mailcow_integration.caldav.client"


def _ensure_user(email):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	if "Employee" not in frappe.get_roles(email):
		frappe.get_doc("User", email).add_roles("Employee")
	frappe.db.set_value("User", email, "time_zone", "Europe/Berlin")


class CalendarTestCase(FrappeTestCase):
	"""Two people with mailboxes on a fake SOGo; I am ME. Also for test_calendar_edit."""

	def setUp(self):
		frappe.set_user("Administrator")
		for user in (ME, OTHER):
			_ensure_user(user)
		self.sogo = FakeSogo().start()
		self.addCleanup(self.sogo.stop)
		self.sogo.add_user(ME, "my-pw")
		self.sogo.add_user(OTHER, "other-pw")
		self.passwords = {ME: "my-pw", OTHER: "other-pw"}
		for patcher in (
			patch(f"{SLOTS}.settings", lambda: SimpleNamespace(base_url=self.sogo.url)),
			patch(f"{SLOTS}.dav_password", lambda email: self.passwords.get(email)),
			patch(f"{CLIENT}.settings", lambda: SimpleNamespace(base_url=self.sogo.url)),
			patch(f"{CLIENT}.dav_password", lambda email: self.passwords.get(email)),
			patch.object(shared_calendar, "get_site_timezone", lambda: "Europe/Berlin"),
			patch(f"{SLOTS}.get_site_timezone", lambda: "Europe/Berlin"),
			patch("phamos.mailcow_integration.caldav.ics.get_site_timezone", lambda: "Europe/Berlin"),
		):
			patcher.start()
			self.addCleanup(patcher.stop)
		self._forget()
		self.addCleanup(self._forget)
		frappe.set_user(ME)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _forget(self):
		for user in (ME, OTHER):
			slot_cache.invalidate(user)

	def _event(self, owner=ME, **values):
		"""An Event as the sync left it: sent to Mailcow under its own name."""
		frappe.set_user(owner)
		event = frappe.get_doc(
			{
				"doctype": "Event",
				"subject": "From ERPNext",
				"event_type": "Private",
				"starts_on": "2026-12-08 09:00:00",
				"ends_on": "2026-12-08 10:00:00",
				**values,
			}
		)
		event.flags.skip_mailcow_push = True
		event.insert(ignore_permissions=True, ignore_links=True)
		frappe.set_user(ME)
		return event

	def _calendar(self, start=WEEK[0], end=WEEK[1], **values):
		return shared_calendar.get_my_calendar(start, end, **values)

	def _titles(self, **values):
		return [entry["title"] for entry in self._calendar(**values)["entries"]]


class TestMyCalendar(CalendarTestCase):
	# --- one entry per appointment ------------------------------------------------------------

	def test_an_event_that_is_in_mailcow_shows_once_with_its_record(self):
		event = self._event(
			custom_mailcow_synched=1, reference_doctype="Leave Application", reference_docname="LAP-1"
		)
		self.sogo.put(ME, ics(event.name, "20261208T080000Z", "20261208T090000Z", "From ERPNext"))
		self.sogo.put(ME, ics("only-sogo", "20261209T080000Z", "20261209T090000Z", "From SOGo"))
		answer = self._calendar()
		self.assertEqual(
			[(e["title"], e["start"], e["record"], e["in_mailcow"]) for e in answer["entries"]],
			[
				(
					"From ERPNext",
					"2026-12-08 09:00:00",
					{"doctype": "Leave Application", "name": "LAP-1"},
					True,
				),
				("From SOGo", "2026-12-09 09:00:00", None, True),
			],
		)
		self.assertTrue(answer["available"])
		self.assertIsNone(answer["reason"])

	def test_the_uid_field_counts_like_the_name(self):
		self._event(custom_mailcow_uid="abc")
		self.sogo.put(ME, ics("abc", "20261208T080000Z", "20261208T090000Z", "Same"))
		self.assertEqual(self._titles(), ["Same"])

	def test_an_event_moved_or_deleted_in_sogo_does_not_come_back(self):
		event = self._event(custom_mailcow_synched=1)
		self.assertEqual(self._titles(), [])
		self.sogo.put(ME, ics(event.name, "20261222T080000Z", "20261222T090000Z", "Two weeks later"))
		self.assertEqual(self._titles(refresh=1), [])

	def test_an_event_that_never_reached_mailcow_shows(self):
		self._event(subject="Not sent")
		self._event(subject="Failed", custom_mailcow_synched=1, custom_mailcow_sync_error="412")
		self.assertEqual(sorted(self._titles()), ["Failed", "Not sent"])

	def test_only_my_events_and_those_i_take_part_in(self):
		self._event(owner=OTHER, subject="Private to someone else")
		self._event(owner=OTHER, subject="Public of someone else", event_type="Public")
		self._event(
			owner=OTHER,
			subject="With me",
			custom_mailcow_synched=1,
			event_participants=[{"reference_doctype": "User", "reference_docname": ME, "email": ME}],
		)
		self.assertEqual(self._titles(), ["With me"])

	def test_a_repeating_event_shows_on_each_date(self):
		self._event(
			starts_on="2026-12-03 09:00:00",
			ends_on="2026-12-03 10:00:00",
			repeat_this_event=1,
			repeat_on="Weekly",
			monday=1,
			wednesday=1,
			repeat_till="2026-12-09",
		)
		self.assertEqual(
			[e["start"] for e in self._calendar("2026-11-30", "2026-12-20")["entries"]],
			["2026-12-03 09:00:00", "2026-12-07 09:00:00", "2026-12-09 09:00:00"],
		)

	def test_whole_days_keep_their_dates_and_stay_out_of_the_next_week(self):
		self._event(
			subject="Leave", all_day=1, starts_on="2026-12-11 00:00:00", ends_on="2026-12-13 23:59:59"
		)
		self.sogo.put(ME, ics("fair", "20261213", "20261214", "Fair"))
		rows = [
			(e["title"], e["all_day"], e["start_date"], e["end_date"]) for e in self._calendar()["entries"]
		]
		self.assertEqual(
			rows, [("Leave", True, "2026-12-11", "2026-12-13"), ("Fair", True, "2026-12-13", "2026-12-13")]
		)
		self.assertEqual(self._calendar("2026-12-14", "2026-12-20")["entries"], [])

	def test_the_days_are_those_of_my_time_zone(self):
		frappe.db.set_value("User", ME, "time_zone", "America/New_York")
		self.sogo.put(ME, ics("late", "20261214T030000Z", "20261214T040000Z", "Sunday evening in New York"))
		self.assertEqual(self._titles(), ["Sunday evening in New York"])

	def test_descriptions_are_plain_text_without_our_markers(self):
		event = self._event(
			description='<p>Agenda</p><p><a href="https://meet.example.com/a">Join</a> &amp; talk</p>[MAILCOW-UID: x1]'
		)
		(entry,) = self._calendar()["entries"]
		self.assertEqual(entry["description"], "Agenda\nJoin https://meet.example.com/a & talk")
		record = {"doctype": "Event", "name": event.name}
		link = f"https://an-old-name.example.com:8443/app/event/{event.name}"
		self.assertEqual(shared_calendar._plain_text(f"***** Auto Generated *****\n{link}", record), "")
		self.assertEqual(
			shared_calendar._plain_text("Join <https://meet.example.com/b>", None),
			"Join <https://meet.example.com/b>",
		)

	# --- my mailbox only ----------------------------------------------------------------------

	def test_reads_my_own_mailbox_with_my_own_login(self):
		self.sogo.put(OTHER, ics("secret", "20261208T080000Z", "20261208T090000Z", "Not mine"))
		self.assertEqual(self._titles(), [])
		self.assertEqual(
			{path for _method, path in self.sogo.requests}, {f"/SOGo/dav/{ME}/Calendar/personal/"}
		)

	def test_nobody_without_a_cockpit_gets_in(self):
		frappe.set_user("Guest")
		for call in (self._calendar, shared_calendar.connect_my_calendar):
			self.assertRaises(frappe.PermissionError, call)
		frappe.set_user(ME)
		with patch.object(shared_calendar, "check_app_permission", return_value=False):
			self.assertRaises(frappe.PermissionError, self._calendar)

	def test_at_most_six_weeks(self):
		self._calendar("2026-12-01", "2027-01-11")
		for end in ("2027-01-12", "2026-11-30"):
			self.assertRaises(frappe.ValidationError, self._calendar, "2026-12-01", end)

	# --- the three reasons --------------------------------------------------------------------

	def _assert_only_events(self, reason):
		answer = self._calendar(refresh=1)
		self.assertEqual((answer["available"], answer["reason"], answer["updated_at"]), (False, reason, None))
		self.assertEqual([e["title"] for e in answer["entries"]], ["From ERPNext"])

	def test_without_a_password_or_with_a_rejected_one_my_events_show(self):
		self._event(custom_mailcow_synched=1)
		self.passwords[ME] = "no longer valid"
		self._assert_only_events("not_connected")
		del self.passwords[ME]
		self._assert_only_events("not_connected")

	def test_a_slow_mailcow_is_given_up_after_the_timeout(self):
		self._event(custom_mailcow_synched=1)
		self.sogo.delay = 3
		started = time.monotonic()
		with patch.object(shared_calendar, "READ_TIMEOUT", 1):
			self._assert_only_events("slow")
		self.assertLess(time.monotonic() - started, 2.5)

	def test_an_answer_in_small_pieces_is_cut_off_at_the_timeout(self):
		self.sogo.put(ME, ics("a", "20261208T080000Z", "20261208T090000Z", "A"))
		week = (ME, ME, "2026-12-07T00:00:00", "2026-12-14T00:00:00")
		self.sogo.drip = 0.0001
		self.assertEqual(len(sync_event.read_slots(*week, timeout=5)), 1)  # slow, but in time
		self.sogo.drip = 0.1  # every piece comes well within the timeout, all of them take far longer
		for self.sogo.drip_headers in (False, True):
			self.sogo.cut_off.clear()
			started = time.monotonic()
			with self.subTest(drip_headers=self.sogo.drip_headers), self.assertRaises(CalendarSlow):
				sync_event.read_slots(*week, timeout=1)
			self.assertLess(time.monotonic() - started, 1.5)
			# the request has ended too, not only our waiting for it
			self.assertTrue(self.sogo.cut_off.wait(1))

	def test_a_mailcow_that_is_down(self):
		self._event(custom_mailcow_synched=1)
		self.sogo.down = True
		self._assert_only_events("down")
		with patch(f"{SLOTS}.settings", lambda: SimpleNamespace(base_url="http://127.0.0.1:1")):
			self._assert_only_events("down")

	def test_a_change_in_sogo_shows_after_a_refresh(self):
		self.assertEqual(self._titles(), [])
		self.sogo.put(ME, ics("new", "20261208T080000Z", "20261208T090000Z", "New"))
		self.assertEqual(self._titles(), [])  # the five-minute copy
		self.assertEqual(self._titles(refresh=1), ["New"])

	# --- connecting ---------------------------------------------------------------------------

	def _connect(self, result=None, mailbox=True):
		get_mailbox = MagicMock(return_value=MagicMock(json=lambda: {"username": ME} if mailbox else {}))
		create = MagicMock(return_value=result or [{"type": "success", "msg": ["app_passwd_added"]}])
		with (
			patch.object(shared_calendar, "get_mailbox", get_mailbox),
			patch.object(shared_calendar, "create_app_password", create),
		):
			try:
				return shared_calendar.connect_my_calendar(), create
			except frappe.ValidationError:
				return None, create

	def _stored(self):
		return frappe.get_all("Mailcow DAV Password", {"user": ["in", [ME, OTHER]]}, pluck="user")

	def test_connect_makes_a_password_for_my_mailbox_and_keeps_it_secret(self):
		del self.passwords[ME]
		answer, create = self._connect()
		self.assertEqual(answer, {"connected": True})  # nothing else goes to the browser
		self.assertEqual(create.call_args.kwargs["user_email"], ME)
		self.assertEqual(self._stored(), [ME])
		self.assertEqual(stored_password(ME), create.call_args.kwargs["app_password"])

	def test_connect_keeps_a_password_that_works(self):
		answer, create = self._connect()
		self.assertEqual(answer, {"connected": True})
		create.assert_not_called()

	def test_connect_replaces_a_password_mailcow_rejects(self):
		del self.passwords[ME]
		self._connect()
		self.passwords[ME] = "rejected"
		_answer, create = self._connect()
		create.assert_called_once()
		self.assertEqual(self._stored(), [ME])

	def test_connect_stores_nothing_when_it_fails(self):
		del self.passwords[ME]
		refused = [{"type": "danger", "msg": "access_denied", "log": ["the password we sent"]}]
		with patch.object(shared_calendar.frappe, "log_error") as log:
			self.assertIsNone(self._connect(result=refused)[0])
		self.assertNotIn("the password we sent", str(log.call_args))
		self.assertIsNone(self._connect(mailbox=False)[0])
		self.assertEqual(self._stored(), [])
		self.passwords[ME] = "my-pw"
		self.sogo.down = True
		_answer, create = self._connect()
		create.assert_not_called()

	def test_pull_event_slots_reads_the_same(self):
		self.sogo.put(ME, ics("a", "20261208T080000Z", "20261208T090000Z", "A"))
		slots = sync_event.pull_event_slots("2026-12-07T00:00:00", "2026-12-14T00:00:00")
		self.assertEqual([s["subject"] for s in slots], ["A"])
