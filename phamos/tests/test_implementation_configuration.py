# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Implementation Configuration, its rules and the signed links to it (#2245)."""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from phamos.configurator.tokens import make_token, verify_token


MODULES = ("_Test CFG Selling", "_Test CFG Accounting")


def make_configuration(modules=(), **values):
	return frappe.get_doc(
		{
			"doctype": "Implementation Configuration",
			"contact_name": "Test Prospect",
			"company_name": "_Test CFG Prospect Ltd",
			"modules": [{"module": module, "target_level": level} for module, level in modules],
			**values,
		}
	).insert(ignore_permissions=True)


class TestImplementationConfiguration(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		for name in MODULES:
			if not frappe.db.exists("Implementation Module", name):
				# db_insert: only the record is needed, not the module's own rules or child tables
				frappe.get_doc(
					{"doctype": "Implementation Module", "name": name, "module_name": name}
				).db_insert()

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_levels_stay_between_1_and_6(self):
		for level in (0, 7):
			with self.subTest(level=level):
				self.assertRaises(frappe.ValidationError, make_configuration, [(MODULES[0], level)])
		configuration = make_configuration([(MODULES[0], 1), (MODULES[1], 6)])
		self.assertEqual(len(configuration.modules), 2)

	def test_felt_depth_stays_between_0_and_10(self):
		configuration = make_configuration([(MODULES[0], 4)])
		configuration.modules[0].felt_depth = 11
		self.assertRaises(frappe.ValidationError, configuration.save)
		configuration.reload()
		configuration.modules[0].felt_depth = 10
		configuration.save()
		self.assertEqual(configuration.modules[0].felt_depth, 10)

	def test_level_defaults_to_4(self):
		configuration = frappe.get_doc(
			{"doctype": "Implementation Configuration", "modules": [{"module": MODULES[0]}]}
		).insert(ignore_permissions=True)
		self.assertEqual(configuration.modules[0].target_level, 4)

	def test_module_keeps_its_go_live_date(self):
		configuration = frappe.get_doc({"doctype": "Implementation Configuration", "modules": [
			{"module": MODULES[0], "go_live_date": "2027-03-31"}, {"module": MODULES[1]}]}).insert(ignore_permissions=True)
		configuration.reload()
		self.assertEqual(str(configuration.modules[0].go_live_date), "2027-03-31")
		self.assertIsNone(configuration.modules[1].go_live_date)

	def test_a_module_only_once(self):
		self.assertRaises(frappe.ValidationError, make_configuration, [(MODULES[0], 3), (MODULES[0], 4)])

	def test_top_priority_follows_priority_order(self):
		configuration = make_configuration(priority_order="budget, time,scope")
		self.assertEqual(
			(configuration.priority_order, configuration.top_priority), ("budget,time,scope", "Budget")
		)
		configuration.priority_order = "scope,budget,time"
		configuration.save()
		self.assertEqual(configuration.top_priority, "Scope")
		configuration.priority_order = "time"
		configuration.save()
		self.assertEqual(configuration.top_priority, "Go-Live Date")
		configuration.priority_order = ""
		configuration.save()
		self.assertFalse(configuration.top_priority)
		self.assertRaises(frappe.ValidationError, make_configuration, priority_order="money,time")
		self.assertRaises(frappe.ValidationError, make_configuration, priority_order="time,time")

	def test_submitted_on_set_once_and_kept(self):
		configuration = make_configuration(submitted_on="2026-01-01 10:00:00")
		self.assertIsNone(configuration.submitted_on)
		configuration.status = "Sent"
		configuration.save()
		submitted_on = configuration.submitted_on
		self.assertTrue(submitted_on)
		configuration.status = "In Review"
		configuration.submitted_on = "2026-01-01 10:00:00"
		configuration.save()
		self.assertEqual(configuration.submitted_on, submitted_on)
		configuration.reload()
		self.assertEqual(str(configuration.submitted_on), str(submitted_on))

	def test_answers_need_a_known_schema(self):
		make_configuration(answers={"schema": 1, "industry": "Retail"})
		make_configuration(answers=None)
		make_configuration(answers={})
		self.assertRaises(frappe.ValidationError, make_configuration, answers={"schema": 99})
		self.assertRaises(frappe.ValidationError, make_configuration, answers={"industry": "Retail"})
		self.assertRaises(frappe.ValidationError, make_configuration, answers="not json")

	def test_skipped_is_a_list_of_keys(self):
		configuration = make_configuration(skipped=["budget", "team_size"])
		configuration.reload()
		self.assertEqual(frappe.parse_json(configuration.skipped), ["budget", "team_size"])
		self.assertRaises(frappe.ValidationError, make_configuration, skipped={"budget": 1})

	def test_to_implementation_items(self):
		configuration = make_configuration([(MODULES[0], 5), (MODULES[1], 2)])
		self.assertEqual(
			configuration.to_implementation_items(),
			[
				{"module": MODULES[0], "target_level": 5, "comments": None},
				{"module": MODULES[1], "target_level": 2, "comments": None},
			],
		)
		# the rows fit Implementation.modules
		item_fields = {df.fieldname for df in frappe.get_meta("Implementation Item").fields}
		self.assertTrue({"module", "target_level", "comments"} <= item_fields)

	def test_hosting_must_be_in_the_configured_item_group(self):
		groups = {}
		for name in ("_Test CFG Hosting", "_Test CFG Other"):
			if not frappe.db.exists("Item Group", name):
				frappe.get_doc(
					{"doctype": "Item Group", "item_group_name": name, "parent_item_group": "All Item Groups"}
				).insert(ignore_permissions=True)
			item_code = f"{name} Item"
			if not frappe.db.exists("Item", item_code):
				frappe.get_doc(
					{
						"doctype": "Item",
						"item_code": item_code,
						"item_group": name,
						"stock_uom": "Nos",
						"is_stock_item": 0,
					}
				).insert(ignore_permissions=True)
			groups[name] = item_code
		frappe.db.set_single_value("Configurator Settings", "hosting_item_group", "_Test CFG Hosting")
		configuration = make_configuration(hosting=groups["_Test CFG Hosting"])
		self.assertRaises(frappe.ValidationError, make_configuration, hosting=groups["_Test CFG Other"])

		# A later change of the settings doesn't block saving the older configuration for something else
		frappe.db.set_single_value("Configurator Settings", "hosting_item_group", "_Test CFG Other")
		configuration.reload()
		configuration.status = "In Review"
		configuration.save(ignore_permissions=True)
		# ... but choosing an Item outside the group is still refused
		frappe.db.set_single_value("Configurator Settings", "hosting_item_group", "_Test CFG Hosting")
		configuration.hosting = groups["_Test CFG Other"]
		self.assertRaises(frappe.ValidationError, configuration.save, ignore_permissions=True)

	def test_token_only_for_its_purpose_and_configuration(self):
		configuration = make_configuration()
		other = make_configuration()
		token = make_token(configuration.name, "summary", 7)
		self.assertTrue(verify_token(configuration.name, "summary", token))
		self.assertFalse(verify_token(configuration.name, "followup", token))
		self.assertFalse(verify_token(other.name, "summary", token))
		self.assertFalse(verify_token(configuration.name, "summary", token + "0"))
		self.assertFalse(verify_token(configuration.name, "summary", ""))
		self.assertFalse(verify_token(configuration.name, "anything", token))
		self.assertRaises(ValueError, make_token, configuration.name, "anything", 7)

	def test_token_expires(self):
		configuration = make_configuration()
		token = make_token(configuration.name, "summary", 2)
		later = add_to_date(now_datetime(), days=3)
		with patch("phamos.marketing.ticketing.now_datetime", return_value=later):
			self.assertFalse(verify_token(configuration.name, "summary", token))
		self.assertTrue(verify_token(configuration.name, "summary", token))

	def test_settings_start_with_guests_off(self):
		meta = frappe.get_meta("Configurator Settings")
		self.assertEqual(meta.get_field("guests_enabled").default, "0")
		self.assertEqual(meta.get_field("max_submissions_per_hour").default, "5")

	def test_guest_cannot_read_a_configuration(self):
		configuration = make_configuration()
		frappe.set_user("Guest")
		self.assertFalse(frappe.has_permission("Implementation Configuration", "read", configuration.name))
		self.assertRaises(frappe.PermissionError, frappe.get_list, "Implementation Configuration")
		doc = frappe.get_doc("Implementation Configuration", configuration.name)
		self.assertRaises(frappe.PermissionError, doc.check_permission, "read")
