# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Set Fed by Child OKRs on the key result rows that child OKRs feed (#2391).

The flag is new; from now on each save and each parent refresh keeps it up to date. Only the flag is
written: the override is off everywhere, so progress and confidence stay as they are.
"""

import frappe


def execute():
	for name in frappe.get_all("OKR", pluck="name"):
		# One OKR with broken data must not stop the migrate: roll back that OKR, log it, go on.
		# It gets its flags when it is saved again.
		frappe.db.savepoint("mark_fed_key_results")
		try:
			mark_rows(frappe.get_doc("OKR", name))
		except Exception:
			frappe.db.rollback(save_point="mark_fed_key_results")
			frappe.log_error(title=f"mark_key_results_fed_by_child_okrs: {name}")


def mark_rows(okr):
	by_row, _unlinked = okr.child_okrs_by_row()
	okr.set_fed_by_child_okrs(by_row)
	for row in okr.measurables:
		frappe.db.set_value(
			"Measurable", row.name, "fed_by_child_okrs", row.fed_by_child_okrs, update_modified=False
		)
