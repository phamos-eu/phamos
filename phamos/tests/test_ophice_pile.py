# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The ToDo piles in the personal spaces on the Ophice map (#2498): numbers, never texts."""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase
from frappe.utils import add_days, getdate, today

from phamos.api import ophice_fog, ophice_pile
from phamos.tests.test_cockpits_day_plan import _ensure_user

USER = "op-a@example.com"
OTHER = "op-b@example.com"
WITHOUT_SPACE = "op-c@example.com"


class TestOphicePile(FrappeTestCase):
	def setUp(self):
		mute = patch("frappe.desk.form.assign_to.notify_assignment")
		mute.start()
		self.addCleanup(mute.stop)
		frappe.set_user("Administrator")
		for user in (USER, OTHER, WITHOUT_SPACE):
			_ensure_user(user)
		for user in (USER, OTHER):
			space = frappe.new_doc("Ophice Space")
			space.update({"space_name": user, "space_type": "Personal", "width": 1, "height": 1})
			space.name = f"op-{user}"
			space.append("owners", {"user": user, "source": "Manual"})
			# Straight into the table: the map of the site may be full.
			space.db_insert()
			for row in space.owners:
				row.parent = space.name
				row.db_insert()
		self._switch(0)
		frappe.db.set_single_value("Ophice Settings", "fog", 0)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.clear_document_cache("Ophice Settings", "Ophice Settings")

	def _switch(self, on):
		frappe.db.set_single_value("Ophice Settings", "show_todo_counts", on)

	def _todo(self, user, **more):
		frappe.get_doc({"doctype": "ToDo", "description": "Secret", "allocated_to": user, **more}).insert()

	def test_nobody_without_the_ophice_gets_anything(self):
		self._switch(1)
		customer = frappe.get_doc(
			{
				"doctype": "User",
				"email": "op-web@example.com",
				"first_name": "OP",
				"user_type": "Website User",
				"send_welcome_email": 0,
			}
		).insert(ignore_permissions=True)
		for user in ("Guest", customer.name):
			frappe.set_user(user)
			with self.subTest(user=user):
				self.assertRaisesRegex(frappe.PermissionError, "Ophice", ophice_pile.get_piles)

	def test_colleagues_see_my_numbers_only_with_the_switch(self):
		self._todo(USER)
		self._todo(USER, date=today())
		self._todo(USER, status="Closed")
		self._todo(OTHER, date=add_days(today(), -3))
		self._todo(WITHOUT_SPACE)
		mine = {"late": 0, "today": 1, "week": 0, "other": 1, "boxed": 0}
		frappe.set_user(USER)
		self.assertEqual(ophice_pile.get_piles(), {USER: mine})
		frappe.set_user(OTHER)
		self.assertNotIn(USER, ophice_pile.get_piles())

		self._switch(1)
		piles = ophice_pile.get_piles()
		self.assertEqual(piles[USER], mine)
		self.assertEqual(piles[OTHER], {"late": 1, "today": 0, "week": 0, "other": 0, "boxed": 0})
		# No space on the map, no pile. And nothing but numbers.
		self.assertNotIn(WITHOUT_SPACE, piles)
		self.assertNotIn("Secret", frappe.as_json(piles))

	def test_under_the_fog_only_people_i_have_met(self):
		self._switch(1)
		frappe.db.set_single_value("Ophice Settings", "fog", 1)
		self._todo(USER)
		self._todo(OTHER)
		frappe.set_user(USER)
		self.assertEqual(set(ophice_pile.get_piles()), {USER})
		ophice_fog.meet(USER, OTHER)
		self.assertEqual(set(ophice_pile.get_piles()), {USER, OTHER})
		# Whom I met is no way around the switch.
		self._switch(0)
		self.assertEqual(set(ophice_pile.get_piles()), {USER})

	def test_only_the_first_twenty_lie_on_the_pile(self):
		pile = ophice_pile._pile
		self.assertEqual(
			pile({"late": 987, "today": 9, "week": 5, "other": 1001}),
			{"late": 6, "today": 9, "week": 5, "other": 0, "boxed": 1982},
		)
		self.assertEqual(pile({"today": 30}), {"late": 0, "today": 20, "week": 0, "other": 0, "boxed": 10})
		self.assertEqual(pile({"other": 20})["boxed"], 0)

	def test_the_groups_follow_the_date(self):
		day = getdate("2026-12-23")  # a Wednesday
		for date in (
			"2025-01-01",
			"2026-12-22",
			"2026-12-23",
			"2026-12-24",
			"2026-12-27",
			"2026-12-28",
			None,
		):
			self._todo(USER, date=date)
		counts = {group: count for _user, group, count in ophice_pile._counts({USER}, day)}
		self.assertEqual(counts, {"late": 2, "today": 1, "week": 2, "other": 2})
