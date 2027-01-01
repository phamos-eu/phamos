# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data Protection Category becomes Processing Activity, with its two child tables (#2583).

Runs before the model sync, so the tables and records are renamed, not recreated. Renaming the doctype does not
save its records: who approved what, and when, stays as it is.

Every step looks at what is there first. A site without the register has nothing to rename, and a second run
changes nothing. The tables are looked at on their own, not only the doctypes: after a rename that stopped halfway,
or where a migrate of another branch had removed the old doctype, the records still sit in the old table.
"""

import frappe


RENAMED = {
	"Data Protection Category": "Processing Activity",
	"Data Protection Category DocType": "Processing Activity DocType",
	"Data Protection Category System": "Processing Activity System",
}


def execute():
	for old, new in RENAMED.items():
		rename_doctype(old, new)
	for child in ("Processing Activity DocType", "Processing Activity System"):
		if _has_table(child):
			frappe.db.set_value(
				child,
				{"parenttype": "Data Protection Category"},
				"parenttype",
				"Processing Activity",
				update_modified=False,
			)

	rename_name_field()
	rename_scan_values()


def rename_doctype(old, new):
	if _has_table(old) and _has_table(new):
		if frappe.db.count(new):
			# Both hold records. Nobody can tell here which ones count, so both stay, and the migrate goes on.
			print(f"{old}: not renamed, because {new} already has records. The old table is kept.")
			return
		frappe.db.sql_ddl(f"drop table `tab{new}`")  # empty, and in the way of the rename

	if frappe.db.exists("DocType", old) and not frappe.db.exists("DocType", new):
		frappe.rename_doc("DocType", old, new, force=True)
	if _has_table(old) and not _has_table(new):
		frappe.db.rename_table(old, new)


def _has_table(doctype):
	return frappe.db.table_exists(doctype, cached=False)


def rename_name_field():
	doctype = "Processing Activity"
	if not _has_table(doctype):
		return
	# Frappe remembers the columns of a table. Read them fresh, and forget them again after the change.
	frappe.cache.hdel("table_columns", f"tab{doctype}")
	if frappe.db.has_column(doctype, "category_name") and not frappe.db.has_column(doctype, "activity_name"):
		frappe.db.rename_column(doctype, "category_name", "activity_name")
		frappe.cache.hdel("table_columns", f"tab{doctype}")


def rename_scan_values():
	"""The scan results store the old words as the values of two Select fields."""
	doctype = "Data Protection Scan Result"
	if not _has_table(doctype):
		return
	for fieldname, old, new in (
		("status", "In a Kind of Data", "In a Processing Activity"),
		("found_by", "Kind of Data", "Processing Activity"),
	):
		frappe.db.set_value(doctype, {fieldname: old}, fieldname, new, update_modified=False)
