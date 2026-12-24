"""Fill the new Value Add on existing Timesheet Records (#1742, #1031 decision 4; corrected in #2406).

Until #1896 Percent Billable was both the person's rating and the billing number, so on records
submitted before it the person's rating is their Percent Billable: those get it as Value Add. Where
the Implementation time limit lowered Percent Billable, the comment "Percent billable reduced from X%
to Y% …" keeps the rating the person gave, so X is used.

Every other record gets 100:
- drafts: with "Value Add in billing" on, billable time is actual × Percent Billable × Value Add, so
  copying Percent Billable would bill a draft at 75 % twice (75 % × 75 %);
- records from #1896 on: Percent Billable is a preset from the project (100 customer, 0 internal),
  not a rating.
Percent Billable and the billable hours stored on submitted records stay as they are.
"""

import re

import frappe

REDUCED = re.compile(r"Percent billable reduced from (\d+)% to")

# Release tag v15.162.2 (#1896, Percent Billable preset from the project), in the site's time zone
# this is the latest moment at which Percent Billable was still the person's own rating on production.
PERCENT_BILLABLE_BECAME_A_PRESET = "2026-11-26 12:07:00"
STEPS = ("0", "25", "50", "75", "100")


def execute():
	# Adding the column filled every row with the field default (100), so all rows are rewritten.
	frappe.db.sql(
		"""
		UPDATE `tabTimesheet Record`
		SET value_add = CASE
			WHEN docstatus IN (1, 2) AND creation < %(cutoff)s AND percent_billable IN %(steps)s
			THEN percent_billable ELSE 100 END
		""",
		{"cutoff": PERCENT_BILLABLE_BECAME_A_PRESET, "steps": STEPS},
	)

	comments = frappe.get_all(
		"Comment",
		filters={
			"reference_doctype": "Timesheet Record",
			"comment_type": "Info",
			"content": ("like", "Percent billable reduced from %"),
		},
		fields=["reference_name", "content"],
		order_by="creation asc",
	)
	restored = set()
	for comment in comments:
		match = REDUCED.search(comment.content or "")
		# The first reduction holds the value the person picked; later ones start from a lowered value.
		if not match or match.group(1) not in STEPS or comment.reference_name in restored:
			continue
		restored.add(comment.reference_name)
		record = frappe.db.get_value("Timesheet Record", comment.reference_name, ["docstatus", "creation"], as_dict=True)
		if record and record.docstatus in (1, 2) and str(record.creation) < PERCENT_BILLABLE_BECAME_A_PRESET:
			frappe.db.set_value(
				"Timesheet Record", comment.reference_name, "value_add", match.group(1), update_modified=False
			)
