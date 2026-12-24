# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Calendars of several people at once (#2481): `phamos.api.people_calendars` against the fake SOGo."""

import json
import time
from unittest.mock import patch

import frappe
from frappe.utils import getdate

from phamos.api import calendar_access as access
from phamos.api import ophice
from phamos.api import people_calendars as people
from phamos.mailcow_integration.caldav import read_many, sharing, slot_cache
from phamos.mailcow_integration.caldav.client import CalendarSlow
from phamos.tests.calendar_case import ANNA, BEN, BUSY, CARLA, DILAN, IN_FULL, CalendarCase
from phamos.tests.fake_sogo import ics


MONDAY, SUNDAY = "2026-12-07", "2026-12-13"
AS_MOMENTS = (f"{MONDAY}T00:00:00+00:00", f"{SUNDAY}T00:00:00+00:00")
NOBODY = "cal-access-nobody@example.com"


class TestPeopleCalendars(CalendarCase):
	def setUp(self):
		super().setUp()
		self.jobs, self.messages = [], []
		for patcher in (
			patch.object(people.frappe, "enqueue", lambda method, **kwargs: self.jobs.append(kwargs)),
			patch.object(people.frappe, "publish_realtime", self._publish),
		):
			patcher.start()
			self.addCleanup(patcher.stop)

	def _publish(self, event=None, message=None, user=None, **_kwargs):
		if event == people.EVENT:  # saving a document also sends something
			self.messages.append((event, message, user))

	def _get(self, *calendars, viewer=ANNA, **kwargs):
		with self._as(viewer):
			answer = people.get_calendars(json.dumps(calendars), MONDAY, SUNDAY, **kwargs)
		return {row["calendar"]: row for row in answer["people"]}

	def _work(self, viewer=ANNA):
		"""Run the waiting jobs as the user who started them, like the queue does."""
		jobs, self.jobs = self.jobs, []
		with self._as(viewer):
			for job in jobs:
				people.load_calendars(job["calendars"], job["start"], job["end"])

	def _read(self, *calendars, **kwargs):
		self._get(*calendars, **kwargs)
		self._work()
		return self._get(*calendars)

	# --- what I see ----------------------------------------------------------------------------

	def test_one_answer_has_every_level(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		self.sogo.share(CARLA, ANNA, *BUSY)
		self._appointment(CARLA, "secret", "Secret title")
		rows = self._read(BEN, CARLA, DILAN)

		self.assertEqual((rows[BEN]["level"], rows[BEN]["complete"]), ("details", True))
		self.assertEqual(sorted(e["title"] or "" for e in rows[BEN]["entries"]), ["", "", "PUBLIC title"])
		self.assertEqual((rows[CARLA]["level"], rows[CARLA]["available"]), ("busy", True))
		self.assertEqual(len(rows[CARLA]["entries"]), 1)
		self.assertNotIn("Secret", json.dumps(rows[CARLA]))
		self.assertEqual((rows[DILAN]["available"], rows[DILAN]["reason"]), (False, "no_calendar"))
		self.assertTrue(rows[DILAN]["colleague"], "can be invited all the same")
		self.assertEqual({login for _method, _owner, login in self.sogo.logins}, {ANNA})

	def test_not_shared_is_never_an_empty_calendar(self):
		for refused in ({}, {ANNA: ["None"]}, {ANNA: ["ObjectCreator"]}):  # the last one answers "nothing"
			self.sogo.shares[BEN] = refused
			row = self._read(BEN, refresh=1)[BEN]
			self.assertEqual((row["available"], row["reason"], row["entries"]), (False, "not_shared", []))
			self.assertEqual((row["level"], row["complete"], row["requested"]), ("none", False, False))
		self._ask()
		self.assertTrue(self._get(BEN)[BEN]["requested"])

	def test_an_empty_answer_without_my_rights_is_not_free(self):
		self.sogo.share(CARLA, ANNA, *BUSY)
		with patch.object(sharing, "ask_my_roles", side_effect=OSError("no answer")):
			row = self._read(CARLA)[CARLA]
		self.assertFalse(row["available"])
		self.assertEqual(row["reason"], "down")

	def test_hidden_appointments_make_a_calendar_incomplete(self):
		self.sogo.share(BEN, ANNA, "PublicViewer")
		row = self._read(BEN)[BEN]
		self.assertEqual((row["available"], row["complete"]), (True, False))

	def test_one_meeting_of_two_people_has_two_ids(self):
		for person in (BEN, CARLA):
			self.sogo.share(person, ANNA, *IN_FULL)
			self._appointment(person, "meeting", "Meeting")
		rows = self._read(BEN, CARLA)
		entries = [entry for row in rows.values() for entry in row["entries"]]
		self.assertEqual(len({entry["id"] for entry in entries}), len(entries))
		self.assertEqual({entry["person"] for entry in rows[CARLA]["entries"]}, {CARLA})
		self.assertEqual({entry["read_only"] for entry in entries}, {"other"})

	def test_a_new_share_shows_after_approval_without_a_refresh(self):
		self.assertEqual(self._read(BEN)[BEN]["reason"], "not_shared")
		self._decide(self._ask(), "details")
		self.assertTrue(self._read(BEN)[BEN]["available"])

	# --- answering at once ---------------------------------------------------------------------

	def test_the_answer_never_waits_for_mailcow(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		row = self._get(BEN)[BEN]
		self.assertEqual((row["loading"], row["available"], row["entries"]), (True, False, []))
		self.assertEqual(self.sogo.requests, [])
		self.assertEqual([job["calendars"] for job in self.jobs], [[BEN]])
		self._get(BEN)
		self.assertEqual(len(self.jobs), 1, "asking again starts no second job")

	def test_the_rest_arrives_for_me_alone(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		self._get(BEN, CARLA)
		self._work()
		self.assertEqual({(event, user) for event, _message, user in self.messages}, {(people.EVENT, ANNA)})
		sent = {message["person"]["calendar"]: message for _event, message, _user in self.messages}
		self.assertEqual((sent[BEN]["start"], sent[BEN]["end"]), (MONDAY, SUNDAY))
		self.assertEqual(sent[BEN]["person"], self._get(BEN)[BEN])
		self.assertEqual(sent[CARLA]["person"]["reason"], "not_shared")
		self.assertEqual(self.jobs, [])

	def test_refresh_keeps_showing_the_old_copy(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		self._read(BEN)
		self._appointment(BEN, "new", "New one")
		row = self._get(BEN, refresh=1)[BEN]
		self.assertEqual((row["loading"], row["available"], len(row["entries"])), (True, True, 3))
		self._work()
		self.assertEqual(len(self._get(BEN)[BEN]["entries"]), 4)

	def test_a_copy_belongs_to_one_viewer(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		self._read(BEN)
		self.assertEqual(self._get(BEN, viewer=CARLA)[BEN]["entries"], [])

	def test_a_copy_does_not_show_once_access_is_gone(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		self._read(BEN)
		self.assertTrue(self._get(BEN)[BEN]["entries"])
		slot_cache.store_my_roles(BEN, ANNA, [])  # what any other question has found out meanwhile
		row = self._get(BEN)[BEN]
		self.assertEqual((row["available"], row["reason"], row["entries"]), (False, "not_shared", []))

	# --- slow and broken mailboxes -------------------------------------------------------------

	def test_a_slow_mailbox_does_not_stop_the_others(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		self.sogo.share(CARLA, ANNA, *BUSY)
		self.sogo.delays[BEN] = 3
		self._get(BEN, CARLA)
		before = time.monotonic()
		with patch.object(read_many.read_many, "__defaults__", (1,)):
			self._work()
		self.assertLess(time.monotonic() - before, 2)
		self.assertEqual([m["person"]["calendar"] for _event, m, _user in self.messages], [CARLA, BEN])
		rows = self._get(BEN, CARLA)
		self.assertTrue(rows[CARLA]["available"])
		self.assertEqual((rows[BEN]["available"], rows[BEN]["reason"]), (False, "slow"))
		self.assertEqual(self.jobs, [], "a slow mailbox gets a minute of rest")
		self._get(BEN, refresh=1)
		self.assertEqual(len(self.jobs), 1)

	def test_the_question_about_my_rights_has_as_much_time_as_the_appointments(self):
		self.sogo.share(CARLA, ANNA, *BUSY)
		self.sogo.delays[CARLA] = 0.6
		with patch.object(sharing, "TIMEOUT", 0.2):  # the usual limit
			found = dict(read_many.read_many([CARLA], ANNA, *AS_MOMENTS, timeout=3))
		self.assertEqual((found[CARLA].slots, found[CARLA].error), ([], None))

	def test_an_empty_calendar_without_my_rights_is_slow_and_not_empty(self):
		self.sogo.share(CARLA, ANNA, *BUSY)
		with patch.object(sharing, "ask_my_roles", lambda *_args: time.sleep(1)):
			found = dict(read_many.read_many([CARLA], ANNA, *AS_MOMENTS, timeout=0.5))
		self.assertIsInstance(found[CARLA].error, CalendarSlow)

	def test_a_mailbox_that_answers_in_small_pieces_leaves_nothing_behind(self):
		self.sogo.share(BEN, ANNA, *IN_FULL)
		self.sogo.drip = 0.1  # every piece comes in time, all of them would take minutes
		before = time.monotonic()
		found = dict(read_many.read_many([BEN], ANNA, *AS_MOMENTS, timeout=0.5))
		self.assertLess(time.monotonic() - before, 1.5)
		self.assertIsInstance(found[BEN].error, CalendarSlow)
		self.assertTrue(self.sogo.cut_off.wait(2), "the request itself has ended too")

	def test_mailcow_down(self):
		self.sogo.down = True
		self.assertEqual(self._read(BEN)[BEN]["reason"], "down")

	def test_ten_calendars_are_read_side_by_side(self):
		names = [f"cal-access-{number}@example.com" for number in range(10)]
		for name in names:
			self.sogo.add_user(name)
			self.sogo.share(name, ANNA, *BUSY)
		self.sogo.put(names[9], ics("last", "20261208T080000Z", "20261208T090000Z", "Last"))
		self.sogo.delay = 0.3
		before = time.monotonic()
		found = dict(read_many.read_many(names, ANNA, *AS_MOMENTS))
		self.assertLess(time.monotonic() - before, 2.5)  # one after another: 6 seconds
		self.assertEqual([len(found[name].slots) for name in names], [0] * 9 + [1])

	def test_my_own_calendar_is_not_connected(self):
		self.sogo.share(BEN, DILAN, *IN_FULL)
		self._get(BEN, viewer=DILAN)
		self._work(viewer=DILAN)
		row = self._get(BEN, viewer=DILAN)[BEN]
		self.assertEqual((row["available"], row["reason"]), (False, "not_connected"))

	# --- who may ask ---------------------------------------------------------------------------

	def test_ten_people_at_most(self):
		for calendars in ([], [f"{number}@example.com" for number in range(11)]):
			with self._as(ANNA), self.assertRaises(frappe.ValidationError):
				people.get_calendars(json.dumps(calendars), MONDAY, SUNDAY)

	def test_something_other_than_a_list_of_mailboxes_is_refused(self):
		for calendars in ("5", '"ben"', '{"a": 1}', "[[1]]", '[{"a": 1}]', "[5]", "[", 5, [[BEN]]):
			with self.subTest(calendars), self._as(ANNA):
				with self.assertRaisesRegex(frappe.ValidationError, "list of people is not valid"):
					people.get_calendars(calendars, MONDAY, SUNDAY)
		self.assertEqual(self.sogo.requests, [])

	def test_guests_customers_and_a_switched_off_site_are_refused(self):
		calls = (people.get_colleagues, lambda: people.get_calendars([BEN], MONDAY, SUNDAY))
		for call in calls:
			with self._as("Guest"), self.assertRaises(frappe.PermissionError):
				call()
		self._switch(0)
		for call in calls:
			with self._as(ANNA), self.assertRaises(frappe.PermissionError):
				call()
		with self._as(ANNA):
			self.assertFalse(access.shows_colleagues_calendars())
			people.load_calendars([BEN], MONDAY, SUNDAY)
		self.assertEqual((self.sogo.requests, self.messages), ([], []))

	def test_somebody_who_is_not_a_colleague_is_not_asked_for(self):
		row = self._read(NOBODY)[NOBODY]
		self.assertEqual((row["full_name"], row["colleague"], row["reason"]), ("", False, "no_calendar"))
		with self._as(ANNA):
			people.load_calendars([NOBODY], MONDAY, SUNDAY)
		self.assertEqual(self.sogo.requests, [])

	def test_colleagues_to_choose_from(self):
		with self._as(ANNA):
			rows = {row["calendar"]: row["connected"] for row in people.get_colleagues()}
		self.assertEqual(
			{k: v for k, v in rows.items() if "cal-access" in k}, {BEN: True, CARLA: True, DILAN: False}
		)
		self.assertEqual(self.sogo.requests, [])

	def test_the_ophice_knows_whether_to_show_calendars(self):
		for on in (1, 0):
			self._switch(on)
			with self._as(ANNA):
				self.assertEqual(ophice.get_space()["calendars"], bool(on))

	def test_days_off_are_public_holidays_and_not_weekends(self):
		rows = [
			{"holiday_date": "2026-12-08", "description": "Test Day", "weekly_off": 0},
			{"holiday_date": "2026-12-12", "description": "Saturday", "weekly_off": 1},
		]
		holidays = frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": "People Calendars Test",
				"from_date": "2026-01-01",
				"to_date": "2026-12-31",
				"holidays": rows,
			}
		).insert(ignore_permissions=True)
		with patch.object(people, "_holiday_list", lambda _employee: holidays.name):
			self.assertEqual(people._days_off([ANNA, BEN], getdate(MONDAY), getdate(SUNDAY)), ["2026-12-08"])
