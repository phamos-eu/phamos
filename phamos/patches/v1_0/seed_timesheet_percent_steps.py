"""Seed the Percent Steps in Phamos Settings with 0, 25, 50, 75 and 100 (#2407).

These were the fixed options of Value Add and Percent Billable until now. Only an empty table is
filled, so a site that changed its steps keeps them and running this twice adds nothing.
"""

import frappe

from phamos.phamos.timesheet_utils import DEFAULT_PERCENT_STEPS


def execute():
	settings = frappe.get_single("phamos Settings")  # the DocType's real name
	if settings.get("timesheet_percent_steps"):
		return
	for idx, percent in enumerate(DEFAULT_PERCENT_STEPS, start=1):
		# Rows are inserted directly: saving the whole Settings would run its unrelated validations.
		row = settings.append("timesheet_percent_steps", {"percent": percent})
		row.idx = idx
		row.db_insert()
