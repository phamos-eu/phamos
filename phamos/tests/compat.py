# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The base class of our tests, on Frappe 15 and 16.

Frappe 16 runs the app's `before_tests` hook only for its new IntegrationTestCase. With the old
FrappeTestCase a test starts without the test company and the other master data. Frappe 15 has only
the old class. When version 15 is no longer used, this file can go.
"""

import frappe

try:
	from frappe.tests import IntegrationTestCase, UnitTestCase
except ImportError:
	from frappe.tests.utils import FrappeTestCase
else:

	class FrappeTestCase(IntegrationTestCase):
		@classmethod
		def setUpClass(cls):
			# For a test in a DocType's folder, Frappe 16 makes records of every linked DocType first,
			# also of apps that are not installed (Payment Gateway). Our tests make their own records.
			UnitTestCase.setUpClass.__func__(cls)
			if cls.doctype:
				frappe.local.test_objects.setdefault(cls.doctype, [])
			super().setUpClass()


__all__ = ["FrappeTestCase", "assign_holiday_list", "rate_limit_key"]


def assign_holiday_list(doctype, name, holiday_list):
	"""Give an Employee or Company its Holiday List: the field, and on HRMS 16 the assignment it reads."""
	frappe.db.set_value(doctype, name, {"Employee": "holiday_list", "Company": "default_holiday_list"}[doctype], holiday_list)
	if not frappe.db.exists("DocType", "Holiday List Assignment"):
		return
	frappe.db.delete("Holiday List Assignment", {"assigned_to": name})
	if holiday_list:
		frappe.get_doc(
			{
				"doctype": "Holiday List Assignment",
				"applicable_for": doctype,
				"assigned_to": name,
				"holiday_list": holiday_list,
				"from_date": frappe.db.get_value("Holiday List", holiday_list, "from_date"),
			}
		).insert(ignore_permissions=True).submit()


def rate_limit_key(method, ip, seconds):
	"""Redis key in which Frappe counts the calls of a rate-limited method from one address."""
	key = f"rl:{method}:{ip}"
	return frappe.cache.make_key(key if frappe.__version__.startswith("15.") else f"{key}:{seconds}")
