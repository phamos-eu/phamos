# Copyright (c) 2026, Phamos and Contributors
# See license.txt

import frappe
from erpnext.setup.doctype.employee.test_employee import make_employee
from frappe.permissions import add_permission, update_permission_property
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

	# Card buttons follow the user's rights on OKR (#2392): create for Create Child OKR,
	# write on that OKR for Status Update.

	def _buttons(self, okr_name):
		data = get_review_data()
		okr = next(okr for okr in data["okrs"] if okr["name"] == okr_name)
		return data["can_create"], okr["can_write"]

	def test_a_user_whose_role_has_create_and_write_gets_both_buttons(self):
		# As OKR Manager on production: the rights come from a Custom DocPerm, not from the code
		role = "_Test OKR Review Editor"
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role}).insert(ignore_permissions=True)
		add_permission("OKR", role)
		for right in ("write", "create"):
			update_permission_property("OKR", role, 0, right, 1)
		user = self._user("okr-review-editor@example.com", [role])
		okr = self._okr("Editable", "Company")

		frappe.set_user(user)
		self.assertEqual(self._buttons(okr.name), (True, True))

	def test_a_system_manager_gets_both_buttons(self):
		user = self._user("okr-review-admin@example.com", ["System Manager"])
		okr = self._okr("Editable", "Company")

		frappe.set_user(user)
		self.assertEqual(self._buttons(okr.name), (True, True))

	def test_an_employee_gets_no_buttons_even_as_the_responsible_person(self):
		employee = "okr-review-owner@example.com"
		make_employee(employee)
		self._user(employee, ["Employee"])
		okr = self._okr("Mine", "Company", responsible_person=employee)

		frappe.set_user(employee)
		self.assertEqual(self._buttons(okr.name), (False, False))

	def test_current_is_empty_on_a_calculated_key_result_and_shown_on_an_overridden_one(self):
		rows = [
			{"kr_title": "Calculated", "baseline_value": 0, "committed_target": 10, "current_value": 9},
			{"kr_title": "Overridden", "baseline_value": 0, "committed_target": 10, "current_value": 7},
		]
		parent = self._okr("Parent", "Company", measurables=rows)
		for parent_kra in ("Company KR||0", "Company KR||1"):
			self._okr("Child", "Company", parent_okr=parent.name, parent_kra=parent_kra)
		parent.reload()
		parent.measurables[1].override_child_progress = 1
		parent.save()

		_, data = self._data({parent.name})
		current = {kr["title"]: kr["current"] for kr in data["krs"] if kr["okr"] == parent.name}

		self.assertEqual(current, {"Calculated": None, "Overridden": 7})

	# Review tab (#2363): who still owes an update, and the fields of the Status Update pop-up.

	def _check_in(self, okr, days_ago_per_row):
		"""Set each key result row's Last Check-in to that many days ago; None leaves it empty."""
		for row, days_ago in zip(okr.measurables, days_ago_per_row, strict=True):
			value = None if days_ago is None else add_days(nowdate(), -days_ago)
			frappe.db.set_value("Measurable", row.name, "last_check_in", value)

	def _krs(self, data, okr):
		return {kr["title"]: kr for kr in data["krs"] if kr["okr"] == okr.name}

	def test_a_key_result_is_due_after_the_check_in_frequency_of_its_okr(self):
		row = {"baseline_value": 0, "committed_target": 10}
		weekly = self._okr(
			"Weekly",
			"Company",
			check_in_frequency="Weekly",
			measurables=[{**row, "kr_title": t} for t in ("6 days", "7 days", "Never")],
		)
		monthly = self._okr(
			"Monthly", "Company", check_in_frequency="Monthly", measurables=[{**row, "kr_title": "20 days"}]
		)
		none = self._okr(
			"None", "Company", measurables=[{**row, "kr_title": t} for t in ("6 days", "7 days")]
		)
		none.db_set("check_in_frequency", "")
		self._check_in(weekly, [6, 7, None])
		self._check_in(monthly, [20])
		self._check_in(none, [6, 7])

		_, data = self._data({weekly.name, monthly.name, none.name})

		due = lambda okr: {title: kr["due"] for title, kr in self._krs(data, okr).items()}  # noqa: E731
		self.assertEqual(due(weekly), {"6 days": False, "7 days": True, "Never": True})
		self.assertEqual(due(monthly), {"20 days": False})
		self.assertEqual(due(none), {"6 days": False, "7 days": True})

	def test_a_calculated_or_done_key_result_is_never_due(self):
		rows = [
			{"kr_title": "Calculated", "baseline_value": 0, "committed_target": 10},
			{"kr_title": "Done", "baseline_value": 0, "committed_target": 10, "current_value": 10},
		]
		parent = self._okr("Parent", "Company", measurables=rows)
		self._okr("Child", "Company", parent_okr=parent.name, parent_kra="Company KR||0")

		_, data = self._data({parent.name})

		krs = self._krs(data, parent)
		self.assertEqual(
			{title: kr["due"] for title, kr in krs.items()}, {"Calculated": False, "Done": False}
		)
		self.assertTrue(krs["Calculated"]["calculated"])

	def test_a_key_result_has_the_fields_of_the_status_update_popup(self):
		okr = self._okr(
			"Fields",
			"Company",
			measurables=[
				{
					"kr_title": "Revenue",
					"baseline_value": 2,
					"committed_target": 10,
					"current_value": 6,
					"confidence": 80,
					"ref_link": "https://example.com/report",
					"notes": "Two deals signed",
				}
			],
		)
		self._check_in(okr, [3])

		okrs, data = self._data({okr.name})
		kr = self._krs(data, okr)["Revenue"]

		self.assertEqual(kr["row"], okr.measurables[0].name)
		self.assertEqual(
			{key: kr[key] for key in ("baseline", "current", "target", "confidence", "ref_link", "notes")},
			{
				"baseline": 2,
				"current": 6,
				"target": 10,
				"confidence": 80,
				"ref_link": "https://example.com/report",
				"notes": "Two deals signed",
			},
		)
		self.assertEqual(getdate(kr["last_check_in"]), getdate(add_days(nowdate(), -3)))
		self.assertEqual(okrs[okr.name]["confidence"], 80)
		self.assertEqual(okrs[okr.name]["check_in_frequency"], "Weekly")

	def test_the_responsible_employee_may_check_in_and_another_employee_may_not(self):
		owner, other = "okr-review-owner@example.com", "okr-review-other@example.com"
		for email in (owner, other):
			make_employee(email)
			self._user(email, ["Employee"])
		okr = self._okr("Mine", "Company", responsible_person=owner)

		for user, allowed in ((owner, True), (other, False), ("Administrator", True)):
			frappe.set_user(user)
			okr_row = next(row for row in get_review_data()["okrs"] if row["name"] == okr.name)
			self.assertEqual(okr_row["can_check_in"], allowed, user)

	def test_the_overview_counts_key_results_and_due_people_per_department(self):
		lead = "okr-review-lead@example.com"
		self._user(lead, [])
		row = {"baseline_value": 0, "committed_target": 10}
		department = self._okr(
			"Department",
			"Department",
			responsible_person=lead,
			measurables=[
				{**row, "kr_title": "Done", "current_value": 10},
				{**row, "kr_title": "Late"},
				# 90 % with two thirds of the quarter gone: on track
				{**row, "kr_title": "Fresh", "current_value": 9, "confidence": 60},
			],
		)
		# A new row can't have a past date (#2372): set it as an old OKR would have it
		frappe.db.set_value(
			"Measurable", department.measurables[1].name, "time_bound", add_days(nowdate(), -1)
		)
		self._check_in(department, [None, None, 1])

		review = self._review()
		names = {department.name}
		overview = review.overview(
			[okr for okr in review.data()["okrs"] if okr["name"] in names],
			[kr for kr in review.data()["krs"] if kr["okr"] in names],
		)

		self.assertEqual(len(overview), 1)
		line = overview[0]
		self.assertEqual(line["department"], self.department)
		self.assertEqual(
			{key: line[key] for key in ("overdue", "behind", "on track", "done")},
			{"overdue": 1, "behind": 0, "on track": 1, "done": 1},
		)
		# "Late" was never checked in; "Done" is done; "Fresh" was checked in yesterday
		self.assertEqual(line["due"], [{"user": lead, "name": frappe.utils.get_fullname(lead), "count": 1}])

	def test_the_overview_leaves_out_done_okrs(self):
		row = {"baseline_value": 0, "committed_target": 10, "current_value": 10}
		done = self._okr("Done", "Department", measurables=[{**row, "kr_title": "Finished"}])

		review = self._review()
		data = review.data()
		overview = review.overview(
			[okr for okr in data["okrs"] if okr["name"] == done.name],
			[kr for kr in data["krs"] if kr["okr"] == done.name],
		)

		self.assertEqual(overview, [])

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
