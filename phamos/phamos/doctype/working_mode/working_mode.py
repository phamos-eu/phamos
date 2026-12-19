# Copyright (c) 2026, Phamos GmbH and contributors
# For license information, please see license.txt

"""Who someone worked with during a Timesheet Record (phamos/phamos#2408).

Until #2406 this was stored in Activity Type; Activity Type goes back to ERPNext costing.
"""

import frappe
from frappe.model.document import Document

# Created by patches/v1_0/create_working_modes.py; (name, sort order, description).
DEFAULT_WORKING_MODES = (
	(
		"Working Alone",
		10,
		"Software development, working on issues, documentation, internal activities (HR, sales, accounting, ...).",
	),
	("Working in the Team", 20, "Aligning on tasks, internal meetings on and off tasks."),
	(
		"Working with Customer",
		30,
		"Consulting in weekly meetings, sales calls, on-site meetings of all kinds, discussing requirements.",
	),
	(
		"Working with other External Party",
		40,
		"Partners, suppliers, authorities or anyone else outside phamos who is not the customer.",
	),
)

# The working modes the old patch v1_0/add_activity_types_update stored as Activity Type, and their
# Working Mode. Reports read old Timesheet rows through this until the migration of #2410 has run.
LEGACY_ACTIVITY_TYPES = {
	"working alone": "Working Alone",
	"working with team": "Working in the Team",
	"working with customer": "Working with Customer",
}


class WorkingMode(Document):
	pass


@frappe.whitelist()
def get_working_modes():
	"""The enabled working modes, in their sort order, for the timer and record dialogs."""
	if not frappe.has_permission("Working Mode", "read"):
		frappe.throw(frappe._("Not permitted to read Working Modes."), frappe.PermissionError)
	return frappe.get_all(
		"Working Mode",
		filters={"disabled": 0},
		fields=["name", "description"],
		order_by="sort_order asc, name asc",
	)
