"""Create the four Working Modes of phamos/phamos#2408. Safe to run again: a mode that
already exists (also a disabled one) is left as it is."""

import frappe

from phamos.phamos.doctype.working_mode.working_mode import DEFAULT_WORKING_MODES


def execute():
	for name, sort_order, description in DEFAULT_WORKING_MODES:
		if frappe.db.exists("Working Mode", name):
			continue
		frappe.get_doc(
			{
				"doctype": "Working Mode",
				"working_mode": name,
				"sort_order": sort_order,
				"description": description,
			}
		).insert(ignore_permissions=True)  # a patch runs without a user session
