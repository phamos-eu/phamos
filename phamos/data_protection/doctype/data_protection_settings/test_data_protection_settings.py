# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data protection register: the settings of the scan (phamos/phamos#2538).

bench --site <site> run-tests --app phamos --module phamos.data_protection.doctype.data_protection_settings.test_data_protection_settings

Nothing is committed: everything is rolled back at the end.
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.data_protection import scan


# See the tests of the processing activities: the runner must not create and commit Frappe's standard test users.
test_ignore = ["User", "DocType"]

SETTINGS = scan.SETTINGS


class TestDataProtectionSettings(FrappeTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_settings_keep_the_lists_clean_and_fall_back_to_the_built_in_ones(self):
		settings = frappe.get_doc(SETTINGS)
		settings.person_doctypes = "User\nNo Such Doctype Anywhere"
		self.assertRaises(frappe.ValidationError, settings.save)

		settings = frappe.get_doc(SETTINGS)
		settings.person_doctypes = " Contact \nUser\nContact"
		settings.field_name_hints = " Geburt , telefon,geburt"
		settings.save()
		self.assertEqual(settings.person_doctypes, "Contact\nUser")
		self.assertEqual(settings.field_name_hints, "geburt, telefon")
		self.assertEqual(scan.person_doctypes(), ["Contact", "User"])
		self.assertEqual(scan.field_name_hints(), ["geburt", "telefon"])

		settings.field_name_hints = "e-mail"
		self.assertRaises(frappe.ValidationError, settings.save)

		settings = frappe.get_doc(SETTINGS)
		settings.person_doctypes = ""
		settings.field_name_hints = ""
		settings.save()
		self.assertIn("User", settings.person_doctypes.split("\n"))
		self.assertEqual(scan.field_name_hints(), list(scan.DEFAULT_FIELD_NAME_HINTS))
