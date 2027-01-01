# Copyright (c) 2026, phamos.eu and contributors
# See license.txt

"""Activity Cost from the Employment Contract and who may see costing rates (phamos/phamos#2411).

Uses its own test employee, Activity Type and user; everything is rolled back.
"""

import unittest
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase
from frappe.utils import add_days, flt, nowdate

from phamos.phamos import activity_cost
from phamos.setup.activity_cost_privacy import (
	ACTIVITY_COST_ROLES,
	COST_READER_DOCTYPES,
	COST_READERS,
	COSTING_FIELDS,
	after_migrate,
)

SETTINGS = "phamos Settings"
ACTIVITY_TYPE = "_Test Activity Cost Type"
PROJECTS_USER = "activity-cost-test-projects-user@example.com"


class TestCostingRate(unittest.TestCase):
	"""The formula alone, no database."""

	def employed(self, **values):
		return frappe._dict(
			{
				"contract_type": "Employed",
				"base_monthly_gross": 5000,
				"weekly_hours": 40,
				"working_days_per_week": 5,
				"leave_days_per_year": 30,
				**values,
			}
		)

	def test_rate_is_yearly_cost_over_yearly_hours(self):
		# 60,000 a year ÷ (40 × 52 − 30 days × 8 h) = 60,000 ÷ 1,840
		rate, reason = activity_cost.compute_costing_rate(self.employed())
		self.assertIsNone(reason)
		self.assertAlmostEqual(rate, 60000 / 1840)

	def test_part_time_leave_day_is_an_average_working_day(self):
		# 20 h over 4 days: a leave day is 5 h; 24 leave days → 120 h off 1,040 h
		contract = self.employed(base_monthly_gross=2500, weekly_hours=20, working_days_per_week=4, leave_days_per_year=24)
		rate, _ = activity_cost.compute_costing_rate(contract)
		self.assertAlmostEqual(rate, 30000 / 920)

	def test_surcharge_raises_employed_cost(self):
		rate, _ = activity_cost.compute_costing_rate(self.employed(), surcharge=21)
		self.assertAlmostEqual(rate, 60000 * 1.21 / 1840)

	def test_external_has_no_surcharge_and_no_leave(self):
		contract = self.employed(contract_type="External", working_days_per_week=0, leave_days_per_year=0)
		rate, reason = activity_cost.compute_costing_rate(contract, surcharge=21)
		self.assertIsNone(reason)
		self.assertAlmostEqual(rate, 60000 / 2080)

	def test_missing_hours_are_skipped_not_divided(self):
		for values, reason in (
			({"weekly_hours": 0}, activity_cost.REASON_NO_HOURS),
			({"weekly_hours": None}, activity_cost.REASON_NO_HOURS),
			({"working_days_per_week": 0}, activity_cost.REASON_NO_WORKING_DAYS),
			({"leave_days_per_year": 400}, activity_cost.REASON_NO_WORKING_TIME),
			({"base_monthly_gross": 0}, activity_cost.REASON_NO_AMOUNT),
		):
			with self.subTest(values=values):
				self.assertEqual(activity_cost.compute_costing_rate(self.employed(**values)), (None, reason))


class TestActivityCostSync(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.company = (frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name"))
		if not self.company:
			raise unittest.SkipTest("needs a company")
		if not frappe.db.exists("Activity Type", ACTIVITY_TYPE):
			frappe.get_doc({"doctype": "Activity Type", "activity_type": ACTIVITY_TYPE}).insert()
		frappe.db.set_single_value(SETTINGS, "fallback_activity_type", ACTIVITY_TYPE)
		frappe.db.set_single_value(SETTINGS, activity_cost.SYNC_SWITCH_FIELD, 0)
		frappe.db.set_single_value(SETTINGS, activity_cost.SURCHARGE_FIELD, 0)
		self.employee = self.make_employee("Cost", "Tester")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def make_employee(self, first, last, user_id=None):
		return (
			frappe.get_doc(
				{
					"doctype": "Employee",
					"first_name": first,
					"last_name": last,
					"gender": frappe.db.get_value("Gender", {}, "name"),
					"date_of_birth": "1990-01-01",
					"date_of_joining": "2020-01-01",
					"company": self.company,
					"status": "Active",
					"user_id": user_id,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def contract(self, employee=None, effective_from=None, **values):
		doc = frappe.get_doc(
			{
				"doctype": "Employment Contract",
				"employee": employee or self.employee,
				"company": self.company,
				"contract_type": "Employed",
				"effective_from": effective_from or add_days(nowdate(), -30),
				"currency": frappe.get_cached_value("Company", self.company, "default_currency"),
				"fte_percentage": 100,
				"full_time_hours_per_week": 40,
				"yearly_gross_full_time": 60000,
				"full_time_leave_days": 30,
				**values,
			}
		).insert(ignore_permissions=True)
		doc.submit()
		return doc

	def costing_rate(self, employee=None):
		return frappe.db.get_value(
			"Activity Cost", {"employee": employee or self.employee, "activity_type": ACTIVITY_TYPE}, "costing_rate"
		)

	def test_switch_off_does_nothing_on_submit(self):
		self.contract()
		self.assertIsNone(self.costing_rate())

	def test_switch_on_writes_rate_on_submit_and_clears_on_cancel(self):
		frappe.db.set_single_value(SETTINGS, activity_cost.SYNC_SWITCH_FIELD, 1)
		doc = self.contract()
		self.assertAlmostEqual(flt(self.costing_rate()), flt(60000 / 1840, 2))
		doc.cancel()
		self.assertEqual(flt(self.costing_rate()), 0)

	def test_failing_sync_does_not_block_the_contract(self):
		frappe.db.set_single_value(SETTINGS, activity_cost.SYNC_SWITCH_FIELD, 1)
		with patch.object(activity_cost, "sync_employee", side_effect=frappe.ValidationError("boom")):
			doc = self.contract()
		self.assertEqual(doc.docstatus, 1)
		self.assertIsNone(self.costing_rate())

	def test_future_contract_waits_for_its_start(self):
		frappe.db.set_single_value(SETTINGS, activity_cost.SYNC_SWITCH_FIELD, 1)
		self.contract(effective_from=add_days(nowdate(), 10))
		self.assertIsNone(self.costing_rate())
		outcome, _ = activity_cost.sync_employee(self.employee, on_date=add_days(nowdate(), 10))
		self.assertEqual(outcome, "created")

	def test_billing_rate_is_untouched(self):
		frappe.get_doc(
			{"doctype": "Activity Cost", "employee": self.employee, "activity_type": ACTIVITY_TYPE, "billing_rate": 120, "costing_rate": 1}
		).insert()
		self.contract()
		self.assertEqual(activity_cost.sync_employee(self.employee), ("updated", None))
		row = frappe.db.get_value(
			"Activity Cost", {"employee": self.employee, "activity_type": ACTIVITY_TYPE}, ["billing_rate", "costing_rate"], as_dict=True
		)
		self.assertEqual(flt(row.billing_rate), 120)
		self.assertAlmostEqual(flt(row.costing_rate), flt(60000 / 1840, 2))
		self.assertEqual(activity_cost.sync_employee(self.employee), ("unchanged", None))

	def test_surcharge_from_settings(self):
		frappe.db.set_single_value(SETTINGS, activity_cost.SURCHARGE_FIELD, 20)
		self.contract()
		activity_cost.sync_employee(self.employee)
		self.assertAlmostEqual(flt(self.costing_rate()), flt(60000 * 1.2 / 1840, 2))

	def test_without_fallback_nothing_happens(self):
		frappe.db.set_single_value(SETTINGS, "fallback_activity_type", None)
		self.contract()
		with patch.object(activity_cost, "employees_with_contracts", return_value=[self.employee]):
			summary = activity_cost.update_activity_costs()
		self.assertIn("error", summary)
		self.assertFalse(frappe.db.exists("Activity Cost", {"employee": self.employee}))

	def test_button_summary_works_with_switch_off_and_holds_no_rates(self):
		self.contract()
		external = self.make_employee("Cost", "External")
		self.contract(external, contract_type="External", monthly_amount=4000, fte_percentage=50)
		# A contract without hours cannot be saved, so break one in the database.
		broken = self.make_employee("Cost", "Broken")
		name = self.contract(broken).name
		frappe.db.set_value("Employment Contract", name, "weekly_hours", 0)

		# Only the test employees: the site's real contracts stay out of the test.
		with patch.object(activity_cost, "employees_with_contracts", return_value=[self.employee, external, broken]):
			summary = activity_cost.update_activity_costs()
		self.assertEqual(summary["activity_type"], ACTIVITY_TYPE)
		self.assertEqual((summary["created"], summary["updated"], summary["cleared"]), (2, 0, 0))
		self.assertIn(
			{"employee": broken, "employee_name": "Cost Broken", "reason": activity_cost.REASON_NO_HOURS},
			summary["skipped"],
		)
		self.assertIsNone(self.costing_rate(broken))
		self.assertAlmostEqual(flt(self.costing_rate(external)), flt(4000 * 12 / (20 * 52), 2))
		# Counts and employee IDs only: no rate or salary anywhere in the result.
		self.assertNotIn("rate", frappe.as_json(summary).lower())

	def test_button_is_for_hr_and_system_managers(self):
		make_projects_user()
		frappe.set_user(PROJECTS_USER)
		self.assertRaises(frappe.PermissionError, activity_cost.update_activity_costs)


class TestCostingPrivacy(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		# Inside the test's transaction, so it also holds on a fresh CI site; idempotent here.
		after_migrate()
		self.company = (frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name"))
		if not self.company:
			raise unittest.SkipTest("needs a company")
		if not frappe.db.exists("Activity Type", ACTIVITY_TYPE):
			frappe.get_doc({"doctype": "Activity Type", "activity_type": ACTIVITY_TYPE}).insert()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		# The rollback may undo what after_migrate wrote; drop meta cached from it.
		for doctype in (*COSTING_FIELDS, "Activity Cost"):
			frappe.clear_cache(doctype=doctype)

	def test_costing_fields_on_their_permlevel(self):
		for doctype, (permlevel, fieldnames) in COSTING_FIELDS.items():
			meta = frappe.get_meta(doctype)
			for fieldname in fieldnames:
				with self.subTest(doctype=doctype, fieldname=fieldname):
					self.assertEqual(meta.get_field(fieldname).permlevel, permlevel)

	def test_projects_user_cannot_read_task_and_project_costs(self):
		make_projects_user()
		frappe.set_user(PROJECTS_USER)
		for doctype in COST_READER_DOCTYPES:
			permlevel = COSTING_FIELDS[doctype][0]
			with self.subTest(doctype=doctype):
				self.assertNotIn(permlevel, frappe.new_doc(doctype).get_permlevel_access("read"))
		frappe.set_user("Administrator")
		for doctype in COST_READER_DOCTYPES:
			readers = set(
				frappe.get_all(
					"Custom DocPerm",
					filters={"parent": doctype, "permlevel": COSTING_FIELDS[doctype][0], "read": 1},
					pluck="role",
				)
			)
			self.assertTrue(set(COST_READERS) <= readers)

	def test_activity_cost_only_for_hr_accounts_and_system_managers(self):
		roles = set(frappe.get_all("Custom DocPerm", filters={"parent": "Activity Cost", "read": 1}, pluck="role"))
		self.assertEqual(roles, set(ACTIVITY_COST_ROLES))
		make_projects_user()
		frappe.set_user(PROJECTS_USER)
		self.assertFalse(frappe.has_permission("Activity Cost", "read"))

	def test_projects_user_submits_timesheet_and_erpnext_still_costs_it(self):
		user = make_projects_user()
		employee = (
			frappe.get_doc(
				{
					"doctype": "Employee",
					"first_name": "Cost",
					"last_name": "Timesheet",
					"gender": frappe.db.get_value("Gender", {}, "name"),
					"date_of_birth": "1990-01-01",
					"date_of_joining": "2020-01-01",
					"company": self.company,
					"status": "Active",
					"user_id": user,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		frappe.get_doc(
			{"doctype": "Activity Cost", "employee": employee, "activity_type": ACTIVITY_TYPE, "costing_rate": 50}
		).insert()

		frappe.set_user(PROJECTS_USER)
		# What the Timesheet form asks when a row gets an Activity Type: no rate for this user.
		self.assertEqual(flt(activity_cost.get_activity_cost(employee, ACTIVITY_TYPE)["costing_rate"]), 0)
		timesheet = frappe.get_doc(
			{
				"doctype": "Timesheet",
				"company": self.company,
				"employee": employee,
				"time_logs": [
					{
						"activity_type": ACTIVITY_TYPE,
						"from_time": "2031-03-03 09:00:00",
						"to_time": "2031-03-03 11:00:00",
						"hours": 2,
					}
				],
			}
		)
		timesheet.insert()
		timesheet.submit()
		self.assertEqual(timesheet.docstatus, 1)

		frappe.set_user("Administrator")
		row = frappe.get_all(
			"Timesheet Detail", filters={"parent": timesheet.name}, fields=["costing_rate", "costing_amount"]
		)[0]
		self.assertEqual(flt(row.costing_amount), 100)
		self.assertEqual(flt(frappe.db.get_value("Timesheet", timesheet.name, "total_costing_amount")), 100)


def make_projects_user():
	if not frappe.db.exists("User", PROJECTS_USER):
		user = frappe.get_doc(
			{"doctype": "User", "email": PROJECTS_USER, "first_name": "Activity Cost", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
		user.add_roles("Projects User", "Employee")
	return PROJECTS_USER
