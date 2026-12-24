# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Issues merged by Phriend before #2316 get "Duplicate of" = the Issue they were merged into.

Patches run before after_migrate creates the field, so the patch creates the Phriend fields first.
"""

import frappe


def execute():
	from phamos.phriend.setup import ensure_issue_fields

	ensure_issue_fields()
	merged_into = dict(
		frappe.db.sql(
			"select name, phriend_merged_into from `tabIssue` where ifnull(phriend_merged_into, '') != ''"
		)
	)
	for name in merged_into:
		# follow merges of merges to the final original, so no chain appears; skip loops and self-links
		original, seen = merged_into[name], {name}
		while original in merged_into and original not in seen:
			seen.add(original)
			original = merged_into[original]
		if original in seen:
			continue
		frappe.db.sql(
			"update `tabIssue` set duplicate_of = %s where name = %s and ifnull(duplicate_of, '') = ''",
			(original, name),
		)
