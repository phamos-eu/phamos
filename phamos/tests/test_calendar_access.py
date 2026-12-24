# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Who may see whose calendar (#2480): `phamos.api.calendar_access` against the fake SOGo."""

import json
import time
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, now_datetime

from phamos.api import calendar_access as access
from phamos.api import shared_calendar
from phamos.mailcow_integration.caldav import sharing, slot_cache, sync_event
from phamos.mailcow_integration.caldav.client import (
	CalendarNotConnected,
	CalendarNotShared,
	CalendarUnavailable,
)
from phamos.tests.fake_sogo import EVERYONE, MAILCOW_DEFAULT, FakeSogo, ics


ANNA, BEN, CARLA = (f"cal-access-{name}@example.com" for name in ("anna", "ben", "carla"))
DILAN = "cal-access-dilan@example.com"  # works here, but has not connected a calendar
PEOPLE = (ANNA, BEN, CARLA, DILAN)
WEEK = ("2026-12-07T00:00:00+00:00", "2026-12-14T00:00:00+00:00")
CALDAV = "phamos.mailcow_integration.caldav"
IN_FULL = ["PublicViewer", "ConfidentialDAndTViewer", "PrivateDAndTViewer"]
BUSY = ["PublicDAndTViewer", "ConfidentialDAndTViewer", "PrivateDAndTViewer"]


def _ensure_person(email):
	if not frappe.db.exists("User", email):
		name = email.split("@")[0].rpartition("-")[2].title()
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": name,
				"last_name": "Access",
				"send_welcome_email": 0,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc("User", email).add_roles("Employee")
	if not frappe.db.exists("Employee", {"user_id": email}):
		employee = frappe.get_doc(
			{"doctype": "Employee", "first_name": email, "user_id": email, "status": "Active"}
		)
		# only the link between user and employee matters here
		employee.name = f"TEST-{email}"
		employee.db_insert()


def _connect(email):
	frappe.db.delete(access.CONNECTION, {"user": email})
	frappe.get_doc({"doctype": access.CONNECTION, "user": email, "dav_password": f"pw-{email}"}).insert(
		ignore_permissions=True
	)


class TestCalendarAccess(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# once for all tests, making users is slow; FrappeTestCase rolls the class back at the end
		for person in PEOPLE:
			_ensure_person(person)

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("before_test")
		# on a site with real people nobody but the four counts, and no saved login is read
		frappe.db.delete(access.CONNECTION)
		frappe.db.delete(access.SHARE)
		frappe.db.delete(access.REQUEST)
		self.sogo = FakeSogo().start()
		self.addCleanup(self.sogo.stop)
		for person in PEOPLE:
			self.sogo.add_user(person, f"pw-{person}")
			if person != DILAN:
				_connect(person)
		for klass in ("PUBLIC", "CONFIDENTIAL", "PRIVATE"):
			self._appointment(
				BEN, klass, f"{klass} title", f"CLASS:{klass}", "LOCATION:Room 1", "DESCRIPTION:Notes"
			)
		settings = SimpleNamespace(base_url=self.sogo.url)
		for patcher in (
			patch(f"{CALDAV}.sync_event.settings", lambda: settings),
			patch(f"{CALDAV}.sharing.settings", lambda: settings),
			patch.object(access, "_sogo_url", lambda mailbox: f"{self.sogo.url}/{mailbox}"),
		):
			patcher.start()
			self.addCleanup(patcher.stop)
		self._switch(1)
		self._forget()
		self.addCleanup(self._forget)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="before_test")
		frappe.clear_document_cache("Mailcow Settings")
		for person in PEOPLE:
			frappe.clear_cache(user=person)  # roles added in a test

	def _forget(self):
		for person in PEOPLE:
			slot_cache.invalidate(person)

	def _switch(self, on):
		frappe.db.set_single_value("Mailcow Settings", "show_colleagues_calendars", on)

	def _appointment(self, owner, uid, title, *lines):
		self.sogo.put(owner, ics(uid, "20261208T080000Z", "20261208T090000Z", title, *lines))

	@contextmanager
	def _as(self, user):
		before = frappe.session.user
		frappe.set_user(user)
		try:
			yield
		finally:
			frappe.set_user(before)

	def _titles(self, viewer=ANNA, calendar=BEN):
		with self._as(viewer):
			return sorted(slot["subject"] or "Busy" for slot in slot_cache.get_slots(calendar, *WEEK))

	def _ask(self, person=ANNA, calendar=BEN, **values):
		with self._as(person):
			access.ask(calendar, **values)
		return frappe.db.get_value(access.REQUEST, {"calendar": calendar, "requested_by": person}, "name")

	def _decide(self, request, decision, person=BEN):
		with self._as(person):
			return access.decide(request, decision)

	def _shares(self, person=BEN):
		with self._as(person):
			return {row["person"]: (row["level"], row["set_by"]) for row in access.my_access()["shares"]}

	def _todos(self, request, status="Open"):
		filters = {"reference_type": access.REQUEST, "reference_name": request, "status": status}
		return frappe.get_all("ToDo", filters, pluck="allocated_to")

	def _notifications(self, user):
		return frappe.get_all(
			"Notification Log", {"for_user": user, "document_type": access.REQUEST}, pluck="subject"
		)

	# --- reading ------------------------------------------------------------------------------

	def test_somebody_elses_calendar_is_read_with_my_login_only(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		self.assertEqual(self._titles(), ["Busy", "Busy", "PUBLIC title"])
		self.assertEqual({(owner, login) for _m, owner, login in self.sogo.logins}, {(BEN, ANNA)})

	def test_not_shared_is_not_free_and_not_down_also_for_a_system_manager(self):
		with self._as("Administrator"):
			frappe.get_doc("User", ANNA).add_roles("System Manager")
		for refused in (None, ["None"], ["ObjectCreator"]):  # the last one gets an empty calendar
			self.sogo.shares[BEN] = {ANNA: refused} if refused else {}
			with self._as(ANNA), patch.object(frappe, "log_error") as log:
				with self.assertRaises(CalendarNotShared) as error:
					slot_cache.get_slots(BEN, *WEEK, refresh=True)
				self.assertEqual(error.exception.reason, "not_shared")
				log.assert_not_called()
		self.assertNotIn((BEN, BEN), {(owner, login) for _m, owner, login in self.sogo.logins})

	def test_a_shared_calendar_without_appointments_is_empty(self):
		self.sogo.share(CARLA, ANNA, *BUSY)
		self.assertEqual(self._titles(calendar=CARLA), [])

	def test_without_a_login_of_my_own_i_see_no_calendar(self):
		self.sogo.share(BEN, DILAN, *IN_FULL)
		with self._as(DILAN), self.assertRaises(CalendarNotConnected):
			slot_cache.get_slots(BEN, *WEEK)

	def test_date_and_time_only_has_no_words_at_all(self):
		self.sogo.share(BEN, ANNA, *BUSY)
		with self._as(ANNA):
			slots = slot_cache.get_slots(BEN, *WEEK)
		self.assertEqual([slot["busy_only"] for slot in slots], [True] * 3)
		for word in ("title", "Room", "Notes", "event)"):
			self.assertNotIn(word, json.dumps(slots))

	def test_two_viewers_do_not_share_a_copy(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		self.sogo.share(BEN, CARLA, *BUSY)
		self.assertIn("PUBLIC title", self._titles(ANNA))
		self.assertEqual(self._titles(CARLA), ["Busy"] * 3)
		self.assertIn("PUBLIC title", self._titles(ANNA))

	def test_two_viewers_do_not_share_their_rights(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		for viewer, expected in ((ANNA, "details"), (CARLA, "none"), (ANNA, "details")):
			with self._as(viewer):
				self.assertEqual(access.get_levels([BEN])[BEN]["level"], expected)

	def test_free_and_cancelled_ones_are_only_for_their_owner(self):
		self._appointment(BEN, "free", "Focus", "TRANSP:TRANSPARENT")
		self._appointment(BEN, "off", "Called off", "STATUS:CANCELLED")
		self.sogo.share(BEN, ANNA, *IN_FULL)
		self.assertEqual(self._titles(ANNA), ["Busy", "Busy", "PUBLIC title"])
		self.assertEqual(len(self._titles(BEN)), 5)

	# --- what rights mean ---------------------------------------------------------------------

	def test_levels(self):
		for roles, expected in (
			([], ("none", False, False)),
			(BUSY, ("busy", True, False)),
			(IN_FULL, ("details", True, False)),
			(["PublicViewer"], ("details", False, False)),
			(["PrivateDAndTViewer"], ("busy", False, False)),
			(["ObjectCreator"], ("none", False, True)),
			(["PublicModifier", "PrivateViewer", "ConfidentialResponder"], ("details", True, True)),
		):
			self.assertEqual(
				(sharing.level(roles), sharing.is_complete(roles), sharing.may_change(roles)), expected, roles
			)

	# --- asking -------------------------------------------------------------------------------

	def test_asking_makes_one_todo_and_one_notification(self):
		request = self._ask(reason="<b>Planning</b> the fair")
		self.assertEqual(self._todos(request), [BEN])
		text = frappe.db.get_value("ToDo", {"reference_name": request}, "description")
		self.assertIn("Anna Access asks to see your calendar.", text)
		self.assertNotIn("Planning", text)  # a ToDo has more readers than the request
		(subject,) = self._notifications(BEN)
		self.assertNotIn("Planning", subject)  # may go out as a mail
		self.assertRaises(frappe.ValidationError, self._ask)
		self.assertEqual(self._todos(request), [BEN])
		with self._as(BEN):
			(row,) = access.my_access()["requests"]
			self.assertEqual((row["person"], row["full_name"]), (ANNA, "Anna Access"))
			self.assertEqual(row["reason"], "<b>Planning</b> the fair")
			self.assertEqual(shared_calendar._sharing(BEN), {"requests": 1})
		self.assertEqual(self.sogo.roles(BEN, ANNA), [])

	def test_only_calendars_that_can_be_shared_can_be_asked_for(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		for calendar in (ANNA, DILAN, BEN, "nobody@example.com"):
			self.assertRaises(frappe.ValidationError, self._ask, calendar=calendar)
		self.assertRaises(frappe.ValidationError, self._ask, person=DILAN)
		self.assertEqual(frappe.db.count(access.REQUEST), 0)

	def test_busy_times_can_become_details(self):
		self.sogo.share(BEN, ANNA, *BUSY)
		self._decide(self._ask(), "details")
		self.assertEqual(self.sogo.roles(BEN, ANNA), IN_FULL)

	def test_and_show_them_mine(self):
		self._ask(show_mine=1)
		self.assertEqual(self.sogo.roles(ANNA, BEN), IN_FULL)
		self.assertEqual(self.sogo.roles(BEN, ANNA), [])

	# --- deciding -----------------------------------------------------------------------------

	def test_approve_shows_normal_ones_in_full_and_private_ones_as_busy(self):
		request = self._ask()
		with self.assertRaises(CalendarNotShared):
			self._titles()
		answer = self._decide(request, "details")
		self.assertEqual((answer["status"], answer["share"]["level"]), ("Approved", "details"))
		self.assertEqual(self.sogo.roles(BEN, ANNA), IN_FULL)
		self.assertEqual(self._titles(), ["Busy", "Busy", "PUBLIC title"])
		self.assertEqual((self._todos(request), self._todos(request, "Closed")), ([], [BEN]))
		self.assertEqual(self._notifications(ANNA), ["Ben Access now shares their calendar with you."])
		self.assertEqual(self._shares(), {ANNA: ("details", "request")})
		self.assertRaises(frappe.ValidationError, self._decide, request, "decline")

	def test_approve_busy_times_only(self):
		self._decide(self._ask(), "busy")
		self.assertEqual(self.sogo.roles(BEN, ANNA), BUSY)
		self.assertEqual(self._titles(), ["Busy"] * 3)

	def test_decline_shares_nothing_and_tells_the_requester(self):
		request = self._ask()
		self.assertEqual(self._decide(request, "decline"), {"status": "Declined", "share": None})
		self.assertEqual(self.sogo.roles(BEN, ANNA), [])
		self.assertEqual(self._todos(request), [])
		self.assertEqual(
			self._notifications(ANNA), ["Ben Access declined your request to see their calendar."]
		)
		self._ask()  # may ask again

	def test_only_the_owner_decides(self):
		request = self._ask()
		with self._as("Administrator"):
			frappe.get_doc("User", CARLA).add_roles("System Manager")
		for person in (ANNA, CARLA):
			self.assertRaises(frappe.PermissionError, self._decide, request, "details", person)
		self.assertRaises(frappe.PermissionError, self._decide, "no such request", "details")
		self.assertEqual(self.sogo.roles(BEN, ANNA), [])

	def test_a_request_is_read_by_its_two_people_only(self):
		request = self._ask()
		with self._as("Administrator"):
			frappe.get_doc("User", CARLA).add_roles("System Manager")
		for person, expected in ((ANNA, True), (BEN, True), (CARLA, False)):
			with self._as(person):
				self.assertEqual(
					bool(
						frappe.has_permission(access.REQUEST, "read", frappe.get_doc(access.REQUEST, request))
					),
					expected,
				)
				self.assertEqual(frappe.get_list(access.REQUEST, pluck="name"), [request] if expected else [])

	def test_when_sogo_refuses_the_request_stays_open(self):
		request = self._ask()
		frappe.db.savepoint("asked")
		for trouble in ("refused", "down"):
			with patch.object(sharing, "set_roles", side_effect=sharing.SharingRefused("no")):
				if trouble == "down":
					self.sogo.down = True
				with self.assertRaises(frappe.ValidationError):
					self._decide(request, "details")
			# what the end of a failed web request does
			frappe.db.rollback(save_point="asked")
			self.assertEqual(frappe.db.get_value(access.REQUEST, request, "status"), "Requested")
			self.assertEqual(self._todos(request), [BEN])
			self.assertEqual(self._notifications(ANNA), [])

	def test_a_refusal_is_logged_although_the_click_is_rolled_back(self):
		with patch.object(frappe, "log_error") as log:
			# the fake, like SOGo, refuses a share of the owner with themselves
			self.assertRaises(sharing.SharingRefused, sharing.set_roles, BEN, [BEN], BUSY)
		self.assertTrue(log.call_args.kwargs["defer_insert"])

	def test_the_owners_login_that_no_longer_works_says_so(self):
		request = self._ask()
		self.sogo.passwords[BEN] = ["changed"]
		with self.assertRaisesRegex(frappe.ValidationError, "not connected"):
			self._decide(request, "details")

	# --- shares made in SOGo ------------------------------------------------------------------

	def test_rights_to_change_appointments_are_never_touched(self):
		request = self._ask()
		self.sogo.share(BEN, ANNA, "PublicDAndTViewer", "ObjectCreator")
		self.assertRaises(frappe.ValidationError, self._decide, request, "details")
		self.assertEqual(self.sogo.roles(BEN, ANNA), ["PublicDAndTViewer", "ObjectCreator"])
		with self._as(BEN):
			self.assertRaises(frappe.ValidationError, access.withdraw, ANNA)

	def test_a_wider_share_made_in_sogo_stays(self):
		request = self._ask()
		wide = ["PublicModifier", "PrivateViewer", "ConfidentialViewer"]
		self.sogo.share(BEN, ANNA, *wide)
		self.assertEqual(self._decide(request, "busy")["share"]["set_by"], "sogo")
		self.assertEqual(self.sogo.roles(BEN, ANNA), wide)

	def test_withdraw_takes_back_our_shares_only(self):
		self._decide(self._ask(), "details")
		self._titles()
		self.sogo.share(BEN, CARLA, *IN_FULL)
		self.assertEqual(self._shares(), {ANNA: ("details", "request"), CARLA: ("details", "sogo")})
		with self._as(BEN):
			self.assertRaises(frappe.ValidationError, access.withdraw, CARLA)
			self.assertEqual(access.withdraw(ANNA), {"share": None})
		self.assertEqual(self._shares(), {CARLA: ("details", "sogo")})
		with self.assertRaises(CalendarNotShared):  # the copy is gone too
			self._titles()
		self.assertEqual(self.sogo.mails, [])

	def test_a_share_changed_in_sogo_is_no_longer_ours(self):
		self._decide(self._ask(), "details")
		self.sogo.share(BEN, ANNA, "PublicViewer", "PrivateViewer")
		self.assertEqual(self._shares(), {ANNA: ("details", "sogo")})
		with self._as(BEN):
			self.assertRaises(frappe.ValidationError, access.withdraw, ANNA)

	def test_withdraw_also_works_where_mailcow_shares_with_everyone(self):
		"""Without an entry of their own a person falls back to what everyone sees."""
		self._decide(self._ask(), "details")
		self.sogo.default_roles = MAILCOW_DEFAULT
		with self._as(BEN):
			self.assertEqual(access.my_access()["everyone"], "details")
			access.withdraw(ANNA)
		with self.assertRaises(CalendarNotShared):
			self._titles(ANNA)
		self.assertIn("PUBLIC title", self._titles(CARLA))

	# --- all colleagues see busy times --------------------------------------------------------

	def _busy_times(self, on, person=BEN):
		with self._as(person):
			return access.share_busy_times(on)

	def test_busy_times_for_everyone_without_a_share(self):
		self.sogo.share(BEN, CARLA, *IN_FULL)
		answer = self._busy_times(1)
		self.assertTrue(answer["share_busy_times"])
		self.assertEqual(self.sogo.shares[BEN], {CARLA: IN_FULL, ANNA: BUSY})  # not Dilan, not Ben
		self.assertEqual(self._shares(), {ANNA: ("busy", "busy_times"), CARLA: ("details", "sogo")})
		self._busy_times(0)
		self.assertEqual(self._shares(), {CARLA: ("details", "sogo")})
		self._busy_times(1)
		self.assertEqual(self.sogo.roles(BEN, ANNA), BUSY)
		self.assertEqual(self.sogo.mails, [])

	def test_busy_times_leave_alone_what_was_decided_in_sogo(self):
		self.sogo.share(BEN, ANNA, "None")
		self._busy_times(1)
		self.assertEqual(self.sogo.roles(BEN, ANNA), ["None"])
		self.assertEqual(self.sogo.roles(BEN, CARLA), BUSY)
		self.sogo.share(BEN, CARLA, "PublicDAndTViewer")
		self._busy_times(0)
		self.assertEqual(self.sogo.roles(BEN, CARLA), ["PublicDAndTViewer"])

	def test_busy_times_never_take_away_what_everyone_sees(self):
		self.sogo.share(BEN, EVERYONE, "PublicViewer")
		self._busy_times(1)
		self.assertEqual(list(self.sogo.shares[BEN]), [EVERYONE])

	def test_withdraw_goes_back_to_busy_times_while_they_are_on(self):
		self._decide(self._ask(), "details")
		self._busy_times(1)
		self.assertEqual(self.sogo.roles(BEN, ANNA), IN_FULL)
		with self._as(BEN):
			self.assertEqual(access.withdraw(ANNA)["share"]["set_by"], "busy_times")
		self.assertEqual(self.sogo.roles(BEN, ANNA), BUSY)

	def test_the_daily_job_follows_who_joins_and_leaves(self):
		self._busy_times(1)
		_connect(DILAN)
		frappe.db.set_value("Employee", {"user_id": CARLA}, "status", "Left")
		access.update_busy_times()
		self.assertEqual(self.sogo.shares[BEN], {ANNA: BUSY, CARLA: ["None"], DILAN: BUSY})
		self.assertEqual(self.sogo.shares[ANNA], {})  # never turned it on

	def test_the_daily_job_does_nothing_while_the_site_switch_is_off(self):
		self._busy_times(1)
		_connect(DILAN)
		self._switch(0)
		self.sogo.logins.clear()
		access.update_busy_times()
		access.update_busy_times_of(BEN)
		self.assertEqual(self.sogo.logins, [])

	def test_the_daily_job_survives_a_mailcow_that_is_down(self):
		self._busy_times(1)
		self.sogo.down = True
		with patch.object(frappe, "log_error") as log:
			access.update_busy_times()
		self.assertTrue(log.called)

	# --- the list -----------------------------------------------------------------------------

	def test_my_access_says_what_i_see(self):
		self.sogo.share(BEN, ANNA, "PublicDAndTViewer")
		self._ask(calendar=CARLA)
		with self._as(ANNA):
			answer = access.my_access()
		rows = {row["calendar"]: row for row in answer["calendars"] if row["calendar"] in PEOPLE}
		self.assertEqual(set(rows), {BEN, CARLA, DILAN})
		self.assertEqual(
			{c: (r["connected"], r["level"], r["complete"], r["requested"]) for c, r in rows.items()},
			{
				BEN: (True, "busy", False, False),
				CARLA: (True, "none", False, True),
				DILAN: (False, None, False, False),
			},
		)
		self.assertEqual((answer["everyone"], answer["reason"]), ("none", None))
		self.assertNotIn("pw-", json.dumps(answer, default=str))

	def test_my_access_without_a_connection_or_an_answer(self):
		with self._as(DILAN):
			self.assertEqual(access.my_access()["reason"], "not_connected")
		self.sogo.delay = 2
		started = time.monotonic()
		with patch.object(sharing, "TIMEOUT", 0.5), self._as(ANNA):
			answer = access.my_access()
		self.assertLess(time.monotonic() - started, 1.8)
		self.assertEqual((answer["reason"], answer["shares"]), ("slow", []))
		self.assertEqual({row["level"] for row in answer["calendars"]}, {None})

	# --- the gate -----------------------------------------------------------------------------

	def _calls(self):
		return (
			access.my_access,
			lambda: access.ask(BEN),
			lambda: access.decide("x", "details"),
			lambda: access.withdraw(ANNA),
			lambda: access.share_busy_times(1),
		)

	def test_nothing_works_for_guests_or_while_the_switch_is_off(self):
		for call in self._calls():
			with self._as("Guest"):
				self.assertRaises(frappe.PermissionError, call)
		self._switch(0)
		with self._as(ANNA):
			for call in self._calls():
				self.assertRaises(frappe.PermissionError, call)
			self.assertIsNone(shared_calendar._sharing(ANNA))
		self.assertEqual(self.sogo.logins, [])

	# --- tidying up ---------------------------------------------------------------------------

	def test_decided_requests_go_after_180_days(self):
		old, recent, waiting = self._ask(), self._ask(calendar=CARLA), self._ask(person=CARLA)
		self._decide(old, "decline")
		self._decide(recent, "decline", CARLA)
		frappe.db.set_value(access.REQUEST, old, "decided_on", add_days(now_datetime(), -181))
		frappe.db.set_value(access.REQUEST, recent, "decided_on", add_days(now_datetime(), -179))
		frappe.db.set_value(access.REQUEST, waiting, "creation", add_days(now_datetime(), -400))
		access.delete_decided_requests()
		self.assertEqual(set(frappe.get_all(access.REQUEST, pluck="name")), {recent, waiting})
		self.assertEqual(self._todos(old, "Closed"), [])
		self.assertFalse(frappe.db.exists("Notification Log", {"document_name": old}))
		self.assertFalse(frappe.db.exists("Deleted Document", {"deleted_name": old}))

	def test_a_slot_read_reports_a_silent_sogo(self):
		"""An empty calendar whose rights can't be checked is not free either."""
		self.sogo.share(CARLA, ANNA, *BUSY)
		with patch.object(sharing, "read_my_roles", return_value={CARLA: None}), self._as(ANNA):
			self.assertRaises(CalendarUnavailable, sync_event.read_slots, CARLA, ANNA, *WEEK)
