# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Timesheet filters on the Implementation Dashboard (phamos/phamos#2291).

bench --site <site> run-tests --module phamos.tests.test_implementation_dashboard_filters
"""

import json

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.phamos.page.implementation_dashb.implementation_dashb import get_chart_data


READER = "impl-dashboard-reader@example.com"
PORTAL = "impl-dashboard-portal@example.com"
ADMIN = "impl-dashboard-admin@example.com"
IMPL_A, IMPL_B, IMPL_INTERNAL_ONLY = "TST Dash Impl A", "TST Dash Impl B", "TST Dash Impl Internal"
PROJECT_A, PROJECT_B, PROJECT_INTERNAL = "TST-DASH-A", "TST-DASH-B", "TST-DASH-INTERNAL"
ANNA, BEN = "TST-DASH-ANNA", "TST-DASH-BEN"
# far in the future, so no other record of the site falls into these months
FROM, TO = "2091-01-01", "2091-03-31"


def _user(email, user_type, roles=()):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"send_welcome_email": 0,
				"user_type": user_type,
				"roles": [{"role": role} for role in roles],
			}
		).insert(ignore_permissions=True)


def _insert(doctype, name, **values):
	"""A bare row: the tests are about reading, so the validations of these DocTypes don't matter."""
	doc = frappe.get_doc({"doctype": doctype, "name": name, **values})
	doc.name = name
	doc.db_insert()


def _timesheet(name, project, employee, day, hours, billing_hours, **values):
	_insert(
		"Timesheet", name, employee=employee, parent_project=project, start_date=day, end_date=day, **values
	)
	_insert(
		"Timesheet Detail",
		f"{name}-1",
		parent=name,
		parenttype="Timesheet",
		parentfield="time_logs",
		idx=1,
		project=project,
		from_time=f"{day} 09:00:00",
		hours=hours,
		is_billable=1 if billing_hours else 0,
		billing_hours=billing_hours,
	)


class TestImplementationDashboardFilters(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		# FrappeTestCase rolls back once per class, these fixtures are made for each test
		frappe.db.savepoint("implementation_dashboard_test")
		self.addCleanup(frappe.db.rollback, save_point="implementation_dashboard_test")
		self.addCleanup(frappe.set_user, "Administrator")
		_user(READER, "System User", ["Projects User"])
		_user(PORTAL, "Website User")
		_user(ADMIN, "System User", ["System Manager"])

		for name in (IMPL_A, IMPL_B, IMPL_INTERNAL_ONLY):
			_insert("Implementation", name, status="Open")
			frappe.clear_document_cache("Implementation", name)
		_insert("Project", PROJECT_A, project_name=PROJECT_A, custom_implementation=IMPL_A)
		_insert("Project", PROJECT_B, project_name=PROJECT_B, custom_implementation=IMPL_B)
		_insert(
			"Project",
			PROJECT_INTERNAL,
			project_name=PROJECT_INTERNAL,
			custom_implementation=IMPL_INTERNAL_ONLY,
			custom_is_internal_project=1,
		)
		for name in (ANNA, BEN):
			_insert("Employee", name, employee_name=name, first_name=name, status="Active")

		_timesheet("TST-DASH-1", PROJECT_A, ANNA, "2091-01-10", 8, 6, note="alpha")
		_timesheet("TST-DASH-2", PROJECT_A, BEN, "2091-01-20", 4, 4, note="beta")
		_timesheet("TST-DASH-3", PROJECT_A, ANNA, "2091-02-10", 3, 0, note="alpha")
		_timesheet("TST-DASH-4", PROJECT_B, BEN, "2091-02-11", 5, 5, note="beta", customer="TST Dash Customer")
		_timesheet("TST-DASH-5", PROJECT_A, ANNA, "2091-01-11", 9, 9, note="alpha", docstatus=2, status="Cancelled")
		_timesheet("TST-DASH-6", PROJECT_INTERNAL, ANNA, "2091-01-12", 2, 0, note="alpha")
		_timesheet("TST-DASH-7", PROJECT_A, ANNA, "2091-04-01", 7, 7, note="alpha")

		# Stored on the Implementation, on purpose different from the Timesheets above: without a filter
		# the dashboard shows these.
		self._child_row(IMPL_A, "resource_planning", "Resource planning", billable_time_spent=20, non_billable_time_spent=5)
		self._child_row(IMPL_A, "resource_planning_prediction", "Prediction", prediction=30)

	def _child_row(self, implementation, parentfield, doctype, **values):
		_insert(
			doctype,
			f"{implementation}-{parentfield}",
			parent=implementation,
			parenttype="Implementation",
			parentfield=parentfield,
			idx=1,
			month_and_year="2091-01",
			**values,
		)

	def _chart(self, *rows, user="Administrator", **kwargs):
		frappe.set_user(user)
		kwargs.setdefault("from_date", FROM)
		return get_chart_data(to_date=TO, timesheet_filters=json.dumps(rows), **kwargs)

	def _hours(self, *rows, **kwargs):
		"""{(implementation, month): (billable, non-billable)} for a filter."""
		return {
			(row.implementation_name, row.month_and_year): (row.billable_time_spent, row.non_billable_time_spent)
			for row in self._chart(*rows, **kwargs)["planning"]
		}

	def _assert_stored_numbers(self, data):
		planning = [
			(row["implementation_name"], row["month_and_year"], row["billable_time_spent"], row["non_billable_time_spent"])
			for row in data["planning"]
		]
		self.assertEqual(planning, [(IMPL_A, "2091-01", 20, 5)])
		self.assertEqual([(row["month_and_year"], row["prediction"]) for row in data["prediction"]], [("2091-01", 30)])
		self.assertEqual([row["month_and_year"] for row in data["team_capacity_avg"]], ["2091-01", "2091-02", "2091-03"])
		self.assertEqual([row["non_billable_time_spent"] for row in data["internal_projects"]], [2])

	def test_without_a_filter_the_chart_shows_the_same_numbers_as_before(self):
		# passes on the code before #2291 too
		self._assert_stored_numbers(get_chart_data(from_date=FROM, to_date=TO))

	def test_an_empty_filter_is_no_filter(self):
		data = self._chart()
		self._assert_stored_numbers(data)
		self.assertFalse(data["filtered_by_timesheets"])

	def test_a_filter_counts_only_matching_timesheets(self):
		self.assertEqual(
			self._hours(["Timesheet", "employee", "=", ANNA]),
			{(IMPL_A, "2091-01"): (6, 2), (IMPL_A, "2091-02"): (0, 3)},
		)
		self.assertEqual(self._hours(["Timesheet", "customer", "is", "set"]), {(IMPL_B, "2091-02"): (5, 0)})

	def test_several_filters_and_the_pages_own_filters_combine(self):
		anna = ["Timesheet", "employee", "=", ANNA]
		self.assertEqual(self._hours(anna, ["Timesheet", "start_date", ">=", "2091-02-01"]), {(IMPL_A, "2091-02"): (0, 3)})
		self.assertEqual(self._hours(anna, implementation=IMPL_B), {})

	def test_a_filter_on_a_time_log_counts_each_timesheet_once(self):
		_insert(
			"Timesheet Detail", "TST-DASH-1-2", parent="TST-DASH-1", parenttype="Timesheet", parentfield="time_logs",
			idx=2, project=PROJECT_A, from_time="2091-01-10 18:00:00", hours=1, is_billable=0,
		)
		self.assertEqual(
			self._hours(["Timesheet Detail", "project", "=", PROJECT_A], from_date="2091-01-01")[(IMPL_A, "2091-01")],
			(10, 3),
		)

	def test_prediction_and_capacity_are_left_out_with_a_filter(self):
		data = self._chart(["Timesheet", "employee", "=", ANNA])
		self.assertTrue(data["filtered_by_timesheets"])
		self.assertEqual((data["prediction"], data["team_capacity_avg"]), ([], []))

	def test_the_internal_projects_follow_the_filter(self):
		self.assertEqual(len(self._chart(["Timesheet", "employee", "=", ANNA])["internal_projects"]), 1)
		self.assertEqual(self._chart(["Timesheet", "employee", "=", BEN])["internal_projects"], [])
		self.assertEqual(self._chart(["Timesheet", "note", "=", "no such note"])["internal_projects"], [])

	def test_only_timesheets_the_user_may_read_count(self):
		rows = [["Timesheet", "note", "in", "alpha,beta"]]
		self.assertEqual(self._hours(*rows, user=READER)[(IMPL_A, "2091-01")], (10, 2))
		frappe.set_user("Administrator")
		frappe.get_doc(
			{"doctype": "User Permission", "user": READER, "allow": "Employee", "for_value": ANNA, "apply_to_all_doctypes": 1}
		).insert(ignore_permissions=True)
		frappe.clear_cache(user=READER)
		self.addCleanup(frappe.clear_cache, user=READER)
		self.assertEqual(
			self._hours(*rows, user=READER), {(IMPL_A, "2091-01"): (6, 2), (IMPL_A, "2091-02"): (0, 3)}
		)

	def test_a_user_without_timesheet_rights_gets_nothing(self):
		frappe.set_user(PORTAL)
		self.assertRaises(frappe.PermissionError, get_chart_data, from_date=FROM, to_date=TO)

	def test_who_may_read_implementations_only_sees_the_chart_but_cannot_filter(self):
		frappe.set_user(ADMIN)
		self.assertFalse(frappe.has_permission("Timesheet", "read"))
		self._assert_stored_numbers(get_chart_data(from_date=FROM, to_date=TO))
		self.assertRaises(frappe.PermissionError, self._chart, ["Timesheet", "note", "=", "alpha"], user=ADMIN)

	def test_fields_the_user_may_not_read_are_refused(self):
		# costing comes from salary and sits on permlevel 1 (#2411)
		for row in (["Timesheet", "total_costing_amount", ">", 1], ["Timesheet Detail", "costing_rate", ">", 1]):
			self.assertRaises(frappe.PermissionError, self._chart, row, user=READER)

	def test_other_doctypes_and_malformed_filters_are_refused(self):
		self.assertRaises(frappe.PermissionError, self._chart, ["Employee", "ctc", ">", 1])
		self.assertRaises(frappe.ValidationError, self._chart, "employee")
