# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Project Action Panel on version-15: Stop → Update reports errors (#1636), and Value Add next to
Percent Billable (#1745, parent #1031).

Both dialogs send Value Add; Percent Billable is kept as entered on every project, internal
ones included (revised decision 2 of #1031). develop's file of the same name also tests the one
project list (#1819), which is not on version-15.
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.phamos.doctype.working_mode.test_working_mode import ensure_working_mode
from phamos.phamos.page.project_action_panel import project_action_panel as pap
from phamos.tests.test_personal_checkin import _ensure_employee, _ensure_user

USER = "pap-update@example.com"
RECORD = "phamos.phamos.doctype.timesheet_record.timesheet_record.TimesheetRecord"


class TestProjectActionPanelUpdate(FrappeTestCase):
	def setUp(self):
		# create_timesheet builds the ERPNext Timesheet; not needed to check the record.
		for target in ("frappe.db.commit", f"{RECORD}.create_timesheet"):
			patcher = patch(target)
			patcher.start()
			self.addCleanup(patcher.stop)
		frappe.set_user("Administrator")
		_ensure_user(USER)
		self.employee = _ensure_employee(USER)
		self.activity_type = "PAP Development"
		if not frappe.db.exists("Activity Type", self.activity_type):
			frappe.get_doc({"doctype": "Activity Type", "activity_type": self.activity_type}).insert(ignore_permissions=True)
		self.project = (
			frappe.get_doc(
				{
					"doctype": "Project",
					"project_name": f"PAP Update {frappe.generate_hash(length=5)}",
					"status": "Open",
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_update_and_submit_raises_errors_instead_of_reporting_success(self):
		# #1636: the panel showed "Updated Successfully" for any reply, also for an error text.
		record = frappe.get_doc(
			{
				"doctype": "Timesheet Record",
				"project": self.project,
				"employee": self.employee,
				"goal": "Fix the report",
				"expected_time": 3600,
				"from_time": "2026-05-10 09:00:00",
				"activity_type": self.activity_type,
			}
		)
		record.append("item", {"from_time": "2026-05-10 09:00:00"})
		record.insert(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			pap.update_and_submit_timesheet_record(
				record.name, "2026-05-10 08:00:00", "50", self.activity_type, "Report fixed"
			)
		self.assertEqual(
			tuple(frappe.db.get_value("Timesheet Record", record.name, ["docstatus", "result"])), (0, None)
		)


class TestProjectActionPanelValueAdd(FrappeTestCase):
	USER = "pap-value-add@example.com"

	def setUp(self):
		# create_timesheet builds the ERPNext Timesheet; not needed to check the record's ratings.
		for target in ("frappe.db.commit", f"{RECORD}.create_timesheet"):
			patcher = patch(target)
			patcher.start()
			self.addCleanup(patcher.stop)
		frappe.set_user("Administrator")
		_ensure_user(self.USER)
		self.employee = _ensure_employee(self.USER)
		self.activity_type = "PAP Development"
		if not frappe.db.exists("Activity Type", self.activity_type):
			frappe.get_doc({"doctype": "Activity Type", "activity_type": self.activity_type}).insert(ignore_permissions=True)
		self.internal = (
			frappe.get_doc(
				{
					"doctype": "Project",
					"project_name": f"PAP Internal {frappe.generate_hash(length=5)}",
					"status": "Open",
					"custom_is_internal_project": 1,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _values(self, name):
		return tuple(frappe.db.get_value("Timesheet Record", name, ["percent_billable", "value_add"]))

	def test_create_and_submit_stores_value_add_and_keeps_billable_on_an_internal_project(self):
		frappe.set_user(self.USER)
		created = pap.create_and_submit_timesheet(
			project_name=self.internal,
			goal="Write the docs",
			from_time="2026-05-10 09:00:00",
			to_time="2026-05-10 10:00:00",
			expected_time=3600,
			percent_billable="100",
			activity_type=self.activity_type,
			result="Docs written",
			value_add="25",
			working_mode=ensure_working_mode(),
		)
		self.assertEqual(created["status"], "success", created)
		self.assertEqual(self._values(created["name"]), (100, 25))
		self.assertEqual(frappe.db.get_value("Timesheet Record", created["name"], "working_mode"), "Working Alone")

	def test_update_and_submit_stores_value_add(self):
		record = frappe.get_doc(
			{
				"doctype": "Timesheet Record",
				"project": self.internal,
				"employee": self.employee,
				"goal": "Fix the report",
				"expected_time": 3600,
				"from_time": "2026-05-10 09:00:00",
				"activity_type": self.activity_type,
			}
		)
		record.append("item", {"from_time": "2026-05-10 09:00:00"})
		record.insert(ignore_permissions=True)
		with patch.object(pap, "compute_time_limit_status", return_value={}):
			outcome = pap.update_and_submit_timesheet_record(
				record.name,
				"2026-05-10 10:00:00",
				"50",
				self.activity_type,
				"Report fixed",
				value_add="75",
				working_mode=ensure_working_mode(),
			)
		self.assertEqual(outcome, {"timesheet_name": record.name})
		self.assertEqual(self._values(record.name), (50, 75))
		self.assertEqual(frappe.db.get_value("Timesheet Record", record.name, "working_mode"), "Working Alone")

	def test_create_and_submit_without_working_mode_writes_nothing(self):
		frappe.set_user(self.USER)
		before = frappe.db.count("Timesheet Record", {"employee": self.employee})
		created = pap.create_and_submit_timesheet(
			project_name=self.internal,
			goal="Write the docs",
			from_time="2026-05-10 09:00:00",
			to_time="2026-05-10 10:00:00",
			expected_time=3600,
			percent_billable="0",
			activity_type=self.activity_type,
			result="Docs written",
		)
		self.assertEqual(created["status"], "error")
		self.assertIn("Working Mode", created["message"])
		self.assertEqual(frappe.db.count("Timesheet Record", {"employee": self.employee}), before)

	def test_update_and_submit_keeps_a_working_mode_already_on_the_record(self):
		# The Mark Complete prompt sets the mode on the record; a later call without one must not clear it (#2408).
		record = frappe.get_doc(
			{
				"doctype": "Timesheet Record",
				"project": self.internal,
				"employee": self.employee,
				"goal": "Fix the report",
				"expected_time": 3600,
				"from_time": "2026-05-10 09:00:00",
				"activity_type": self.activity_type,
				"working_mode": ensure_working_mode(),
			}
		)
		record.append("item", {"from_time": "2026-05-10 09:00:00"})
		record.insert(ignore_permissions=True)
		with patch.object(pap, "compute_time_limit_status", return_value={}):
			pap.update_and_submit_timesheet_record(
				record.name, "2026-05-10 10:00:00", "50", self.activity_type, "Report fixed"
			)
		self.assertEqual(
			tuple(frappe.db.get_value("Timesheet Record", record.name, ["docstatus", "working_mode"])),
			(1, "Working Alone"),
		)
