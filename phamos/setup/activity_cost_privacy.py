# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Who may see costing rates (phamos/phamos#2411). Called from after_migrate; idempotent.

The costing rate in Activity Cost is derived from an employee's salary (phamos.phamos.activity_cost),
and ERPNext copies it onto every Timesheet row. So:
- every costing field of Timesheet and Timesheet Detail goes on permlevel 1, which only the roles
  with permlevel-1 rights on Timesheet read (on phamos: Accounts User). Projects Users and Employees
  keep creating and submitting Timesheets; Frappe resets fields they may not write to their
  default before validate, and ERPNext's Timesheet.validate computes the costs on the server.
- Activity Cost itself is readable only by HR Manager, Accounts Manager and System Manager. ERPNext
  gives Projects User full access by default; Custom DocPerm rows replace the standard ones, and
  rows for any other role are removed, so the rule holds even if someone added one by hand.
"""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.permissions import setup_custom_perms

COSTING_FIELDS = {
	"Timesheet Detail": ("costing_rate", "costing_amount", "base_costing_rate", "base_costing_amount"),
	"Timesheet": ("total_costing_amount", "base_total_costing_amount"),
}
COSTING_PERMLEVEL = 1

ACTIVITY_COST = "Activity Cost"
ACTIVITY_COST_ROLES = ("HR Manager", "Accounts Manager", "System Manager")
FULL_RIGHTS = ("read", "write", "create", "delete", "report", "export", "print", "email", "share")


def set_costing_permlevel():
	for doctype, fieldnames in COSTING_FIELDS.items():
		for fieldname in fieldnames:
			make_property_setter(
				doctype,
				fieldname,
				"permlevel",
				COSTING_PERMLEVEL,
				"Int",
				validate_fields_for_doctype=False,
				# System-generated, so Customize Form → Reset to Defaults doesn't drop them.
				is_system_generated=True,
			)
		frappe.clear_cache(doctype=doctype)


def restrict_activity_cost():
	# Copies ERPNext's standard rows once, so the doctype is on Custom DocPerm from here on.
	setup_custom_perms(ACTIVITY_COST)
	rows = frappe.get_all("Custom DocPerm", filters={"parent": ACTIVITY_COST}, fields=["name", "role", "permlevel"])
	for row in rows:
		if row.role not in ACTIVITY_COST_ROLES:
			frappe.delete_doc("Custom DocPerm", row.name, ignore_permissions=True, force=True)
	have = {row.role for row in rows if row.role in ACTIVITY_COST_ROLES and not row.permlevel}
	for role in ACTIVITY_COST_ROLES:
		if role in have:
			continue
		perm = frappe.get_doc(
			{"doctype": "Custom DocPerm", "parent": ACTIVITY_COST, "parenttype": "DocType", "parentfield": "permissions", "role": role, "permlevel": 0}
		)
		for right in FULL_RIGHTS:
			perm.set(right, 1)
		perm.insert(ignore_permissions=True)
	frappe.clear_cache(doctype=ACTIVITY_COST)


def after_migrate():
	set_costing_permlevel()
	restrict_activity_cost()
