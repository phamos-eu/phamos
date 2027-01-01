# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Which Holiday List applies (phamos/phamos#2595): a field up to version 15, assignments by date since."""

import unittest

import frappe
from frappe.utils import getdate

from phamos.phamos.hr.holiday_lists import assigned_lists, employee_lists
from phamos.tests.compat import FrappeTestCase, assign_holiday_list
from phamos.tests.test_personal_checkin import _ensure_employee, _ensure_user

USER = "holiday-lists@example.com"
BY_DATE = frappe.db.exists("DocType", "Holiday List Assignment")


def _list(year):
	name = f"HL Test {year}"
	if not frappe.db.exists("Holiday List", name):
		frappe.get_doc(
			{"doctype": "Holiday List", "holiday_list_name": name, "from_date": f"{year}-01-01", "to_date": f"{year}-12-31"}
		).insert(ignore_permissions=True)
	return name


class TestHolidayLists(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.db.rollback)
		_ensure_user(USER)
		self.employee = _ensure_employee(USER)
		self.company = frappe.db.get_value("Employee", self.employee, "company")
		assign_holiday_list("Employee", self.employee, None)
		assign_holiday_list("Company", self.company, None)

	def test_the_own_list_wins_over_the_companys(self):
		self.assertEqual(employee_lists(self.employee, "2031-05-01", "2031-05-31"), [])
		assign_holiday_list("Company", self.company, _list(2031))
		self.assertEqual(employee_lists(self.employee, "2031-05-01", "2031-05-31"), [_list(2031)])
		assign_holiday_list("Employee", self.employee, _list(2032))
		self.assertEqual(employee_lists(self.employee, "2032-05-01", "2032-05-31"), [_list(2032)])

	@unittest.skipUnless(BY_DATE, "one list per employee up to HRMS 15")
	def test_a_range_over_new_year_has_both_lists(self):
		for year in (2031, 2032):
			frappe.get_doc(
				{
					"doctype": "Holiday List Assignment",
					"applicable_for": "Employee",
					"assigned_to": self.employee,
					"holiday_list": _list(year),
					"from_date": f"{year}-01-01",
				}
			).insert(ignore_permissions=True).submit()

		def between(start, end):
			return assigned_lists("Employee", [self.employee], getdate(start), getdate(end)).get(self.employee)

		self.assertEqual(between("2031-12-20", "2032-01-10"), [_list(2031), _list(2032)])
		self.assertEqual(between("2031-12-20", "2031-12-31"), [_list(2031)])
		self.assertEqual(between("2032-01-01", "2032-01-10"), [_list(2032)])
		self.assertEqual(between("2030-06-01", "2030-06-02"), [_list(2031)])  # before the first one starts
