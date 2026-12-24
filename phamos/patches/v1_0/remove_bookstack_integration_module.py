# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The BookStack module moved to the bookstack app, with the same DocTypes. Only its old, now empty
Module Def is left."""

import frappe


MODULE = "Bookstack Integration"


def execute():
	if not frappe.db.exists("DocType", {"module": MODULE}):
		frappe.delete_doc("Module Def", MODULE, ignore_missing=True, force=True)
