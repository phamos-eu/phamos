# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Remove the OKR DocTypes nobody used, with their tables and records (#2309).

Check-ins are now comments on the OKR; blockers and dependencies are free text in the OKR's Risks section.
Parents come before their child tables: Frappe refuses to delete a child table that a DocType still uses.
"""

import frappe


UNUSED_DOCTYPES = ("OKR Check In", "OKR Team", "OKR Responsible Person", "OKR Blocker", "OKR Dependency")


def execute():
	for doctype in UNUSED_DOCTYPES:
		frappe.delete_doc("DocType", doctype, force=True, ignore_missing=True)
		frappe.db.sql_ddl(f"DROP TABLE IF EXISTS `tab{doctype}`")
