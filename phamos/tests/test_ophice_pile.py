# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""My ToDo pile in my personal space on the Ophice map (#2498)."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, today

from phamos.api import ophice_pile, ophice_today, personal_day_plan
from phamos.tests.test_cockpits_day_plan import _ensure_user

USER = "op-a@example.com"
OTHER = "op-b@example.com"


class TestOphicePile(FrappeTestCase):
	def setUp(self):
		mute = patch("frappe.desk.form.assign_to.notify_assignment")
		mute.start()
		self.addCleanup(mute.stop)
		frappe.set_user("Administrator")
		_ensure_user(USER)
		_ensure_user(OTHER)
		frappe.set_user(USER)
		# The cache outlives the rollback.
		frappe.cache.delete_value(f"ophice_pile:{USER}")
		self.addCleanup(frappe.cache.delete_value, f"ophice_pile:{USER}")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _todo(self, description, **more):
		return frappe.get_doc({"doctype": "ToDo", "description": description, "allocated_to": USER, **more}).insert().name

	def _many(self, count, **more):
		"""Straight into the table: 250 inserts with all hooks would take long."""
		names = []
		for number in range(count):
			doc = frappe.get_doc(
				{"doctype": "ToDo", "description": f"Many {number}", "allocated_to": USER, "status": "Open", **more}
			)
			doc.name = f"op-many-{number:04d}"
			doc.db_insert()
			names.append(doc.name)
		return names

	def test_nobody_without_the_ophice_gets_anything(self):
		frappe.set_user("Guest")
		self.assertRaisesRegex(frappe.PermissionError, "Ophice", ophice_pile.get_pile)
		self.assertRaisesRegex(frappe.PermissionError, "Ophice", ophice_pile.get_box, 99)

	def test_only_my_own_open_todos(self):
		mine = self._todo("Call <b>Ben</b>")
		self._todo("Finished", status="Closed")
		frappe.set_user("Administrator")
		self._todo("Not mine", allocated_to=OTHER)
		frappe.set_user(USER)
		pile = ophice_pile.get_pile()
		self.assertEqual([(r["todo"], r["summary"]) for r in pile["rows"]], [(mine, "Call Ben")])
		self.assertEqual(pile["total"], 1)

	def test_what_presses_today_lies_before_old_overdue_ones(self):
		day = getdate("2026-12-23")  # a Wednesday
		row = lambda name, date=None, important=0, creation="2026-12-01": frappe._dict(  # noqa: E731
			name=name, date=date, cockpit_important=important, creation=creation
		)
		rows = [
			row("rest-old"),
			row("rest-new", creation="2026-12-10"),
			row("overdue-long", "2025-01-01"),
			row("overdue-short", "2026-12-22"),
			row("next-week", "2026-12-29"),
			row("friday", "2026-12-25"),
			row("today", "2026-12-23"),
			row("important", important=1),
			row("left", "2026-12-20"),
		]
		self.assertEqual(
			ophice_pile._ordered(rows, ["gone", "left"], day),
			[
				("left", "late"),
				("today", "today"),
				("friday", "week"),
				("important", "other"),
				("overdue-short", "late"),
				("overdue-long", "late"),
				("rest-new", "other"),
				("next-week", "other"),
				("rest-old", "other"),
			],
		)

	def test_ninety_nine_on_the_pile_the_rest_in_boxes(self):
		names = set(self._many(250))
		pile = ophice_pile.get_pile()
		self.assertEqual((len(pile["rows"]), pile["total"]), (99, 250))
		first = ophice_pile.get_box(99)["rows"]
		last = ophice_pile.get_box(199)["rows"]
		self.assertEqual((len(first), len(last)), (100, 51))
		# A small box brings its own ToDos only, and nobody gets more than a box of 100 at once.
		small = ophice_pile.get_box(119, 20)["rows"]
		self.assertEqual([r["todo"] for r in small], [r["todo"] for r in first[20:40]])
		self.assertEqual(len(ophice_pile.get_box(99, 5000)["rows"]), 100)
		# Every ToDo is in exactly one place.
		seen = [r["todo"] for r in [*pile["rows"], *first, *last]]
		self.assertEqual(len(seen), 250)
		self.assertEqual(set(seen), names)

	def test_taking_keeps_the_boxes_as_they_were_until_i_come_again(self):
		self._many(250)
		pile = ophice_pile.get_pile()
		box = [r["todo"] for r in ophice_pile.get_box(99)["rows"]]
		first = pile["rows"][0]["todo"]
		day = ophice_today.plan_today(first)
		self.assertEqual([i["todo"] for i in day["items"]], [first])
		self.assertEqual([r["todo"] for r in ophice_pile.get_box(99)["rows"]], box)
		# The next time the pile is full again, and what I took still lies there, to put it back.
		again = ophice_pile.get_pile()
		self.assertEqual(again["total"], 249)
		self.assertEqual([r["todo"] for r in again["rows"] if r["taken"]], [first])
		self.assertEqual(len([r for r in again["rows"] if not r["taken"]]), 99)
		self.assertEqual(ophice_today.unplan_today(first)["items"], [])
		self.assertEqual(ophice_pile.get_pile()["total"], 250)

	def test_a_box_shows_nothing_that_is_done_or_no_longer_mine(self):
		self._many(101)
		ophice_pile.get_pile()
		gone, given = (r["todo"] for r in ophice_pile.get_box(99)["rows"])
		frappe.db.set_value("ToDo", gone, "status", "Closed")
		frappe.db.set_value("ToDo", given, "allocated_to", OTHER)
		self.assertEqual(ophice_pile.get_box(99)["rows"], [])

	def test_what_was_not_finished_yesterday_is_left_over(self):
		todo = self._todo("Yesterday's")
		self._todo("Due", date=today())
		plan = frappe.get_doc(
			{
				"doctype": personal_day_plan.DOCTYPE,
				"user": USER,
				"date": add_days(today(), -1),
				"status": "Closed",
				"items": [{"todo": todo, "summary": "x", "outcome": "Open"}],
			}
		)
		plan.insert(ignore_permissions=True)
		first = ophice_pile.get_pile()["rows"][0]
		self.assertEqual((first["todo"], first["group"]), (todo, "late"))

	def test_a_closed_day_says_so(self):
		self._todo("One")
		self.assertFalse(ophice_pile.get_pile()["closed"])
		frappe.get_doc(
			{"doctype": personal_day_plan.DOCTYPE, "user": USER, "date": today(), "status": "Closed"}
		).insert(ignore_permissions=True)
		self.assertTrue(ophice_pile.get_pile()["closed"])
