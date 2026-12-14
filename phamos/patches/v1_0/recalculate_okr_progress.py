# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Recalculate the stored progress of every OKR with the formula of #2309 (#2360).

#2309 made progress the average of the key result rows and the direct child OKRs, but an OKR
keeps its old value until it is saved again. So the OKR Review page, the list and the tree showed
other numbers than the form. refresh_progress writes the key result rows, Progress and OKR Score
without saving, so `modified` stays. The deepest OKRs go first (highest lft), so a parent always
reads the new value of its children; each OKR is done once (update_parents=False).
"""

import frappe


def execute():
	for name in frappe.get_all("OKR", order_by="lft desc", pluck="name"):
		frappe.get_doc("OKR", name).refresh_progress(update_parents=False)
