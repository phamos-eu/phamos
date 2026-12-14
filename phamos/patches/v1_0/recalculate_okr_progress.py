# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Recalculate the stored progress of every OKR with the formula of #2309 (#2360).

#2309 made progress the average of the key result rows and the direct child OKRs, but an OKR
keeps its old value until it is saved again. So the OKR Review page, the list and the tree showed
other numbers than the form. refresh_progress writes the key result rows, Progress and OKR Score
without saving, so `modified` stays. The deepest OKRs go first, so a parent always reads the new
value of its children; each OKR is done once (update_parents=False).

The depth comes from parent_okr, not from lft: lft is not kept up to date on every site.
"""

import frappe


def execute():
	parents = dict(frappe.get_all("OKR", fields=["name", "parent_okr"], as_list=True))
	for name in sorted(parents, key=lambda name: depth(name, parents), reverse=True):
		# One OKR with broken data must not stop the migrate: roll back that OKR, log it, go on.
		# It keeps its old progress until it is saved again.
		frappe.db.savepoint("recalculate_okr_progress")
		try:
			frappe.get_doc("OKR", name).refresh_progress(update_parents=False)
		except Exception:
			frappe.db.rollback(save_point="recalculate_okr_progress")
			frappe.log_error(title=f"recalculate_okr_progress: {name}")


def depth(name, parents):
	"""Number of OKRs above this one; a loop in parent_okr ends the count."""
	seen = {name}
	parent = parents.get(name)
	while parent in parents and parent not in seen:
		seen.add(parent)
		parent = parents[parent]
	return len(seen) - 1
