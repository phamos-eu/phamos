# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Fill in the target dates that are required since #2364.

- An OKR without a Target Date gets the date of the nearest OKR above it that has one.
- A key result row without a Target Date gets its OKR's date.
- OKRs that still have no date (no parent with a date) are printed and logged by name,
  for someone to fill in by hand. They can be saved again only with a date. Their key
  result rows stay without a date too; the next save of the OKR gives them its date.

The values are written without saving the documents, so `modified` stays.
"""

import frappe


def execute():
	missing = backfill_okrs()
	backfill_key_result_rows(dict(frappe.get_all("OKR", fields=["name", "target_date"], as_list=True)))
	if missing:
		names = ", ".join(sorted(missing))
		print(f"OKRs without a target date, fill in by hand: {names}")
		frappe.log_error(title="backfill_okr_target_dates: OKRs without a target date", message=names)


def backfill_okrs():
	"""Give each OKR without a date the date of its nearest ancestor with one; return the rest."""
	okrs = {row.name: row for row in frappe.get_all("OKR", fields=["name", "parent_okr", "target_date"])}
	missing = set()
	for name, okr in okrs.items():
		if okr.target_date:
			continue
		date = ancestor_date(okr, okrs)
		if date:
			frappe.db.set_value("OKR", name, "target_date", date, update_modified=False)
		else:
			missing.add(name)
	return missing


def ancestor_date(okr, okrs):
	seen = {okr.name}
	parent = okrs.get(okr.parent_okr)
	while parent and parent.name not in seen:
		if parent.target_date:
			return parent.target_date
		seen.add(parent.name)
		parent = okrs.get(parent.parent_okr)
	return None


def backfill_key_result_rows(okr_dates):
	rows = frappe.get_all(
		"Measurable",
		filters={"parenttype": "OKR", "time_bound": ["is", "not set"]},
		fields=["name", "parent"],
	)
	for row in rows:
		date = okr_dates.get(row.parent)
		if date:
			frappe.db.set_value("Measurable", row.name, "time_bound", date, update_modified=False)
