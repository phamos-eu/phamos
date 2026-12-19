"""Prepare Value Add and Percent Billable on Timesheet Record for the change from Select to Int (#2407).

Runs before the model sync turns both columns into whole numbers, so the column change can't fail
on a stored value MariaDB won't convert:
- empty, NULL or not a number: Value Add 100, Percent Billable 0 (the field defaults; empty Percent
  Billable already counted as 0 in billing);
- a number with decimals or outside 0–100: rounded and kept within 0–100.
Values "0" … "100" stay as they are. Safe to run twice; a site without the columns is skipped.
"""

import frappe

NUMBER = r"^[[:space:]]*-?[0-9]+([.][0-9]+)?[[:space:]]*$"
DEFAULTS = {"value_add": "100", "percent_billable": "0"}


def execute():
	if not frappe.db.table_exists("Timesheet Record"):
		return
	fieldnames = [f for f in DEFAULTS if frappe.db.has_column("Timesheet Record", f)]
	normalize_percent_columns("tabTimesheet Record", fieldnames)


def normalize_percent_columns(table, fieldnames):
	"""Rewrite every value of `fieldnames` in `table` that is not a whole number 0–100 (see above).
	Table and fieldnames come from this module and its test, never from input."""
	for fieldname in fieldnames:
		frappe.db.sql(
			f"""
			UPDATE `{table}`
			SET `{fieldname}` = IF(
				`{fieldname}` REGEXP %(number)s,
				CAST(LEAST(GREATEST(ROUND(CAST(TRIM(`{fieldname}`) AS DECIMAL(20, 6))), 0), 100) AS CHAR),
				%(default)s
			)
			WHERE `{fieldname}` IS NULL
				OR NOT (`{fieldname}` REGEXP '^(0|[1-9][0-9]?|100)$')
			""",
			{"number": NUMBER, "default": DEFAULTS[fieldname]},
		)
