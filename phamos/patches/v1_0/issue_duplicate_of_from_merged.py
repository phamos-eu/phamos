# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Issues merged by Phriend before #2316 get "Duplicate of" = the Issue they were merged into.

Patches run before after_migrate creates the field, so the patch creates the Phriend fields first.
"""

import frappe


def execute():
	from phamos.phriend.setup import ensure_issue_fields

	ensure_issue_fields()
	frappe.db.sql(
		"""update `tabIssue` set duplicate_of = phriend_merged_into
		where ifnull(phriend_merged_into, '') != '' and ifnull(duplicate_of, '') = ''"""
	)
