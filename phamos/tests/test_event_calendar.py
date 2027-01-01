# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The Desk calendar of Event shows the chosen start of a weekly repeat, also when its weekday is
not ticked (phamos/phamos#1992, rule from #1991).

bench --site <site> run-tests --module phamos.tests.test_event_calendar
"""

import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase


OWNER = "event-calendar-owner@example.com"
OTHER = "event-calendar-other@example.com"
SUBJECT = "Event calendar test"
CALENDAR_METHOD = "frappe.desk.doctype.event.event.get_events"


def _ensure_user(email):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)


class TestEventCalendar(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		_ensure_user(OWNER)
		_ensure_user(OTHER)
		# no invite leaves the test
		push = patch("phamos.mailcow_integration.caldav.sync_event.on_upsert")
		push.start()
		self.addCleanup(push.stop)
		self.addCleanup(frappe.set_user, "Administrator")

	def _event(self, starts_on="2026-12-03 09:00:00", ends_on="2026-12-03 10:00:00", days=("monday", "wednesday"), **values):
		"""Weekly from Thu 03.12.2026, on Mondays and Wednesdays unless told otherwise."""
		event = frappe.get_doc(
			{
				"doctype": "Event",
				"subject": SUBJECT,
				"event_type": "Private",
				"starts_on": starts_on,
				"ends_on": ends_on,
				"repeat_this_event": 1,
				"repeat_on": "Weekly",
				**dict.fromkeys(days, 1),
				**values,
			}
		).insert(ignore_permissions=True)
		event.db_set("owner", OWNER)
		return event

	def _calendar(self, event, start="2026-11-30", end="2026-12-13", user=OWNER, filters=None):
		"""The days on which the user's Desk calendar shows the event, requested as Desk does."""
		frappe.set_user(user)
		method = frappe.get_attr(frappe.override_whitelisted_method(CALENDAR_METHOD))
		rows = method(start=start, end=end, filters=json.dumps(filters or []))
		return [row for row in rows if row.name == event.name]

	def _days(self, *args, **kwargs):
		return sorted(str(row.starts_on.date()) for row in self._calendar(*args, **kwargs))

	def test_a_start_outside_the_ticked_weekdays_shows_and_then_the_ticked_weekdays(self):
		self.assertEqual(self._days(self._event()), ["2026-12-03", "2026-12-07", "2026-12-09"])

	def test_a_start_on_a_ticked_weekday_shows_once(self):
		event = self._event(days=("monday", "thursday"))
		self.assertEqual(self._days(event), ["2026-12-03", "2026-12-07", "2026-12-10"])

	def test_the_start_shows_only_in_the_range_that_holds_it(self):
		event = self._event()
		self.assertEqual(self._days(event, start="2026-12-04"), ["2026-12-07", "2026-12-09"])
		self.assertEqual(self._days(event, start="2026-11-23", end="2026-12-02"), [])
		self.assertEqual(self._days(event, start="2026-12-03", end="2026-12-03"), ["2026-12-03"])

	def test_the_added_row_looks_like_the_others(self):
		first, second = self._calendar(self._event(), end="2026-12-07")
		if first.starts_on > second.starts_on:
			first, second = second, first
		self.assertEqual(set(first), set(second))
		self.assertEqual(str(first.ends_on), "2026-12-03 10:00:00")

	def test_other_repeats_and_single_events_are_unchanged(self):
		daily = self._event(repeat_on="Daily", days=(), repeat_till="2026-12-05")
		single = self._event(repeat_this_event=0, repeat_on="", days=())
		self.assertEqual(self._days(daily), ["2026-12-03", "2026-12-04", "2026-12-05"])
		self.assertEqual(self._days(single), ["2026-12-03"])

	def test_someone_elses_private_event_stays_hidden_until_it_is_shared(self):
		event = self._event()
		self.assertEqual(self._days(event, user=OTHER), [])
		frappe.set_user("Administrator")
		frappe.share.add_docshare(
			"Event", event.name, OTHER, read=1, flags={"ignore_share_permission": True}
		)
		self.assertEqual(self._days(event, user=OTHER), ["2026-12-03", "2026-12-07", "2026-12-09"])

	def test_only_a_system_manager_reads_another_users_calendar(self):
		frappe.set_user(OTHER)
		method = frappe.get_attr(frappe.override_whitelisted_method(CALENDAR_METHOD))
		# frappe.only_for lets everyone pass while in_test is set
		with patch.dict(frappe.flags, {"in_test": False}):
			self.assertRaises(frappe.PermissionError, method, "2026-11-30", "2026-12-13", user=OWNER)

	def test_the_calendars_filters_also_apply_to_the_start(self):
		event = self._event()
		match = [["Event", "subject", "like", f"%{SUBJECT}%", False]]
		no_match = [["Event", "subject", "like", "%something else%", False]]
		self.assertEqual(self._days(event, filters=match), ["2026-12-03", "2026-12-07", "2026-12-09"])
		self.assertEqual(self._days(event, filters=no_match), [])

	def test_a_closed_event_does_not_show(self):
		self.assertEqual(self._days(self._event(status="Closed")), [])
