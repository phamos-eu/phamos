# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data protection register: systems and receivers (phamos/phamos#2537).

bench --site <site> run-tests --app phamos --module phamos.data_protection.doctype.data_protection_system.test_data_protection_system

Uses only doctypes of the framework (Contact, ToDo), so the module can be tested without the rest of this app.
Nothing is committed: everything is rolled back at the end.
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.data_protection.doctype.data_protection_system import data_protection_system as systems
from phamos.data_protection.doctype.processing_activity.test_processing_activity import (
	MANAGER,
	OFFICER,
	OUTSIDER,
	PREFIX,
	_activity,
	_user,
)


# The runner would create and commit the standard test records of the linked doctypes, with customers and
# suppliers behind Contract. These tests need none of them.
test_ignore = ["User", "Country", "Contract"]


def _system(name, **values):
	return frappe.get_doc(
		{"doctype": "Data Protection System", "system_name": PREFIX + name, **values}
	).insert()


class TestDataProtectionSystem(FrappeTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_a_system_lists_the_processing_activities_behind_it(self):
		hosting = _system("Hosting", operator="A hosting company")
		mail = _system("Mail")
		_activity(
			"Employees",
			special_categories=1,
			rows=[{"document_type": "Contact"}, {"document_type": "ToDo"}],
			systems=[{"system": hosting.name, "what_it_gets": "Everything"}, {"system": mail.name}],
		).insert()
		_activity(
			"Applicants",
			files_from_outside=1,
			systems=[{"system": hosting.name, "what_it_gets": "Names"}],
		).insert()
		_activity("Newsletter", rows=[{"document_type": "Contact"}]).insert()  # names no system

		found = systems.processing_activities(hosting.name)
		self.assertEqual([activity.name for activity in found], [PREFIX + "Applicants", PREFIX + "Employees"])
		applicants, employees = found
		self.assertEqual(employees.what_it_gets, "Everything")
		self.assertEqual(employees.doctypes, ["Contact", "ToDo"])
		self.assertTrue(employees.special_categories)
		self.assertFalse(employees.files_from_outside)
		self.assertEqual(applicants.what_it_gets, "Names")
		self.assertEqual(applicants.doctypes, [])
		self.assertFalse(applicants.special_categories)
		self.assertTrue(applicants.files_from_outside)

		self.assertEqual(
			[activity.name for activity in systems.processing_activities(mail.name)], [PREFIX + "Employees"]
		)
		self.assertEqual(systems.processing_activities(_system("Unused").name), [])

	def test_same_system_twice_is_refused(self):
		hosting = _system("Hosting")
		with self.assertRaises(frappe.ValidationError):
			_activity(systems=[{"system": hosting.name}, {"system": hosting.name}]).insert()

	def test_a_system_in_use_cannot_be_deleted(self):
		hosting = _system("Hosting")
		doc = _activity(systems=[{"system": hosting.name}]).insert()
		with self.assertRaises(frappe.LinkExistsError):
			frappe.delete_doc(hosting.doctype, hosting.name)

		doc.set("systems", [])
		doc.save()
		frappe.delete_doc(hosting.doctype, hosting.name)
		self.assertFalse(frappe.db.exists(hosting.doctype, hosting.name))

	def test_only_the_two_roles_reach_the_systems(self):
		manager = _user(MANAGER, "Data Protection Manager")
		officer = _user(OFFICER, "Data Protection Officer")
		outsider = _user(OUTSIDER, "Sales User")
		hosting = _system("Hosting")

		expected = {manager: (True, True), officer: (True, False), outsider: (False, False)}
		for user, (read, write) in expected.items():
			self.assertEqual(
				bool(frappe.has_permission(hosting.doctype, "read", doc=hosting, user=user)), read, user
			)
			self.assertEqual(
				bool(frappe.has_permission(hosting.doctype, "write", doc=hosting, user=user)), write, user
			)
			self.assertEqual(bool(frappe.has_permission(hosting.doctype, "create", user=user)), write, user)

	def test_the_list_behind_a_system_is_only_for_people_of_the_register(self):
		_user(OFFICER, "Data Protection Officer")
		_user(OUTSIDER, "Sales User")
		hosting = _system("Hosting")
		_activity("Employees", systems=[{"system": hosting.name}]).insert()

		frappe.set_user(OFFICER)
		self.assertEqual(
			[activity.name for activity in systems.get_processing_activities(hosting.name)],
			[PREFIX + "Employees"],
		)

		frappe.set_user(OUTSIDER)
		with self.assertRaises(frappe.PermissionError):
			systems.get_processing_activities(hosting.name)
