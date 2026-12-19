# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Who may see costing rates (phamos/phamos#2411). Called from after_migrate; idempotent.

The costing rate in Activity Cost is derived from an employee's salary (phamos.phamos.activity_cost),
and ERPNext copies it onto every Timesheet row. So:
- every costing field of Timesheet and Timesheet Detail goes on permlevel 1, which only the roles
  with permlevel-1 rights on Timesheet read (on phamos: Accounts User). Projects Users and Employees
  keep creating and submitting Timesheets; Frappe resets fields they may not write to their
  default before validate, and ERPNext's Timesheet.validate computes the costs on the server.
- ERPNext sums those costs into Task and Project. On a task or project only one person worked on,
  the sum divided by the hours is that person's rate, so these totals are hidden too: Task on
  permlevel 1, Project on permlevel 2 (its permlevel 1 is readable by every Desk User). Only
  COST_READERS get read rights on those levels. ERPNext writes the totals with db updates, so they
  stay correct whoever saves.
- Activity Cost itself is readable only by HR Manager, Accounts Manager and System Manager. ERPNext
  gives Projects User full access by default; Custom DocPerm rows replace the standard ones, and
  rows for any other role are removed, so the rule holds even if someone added one by hand.

Trade-off, accepted: Frappe needs Custom DocPerm rows to add rights on a higher permlevel, and once a
doctype has any, its standard DocPerm rows are no longer read. On phamos, Task and Project already run
on Custom DocPerm, so nothing changes there; on a site that doesn't, setup_custom_perms copies the
standard rows first, and later ERPNext changes to their standard rights no longer reach that site.
The same holds for Activity Cost, which is the point there.
"""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.permissions import setup_custom_perms

# doctype: (permlevel, fields). Timesheet keeps the permlevel-1 readers it has (Accounts User).
COSTING_FIELDS = {
	"Timesheet Detail": (1, ("costing_rate", "costing_amount", "base_costing_rate", "base_costing_amount")),
	"Timesheet": (1, ("total_costing_amount", "base_total_costing_amount")),
	"Task": (1, ("total_costing_amount",)),
	"Project": (2, ("total_costing_amount", "gross_margin", "per_gross_margin")),
}
# Who reads the Task and Project totals: the roles that already see costs elsewhere.
COST_READERS = ("Accounts User", "Accounts Manager", "HR Manager", "System Manager")
COST_READER_DOCTYPES = ("Task", "Project")

ACTIVITY_COST = "Activity Cost"
ACTIVITY_COST_ROLES = ("HR Manager", "Accounts Manager", "System Manager")
FULL_RIGHTS = ("read", "write", "create", "delete", "report", "export", "print", "email", "share")


def set_costing_permlevel():
	for doctype, (permlevel, fieldnames) in COSTING_FIELDS.items():
		for fieldname in fieldnames:
			make_property_setter(
				doctype,
				fieldname,
				"permlevel",
				permlevel,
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


def grant_cost_readers():
	"""Read rights on the costing permlevel of Task and Project for COST_READERS; adds rows only."""
	for doctype in COST_READER_DOCTYPES:
		permlevel = COSTING_FIELDS[doctype][0]
		setup_custom_perms(doctype)
		for role in COST_READERS:
			if frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": permlevel, "if_owner": 0}):
				continue
			frappe.get_doc(
				{"doctype": "Custom DocPerm", "parent": doctype, "parenttype": "DocType", "parentfield": "permissions", "role": role, "permlevel": permlevel, "read": 1}
			).insert(ignore_permissions=True)
		frappe.clear_cache(doctype=doctype)


def after_migrate():
	set_costing_permlevel()
	restrict_activity_cost()
	grant_cost_readers()
