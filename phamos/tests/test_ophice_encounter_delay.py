# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Ophice encounter delay (phamos/phamos#2303): Cockpit Settings → Ophice → Encounter delay (ms),
the pause after a stop before the chat and the call open."""

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice
from phamos.patches.v1_0 import set_ophice_encounter_delay_default as patch

SETTINGS, FIELD = patch.SETTINGS, patch.FIELD


def _stored():
	return frappe.db.sql("select value from `tabSingles` where doctype = %s and field = %s", (SETTINGS, FIELD))


def _drop():
	frappe.db.sql("delete from `tabSingles` where doctype = %s and field = %s", (SETTINGS, FIELD))
	frappe.db.value_cache.pop(SETTINGS, None)


def _set(value):
	frappe.db.set_single_value(SETTINGS, FIELD, value)
	frappe.db.value_cache.pop(SETTINGS, None)


class OphiceEncounterDelayTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.db.value_cache.pop(SETTINGS, None)

	def test_patch_stores_400_when_nothing_is_stored(self):
		_drop()
		patch.execute()
		self.assertEqual(_stored(), (("400",),))

	def test_patch_keeps_a_chosen_value(self):
		_set(2500)
		patch.execute()
		self.assertEqual(_stored(), (("2500",),))

	def test_patch_keeps_a_chosen_zero(self):
		_set(0)
		patch.execute()
		self.assertEqual(_stored(), (("0",),))

	def test_chosen_value_survives_a_migrate(self):
		# Migrate runs the patch again on a site that skipped it, and syncs the field's default.
		_set(650)
		patch.execute()
		frappe.reload_doc("cockpits", "doctype", "cockpit_settings", force=True)
		self.assertEqual(_stored(), (("650",),))
		self.assertEqual(ophice.get_space()["encounter_delay"], 650)

	def test_get_space_sends_the_delay(self):
		_set(1500)
		self.assertEqual(ophice.get_space()["encounter_delay"], 1500)

	def test_get_space_sends_400_when_never_saved(self):
		# A fresh install marks the patch as done without running it.
		_drop()
		self.assertEqual(ophice.get_space()["encounter_delay"], 400)

	def test_get_space_sends_a_chosen_zero(self):
		_set(0)
		self.assertEqual(ophice.get_space()["encounter_delay"], 0)

	def test_get_space_keeps_the_delay_in_range(self):
		_set(50000)
		self.assertEqual(ophice.get_space()["encounter_delay"], 10000)

	def test_delay_outside_the_range_is_refused_on_save(self):
		settings = frappe.get_single(SETTINGS)
		for bad in (-1, 10001):
			settings.ophice_encounter_delay = bad
			with self.assertRaises(frappe.ValidationError):
				settings.validate()

	def test_delay_inside_the_range_is_accepted(self):
		settings = frappe.get_single(SETTINGS)
		for good in (0, 800, 10000):
			settings.ophice_encounter_delay = good
			settings.validate()
