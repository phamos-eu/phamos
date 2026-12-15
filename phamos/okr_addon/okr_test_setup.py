# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt
"""Test set-up shared by the OKR tests, so they don't depend on the app's before_tests hook.

develop's `phamos.install.before_tests` makes OKR Type and Specific OKR Type optional and loads a
Company and Departments; version-15 has no such hook, and its CI site is bare. ensure_company runs
once per test class; the other helpers work inside the test's transaction, so its rollback undoes them.
"""

import frappe


OKR_TYPE_FIELDS = ("okr_type", "specific_okr_type")


def ensure_company():
	"""A Company with its Departments, also on a bare CI site (the shared fixture of the Marketing tests)."""
	from phamos.tests.marketing_fixtures import ensure_company as ensure

	return ensure()


def make_okr_type_fields_optional():
	"""Let the tests insert OKRs without OKR Type and Specific OKR Type. Call clear_okr_meta after the rollback."""
	frappe.db.sql(
		"""update `tabDocField` set reqd = 0
		where parent = 'OKR' and fieldname in %(fields)s""",
		{"fields": OKR_TYPE_FIELDS},
	)
	clear_okr_meta()


def clear_okr_meta():
	"""Drop the cached OKR meta, so the next test reads the fields as the database has them."""
	frappe.clear_cache(doctype="OKR")


def any_department():
	"""A Department to test with; a bare site gets one."""
	existing = frappe.get_all("Department", pluck="name", limit=1)
	if existing:
		return existing[0]
	department = frappe.get_doc({"doctype": "Department", "department_name": "_Test OKR Department"})
	return department.insert(ignore_permissions=True, ignore_mandatory=True).name
