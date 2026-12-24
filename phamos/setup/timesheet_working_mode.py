# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Working Mode on the ERPNext Timesheet row (phamos/phamos#2408). Called from after_migrate; idempotent.

The Timesheet Record copies its Working Mode into the row when it creates the Timesheet
(``TimesheetRecord.create_timesheet``), next to the Activity Type that ERPNext uses for costing.

Placement follows phamos/cockpits/setup.py: the section "Implementation Specific" at the very top.
Timesheet Detail starts with plain fields (activity_type, from_time), so an unlabelled Section Break
closes the section and keeps them out of it. Not in the grid: its ten columns are taken.
"""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

IMPLEMENTATION_SECTION = "custom_implementation_specific"
WORKING_MODE_FIELD = "custom_working_mode"

TIMESHEET_DETAIL_FIELDS = {
	"Timesheet Detail": [
		{
			"fieldname": IMPLEMENTATION_SECTION,
			"label": "Implementation Specific",
			"fieldtype": "Section Break",
			"insert_after": "",
			"collapsible": 0,
			"module": "Phamos",
		},
		{
			"fieldname": WORKING_MODE_FIELD,
			"label": "Working Mode",
			"fieldtype": "Link",
			"options": "Working Mode",
			"insert_after": IMPLEMENTATION_SECTION,
			"in_standard_filter": 1,
			"description": "Who the time was worked with. Copied from the Timesheet Record.",
			"module": "Phamos",
		},
		{
			"fieldname": f"{IMPLEMENTATION_SECTION}_end",
			"fieldtype": "Section Break",
			"insert_after": WORKING_MODE_FIELD,
			"module": "Phamos",
		},
	]
}


def after_migrate():
	create_custom_fields(TIMESHEET_DETAIL_FIELDS, update=True)
