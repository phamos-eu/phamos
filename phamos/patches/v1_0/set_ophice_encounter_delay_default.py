"""Ophice encounter delay: 400 ms on sites that saved Cockpit Settings before (phamos/phamos#2303).

An Int added to a Single that was saved before has no stored value, and Frappe reads that as 0,
which would open encounters at once. Existing sites get the agreed 400 ms unless someone already
chose a value; a value chosen in the form stays across migrates.
"""

import frappe

from phamos.cockpits.doctype.cockpit_settings.cockpit_settings import DEFAULT_ENCOUNTER_DELAY

SETTINGS = "Cockpit Settings"
FIELD = "ophice_encounter_delay"


def execute():
	"""Store the default (400) for the delay when Cockpit Settings has no value for it yet. Safe to run twice."""
	# tabSingles has no `name` column, so frappe.db.exists can't tell; ask the table directly.
	stored = frappe.db.sql("select 1 from `tabSingles` where doctype = %s and field = %s", (SETTINGS, FIELD))
	if stored:
		return
	frappe.db.set_single_value(SETTINGS, FIELD, DEFAULT_ENCOUNTER_DELAY)
