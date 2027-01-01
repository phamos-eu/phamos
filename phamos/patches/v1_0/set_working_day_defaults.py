"""Working day 08:00 to 18:00 in phamos Settings (phamos/phamos#371).

New fields on a Single that was saved before have no stored value, so the form would show them empty
although 08:00 and 18:00 apply. Existing sites get the values unless someone already chose others.
"""

import frappe

SETTINGS = "phamos Settings"
DEFAULTS = {"working_day_start": "08:00:00", "working_day_end": "18:00:00"}


def execute():
	"""Store the defaults that phamos Settings has no value for yet. Safe to run twice."""
	for field, value in DEFAULTS.items():
		# tabSingles has no `name` column, so frappe.db.exists can't tell; ask the table directly.
		stored = frappe.db.sql(
			"select 1 from `tabSingles` where doctype = %s and field = %s", (SETTINGS, field)
		)
		if not stored:
			frappe.db.set_single_value(SETTINGS, field, value)
