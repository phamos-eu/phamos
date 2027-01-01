# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Phriend floats on the map as everywhere else (phamos/phamos#2559): the areas of the former kind
"Phriend" go, and their land is free again.
"""

import frappe


def execute():
	for name in frappe.get_all("Ophice Area", filters={"kind": "Phriend"}, pluck="name"):
		# force: a saved chat from a time the area was a meeting area keeps its link and stays.
		frappe.delete_doc("Ophice Area", name, ignore_permissions=True, force=True)
