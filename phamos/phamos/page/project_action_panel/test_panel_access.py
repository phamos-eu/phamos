# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Website accounts get no absences, projects or timesheets from the action panels (#2522)."""

import frappe
from frappe.tests.utils import FrappeTestCase

PAP = "phamos.phamos.page.project_action_panel.project_action_panel"
DAP = "phamos.phamos.page.dev_action_panel.dev_action_panel"
CALLS = {
	f"{PAP}.get_employee_leaves": {},
	f"{PAP}.get_team_holidays": {},
	f"{PAP}.fetch_all_projects": {},
	f"{PAP}.get_employee_and_project": {"project_name": "does-not-exist"},
	f"{PAP}.is_task_running": {"name": "does-not-exist"},
	f"{DAP}.get_team_calendar_events": {},
	f"{DAP}.get_dev_all_projects": {},
	f"{DAP}.get_my_issues": {},
	f"{DAP}.get_issue_timesheets": {"gitlab_issue_name": "does-not-exist"},
}


def _user(email, roles):
	return frappe.get_doc({"doctype": "User", "email": email, "first_name": "Panel", "send_welcome_email": 0,
		"roles": [{"role": role} for role in roles]}).insert(ignore_permissions=True)


class TestPanelAccess(FrappeTestCase):
	def setUp(self):
		self.addCleanup(frappe.set_user, "Administrator")

	def test_website_account_is_refused(self):
		user = _user("panel-website@example.com", [])
		self.assertEqual(user.user_type, "Website User")
		frappe.set_user(user.name)
		for method, kwargs in CALLS.items():
			with self.subTest(method=method), self.assertRaises(frappe.PermissionError):
				frappe.call(method, **kwargs)

	def test_staff_account_still_gets_an_answer(self):
		user = _user("panel-staff@example.com", ["Projects User"])
		self.assertEqual(user.user_type, "System User")
		frappe.set_user(user.name)
		for method, kwargs in CALLS.items():
			with self.subTest(method=method):
				self.assertIsNotNone(frappe.call(method, **kwargs))

	def test_nothing_is_open_without_a_login(self):
		for method in CALLS:
			with self.subTest(method=method):
				self.assertNotIn(frappe.get_attr(method), frappe.guest_methods)
