# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data protection register: kinds of data, entered by hand (phamos/phamos#2536).

bench --site <site> run-tests --app phamos --module phamos.data_protection.doctype.data_protection_category.test_data_protection_category

Uses only doctypes of the framework (Contact, ToDo, Error Log), so the module can be tested without the rest of this app.
Nothing is committed and no table is changed: everything is rolled back at the end.
"""

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.data_protection.doctype.data_protection_category import data_protection_category as register


# The runner would create and commit Frappe's standard test users for the linked doctypes. These tests make
# their own users and roll them back, so nothing stays behind on the site they run on. The systems have their
# own tests, and through them the runner would reach Country and Contract.
test_ignore = ["User", "DocType", "Data Protection System"]

PREFIX = "_Test DP "
MANAGER = "dp-register-manager@example.com"
OFFICER = "dp-register-officer@example.com"
OUTSIDER = "dp-register-outsider@example.com"


def _user(email, *roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	user.set("roles", [])
	user.add_roles(*roles) if roles else user.save(ignore_permissions=True)
	return email


def _category(name="Contacts", rows=None, **values):
	return frappe.get_doc(
		{
			"doctype": "Data Protection Category",
			"category_name": PREFIX + name,
			"doctypes": rows or [],
			**values,
		}
	)


class TestDataProtectionCategory(FrappeTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_fields_are_kept_in_order_and_shown_by_label(self):
		doc = _category(
			rows=[
				{
					"document_type": "Contact",
					"personal_fields": "last_name, first_name\nfirst_name\n email_ids.email_id ",
				}
			]
		).insert()
		row = doc.doctypes[0]
		self.assertEqual(row.personal_fields, "last_name\nfirst_name\nemail_ids.email_id")
		meta = frappe.get_meta("Contact")
		table_label = meta.get_field("email_ids").label
		child_label = frappe.get_meta("Contact Email").get_field("email_id").label
		self.assertEqual(
			row.personal_fields_display,
			", ".join(
				[
					meta.get_field("last_name").label,
					meta.get_field("first_name").label,
					f"{table_label}: {child_label}",
				]
			),
		)

	def test_unknown_field_is_refused(self):
		for fields in ("no_such_field", "email_ids.no_such_field", "first_name.email_id"):
			with self.assertRaises(frappe.ValidationError, msg=fields):
				_category(rows=[{"document_type": "Contact", "personal_fields": fields}]).insert()

	def test_layout_and_table_fields_cannot_be_ticked(self):
		values = {option["value"] for option in register.field_options("Contact")}
		self.assertIn("first_name", values)
		self.assertIn("email_ids.email_id", values)
		self.assertNotIn("email_ids", values)  # the table itself holds no value, its fields do
		layout = [df.fieldname for df in frappe.get_meta("Contact").fields if df.fieldtype == "Section Break"]
		self.assertTrue(layout)
		self.assertFalse(values & set(layout))

	def test_custom_fields_can_be_ticked(self):
		# Reads a custom field the site already has. Creating one would change a table, and that commits.
		custom = frappe.get_all(
			"Custom Field",
			filters={"fieldtype": ["in", ["Data", "Link", "Small Text"]]},
			fields=["dt", "fieldname"],
			limit=1,
		)
		if not custom:
			self.skipTest("This site has no custom field.")
		values = {option["value"] for option in register.field_options(custom[0].dt)}
		self.assertIn(custom[0].fieldname, values)

	def test_same_doctype_twice_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			_category(rows=[{"document_type": "Contact"}, {"document_type": "Contact"}]).insert()

	def test_period_needs_a_unit(self):
		with self.assertRaises(frappe.ValidationError):
			_category(rows=[{"document_type": "Contact", "retention_period": 3}]).insert()
		doc = _category(
			rows=[
				{
					"document_type": "Contact",
					"retention_period": 3,
					"retention_unit": "Years",
					"counted_from": "Created",
					"at_the_end": "Delete",
				}
			]
		).insert()
		self.assertEqual(doc.doctypes[0].retention_period, 3)

	def test_a_doctype_without_fields_and_period_is_fine(self):
		# A kind of data can be written down before the details are known.
		doc = _category(rows=[{"document_type": "Contact"}], purpose="Keep in touch").insert()
		self.assertEqual(doc.doctypes[0].personal_fields or "", "")

	def test_only_the_two_roles_reach_the_register(self):
		manager = _user(MANAGER, "Data Protection Manager")
		officer = _user(OFFICER, "Data Protection Officer")
		outsider = _user(OUTSIDER, "Sales User")
		doc = _category(rows=[{"document_type": "Contact", "personal_fields": "first_name"}]).insert()

		expected = {manager: (True, True), officer: (True, False), outsider: (False, False)}
		for user, (read, write) in expected.items():
			self.assertEqual(bool(frappe.has_permission(doc.doctype, "read", doc=doc, user=user)), read, user)
			self.assertEqual(
				bool(frappe.has_permission(doc.doctype, "write", doc=doc, user=user)), write, user
			)
			self.assertEqual(bool(frappe.has_permission(doc.doctype, "create", user=user)), write, user)

	def test_field_list_is_only_for_people_of_the_register(self):
		_user(OFFICER, "Data Protection Officer")
		_user(OUTSIDER, "Sales User")

		frappe.set_user(OFFICER)
		# The officer has no rights on Error Log itself and still gets its field names: names only, no records.
		self.assertFalse(frappe.has_permission("Error Log", "read"))
		values = {option["value"] for option in register.get_field_options("Error Log")}
		self.assertIn("method", values)

		frappe.set_user(OUTSIDER)
		with self.assertRaises(frappe.PermissionError):
			register.get_field_options("Error Log")

	def test_form_shows_the_labels_in_the_users_language(self):
		doc = _category(rows=[{"document_type": "Contact", "personal_fields": "first_name"}]).insert()
		stored = doc.doctypes[0].personal_fields_display
		loaded = frappe.get_doc(doc.doctype, doc.name)
		loaded.run_method("onload")
		# In English both are the same; what matters is that loading never drops or reorders a field.
		self.assertEqual(loaded.doctypes[0].personal_fields_display, stored)
		self.assertEqual(loaded.doctypes[0].personal_fields, "first_name")
