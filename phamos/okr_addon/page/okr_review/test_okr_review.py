# Copyright (c) 2026, Phamos and Contributors
# See license.txt

import frappe
from erpnext.setup.doctype.employee.test_employee import make_employee
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, add_months, getdate, nowdate

from phamos.okr_addon.okr_test_setup import (
	any_department,
	clear_okr_meta,
	ensure_company,
	make_okr_type_fields_optional,
)
from phamos.okr_addon.page.okr_review.okr_review import OkrReview, get_review_data, status, time_used


class TestOkrReview(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_company()

	def setUp(self):
		frappe.set_user("Administrator")
		make_okr_type_fields_optional()
		setting = frappe.get_single("OKR Setting")
		setting.okr_types = []
		for okr_type, level in (("Company", 1), ("Department", 2), ("User", 4)):
			setting.append("okr_types", {"okr_type": okr_type, "level": level})
		setting.save()
		self.department = any_department()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		clear_okr_meta()

	def _okr(self, title, okr_type, **extra):
		specific = {
			"Company": frappe.defaults.get_global_default("company")
			or frappe.get_all("Company", pluck="name", limit=1)[0],
			"Department": self.department,
			"User": "Administrator",
		}[okr_type]
		return frappe.get_doc(
			{
				"doctype": "OKR",
				"title": title,
				"okr_type": okr_type,
				"specific_okr_type": specific,
				"target_date": add_days(nowdate(), 30),
				**extra,
			}
		).insert()

	def _review(self):
		return OkrReview(getdate(nowdate()))

	def _data(self, names):
		data = self._review().data()
		return {okr["name"]: okr for okr in data["okrs"] if okr["name"] in names}, data

	def test_department_comes_from_the_okr_or_the_nearest_department_okr_above_it(self):
		company = self._okr("Company", "Company")
		department = self._okr("Department", "Department", parent_okr=company.name)
		user = self._okr("User", "User", parent_okr=department.name)
		lone_user = self._okr("User without department", "User", parent_okr=company.name)

		okrs, _ = self._data({company.name, department.name, user.name, lone_user.name})

		self.assertIsNone(okrs[company.name]["department"])
		self.assertEqual(okrs[department.name]["department"], self.department)
		self.assertEqual(okrs[user.name]["department"], self.department)
		self.assertIsNone(okrs[lone_user.name]["department"])

	def test_okr_level_parent_and_key_result_count(self):
		company = self._okr(
			"Company", "Company", measurables=[{"kr_title": "Revenue", "committed_target": 10}]
		)
		user = self._okr("User", "User", parent_okr=company.name)

		okrs, _ = self._data({company.name, user.name})

		self.assertEqual(okrs[company.name]["level"], 1)
		self.assertEqual(okrs[user.name]["level"], 4)
		self.assertEqual(okrs[user.name]["parent_okr"], company.name)
		self.assertEqual(okrs[company.name]["kr_count"], 1)

	def test_key_result_target_date_falls_back_to_the_okr(self):
		okr = self._okr(
			"With rows",
			"Company",
			measurables=[
				{"kr_title": "Own date", "committed_target": 10, "time_bound": add_days(nowdate(), 5)},
				{"kr_title": "No date", "committed_target": 10},
			],
		)
		frappe.db.set_value("Measurable", okr.measurables[1].name, "time_bound", None)

		_, data = self._data({okr.name})
		krs = {kr["title"]: kr for kr in data["krs"] if kr["okr"] == okr.name}

		self.assertEqual(getdate(krs["Own date"]["target_date"]), getdate(add_days(nowdate(), 5)))
		self.assertEqual(krs["Own date"]["days_left"], 5)
		self.assertEqual(getdate(krs["No date"]["target_date"]), getdate(okr.target_date))

	def test_status(self):
		today = getdate("2027-02-14")
		due = "2027-03-31"  # a quarter from 2026-12-31: about half has passed
		self.assertEqual(status(100, due, 3, today), "done")
		self.assertEqual(status(50, "2027-02-13", 3, today), "overdue")
		self.assertEqual(status(45, due, 3, today), "on track")
		self.assertEqual(status(30, due, 3, today), "behind")
		self.assertEqual(status(30, None, 3, today), "no date")
		self.assertEqual(status(100, None, 3, today), "done")

	def test_time_used_starts_one_cadence_before_the_target_date(self):
		today = getdate(nowdate())
		self.assertEqual(time_used(add_months(today, 3), 3, today), 0)
		self.assertEqual(time_used(today, 3, today), 100)
		self.assertEqual(time_used(add_days(today, -10), 1, today), 100)
		self.assertAlmostEqual(time_used(add_months(today, 6), 12, today), 50, delta=1)
		self.assertIsNone(time_used(None, 3, today))

	def test_an_employee_can_read_the_review(self):
		okr = self._okr("Visible to employees", "Company")
		employee = "okr-review-employee@example.com"
		# ERPNext keeps the Employee role only on a user with an Employee record
		make_employee(employee)
		self._user(employee, ["Employee"])

		frappe.set_user(employee)
		names = {row["name"] for row in get_review_data()["okrs"]}

		self.assertIn(okr.name, names)

	def test_a_user_without_okr_read_gets_a_permission_error(self):
		user = self._user("okr-review-nobody@example.com", [])

		frappe.set_user(user)
		with self.assertRaises(frappe.PermissionError):
			get_review_data()

	def _user(self, email, roles):
		user = (
			frappe.get_doc("User", email)
			if frappe.db.exists("User", email)
			else frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": email.split("@")[0],
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		)
		user.remove_roles(*[row.role for row in user.roles])
		if roles:
			user.add_roles(*roles)
		return email
