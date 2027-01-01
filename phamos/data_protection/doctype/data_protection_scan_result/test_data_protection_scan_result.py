# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data protection register: the scan for doctypes that are not assigned (phamos/phamos#2538).

bench --site <site> run-tests --app phamos --module phamos.data_protection.doctype.data_protection_scan_result.test_data_protection_scan_result

The scan reads definitions only. The tests use doctypes of the framework, so the module can be tested without
the rest of this app. Nothing is committed and no table is changed: everything is rolled back at the end.
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.data_protection import scan
from phamos.data_protection.doctype.data_protection_scan_result import (
	data_protection_scan_result as results,
)
from phamos.data_protection.doctype.processing_activity.processing_activity import field_options
from phamos.data_protection.doctype.processing_activity.test_processing_activity import (
	MANAGER,
	OFFICER,
	OUTSIDER,
	_activity,
	_user,
)


# The runner would create and commit Frappe's standard test users for the linked doctypes. See the tests of the
# processing activities.
test_ignore = ["User", "DocType"]

RESULT = scan.RESULT
SETTINGS = scan.SETTINGS


def _field(fieldname, fieldtype="Data", label=None, options=None):
	return frappe._dict(fieldname=fieldname, fieldtype=fieldtype, label=label, options=options)


def _made_up_definitions():
	"""Four doctypes that exist nowhere: a person, a visit with a table of guests, and a price list."""
	return frappe._dict(
		doctypes={
			"Person": frappe._dict(name="Person", module="People", istable=0, issingle=0),
			"Visit": frappe._dict(name="Visit", module="People", istable=0, issingle=0),
			"Visit Guest": frappe._dict(name="Visit Guest", module="People", istable=1, issingle=0),
			"Tariff": frappe._dict(name="Tariff", module="Prices", istable=0, issingle=1),
		},
		apps={"People": "people_app"},
		fields={
			"Person": [
				_field("section_details", "Section Break", "Details"),
				_field("first_name", label="First Name"),
				_field("reach_me_at", label="Reach Me At", options="Email"),
				_field("date_of_birth", "Date", "Born"),
				_field("rebirth_count", "Int", "Rebirths"),  # "birth" is neither at the start nor after "_"
				_field("email_me", "Check", "Email Me"),  # a tick box holds no name or number
				_field("photo", "Attach Image", "Photo"),
			],
			"Visit": [
				_field("host", "Link", "Host", "User"),
				_field("room", "Link", "Room", "Room"),
				_field("guests", "Table", "Guests", "Visit Guest"),
			],
			"Visit Guest": [
				_field("guest_phone", label="Phone"),
				_field("employee", "Link", "Employee", "Employee"),
				_field("badge", "Attach", "Badge"),
			],
			"Tariff": [_field("title", label="Title"), _field("customer", "Link", "Customer", "Customer")],
		},
	)


def _free_doctypes(count):
	"""Framework doctypes that no processing activity of this site names."""
	assigned = scan.assigned_doctypes()
	candidates = ["Note", "Event", "Newsletter", "Web Page", "Print Format", "Letter Head", "Workflow"]
	free = [name for name in candidates if name not in assigned and frappe.db.exists("DocType", name)]
	assert len(free) >= count, "the site names too many of the doctypes these tests use"
	return free[:count]


def _result(document_type, **values):
	"""A fresh scan result, as the scan would make it. One the site already has is replaced for the test."""
	for name in frappe.get_all(RESULT, filters={"document_type": document_type}, pluck="name"):
		frappe.delete_doc(RESULT, name, ignore_permissions=True, force=True)
	doc = frappe.new_doc(RESULT)
	doc.update({"document_type": document_type, "found_by": scan.PERSONAL_FIELDS, **values})
	return doc.insert(ignore_permissions=True)


class TestDataProtectionScan(FrappeTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_scan_finds_fields_links_and_files_and_counts_child_tables_for_their_parent(self):
		hits = scan.find_personal_data(
			_made_up_definitions(), ["User", "Employee"], ["first_name", "birth", "phone", "email"]
		)
		self.assertEqual(sorted(hits), ["Person", "Tariff", "Visit"])  # the child table is not listed

		person = hits["Person"]
		self.assertEqual(
			[field.name for field in person.personal_fields], ["first_name", "reach_me_at", "date_of_birth"]
		)
		self.assertEqual(
			[field.label for field in person.personal_fields], ["First Name", "Reach Me At", "Born"]
		)
		self.assertEqual(person.people_links, [])
		self.assertEqual((person.can_hold_files, person.app, person.is_single), (1, "people_app", 0))

		visit = hits["Visit"]
		self.assertEqual([field.name for field in visit.personal_fields], ["guests.guest_phone"])
		self.assertEqual(visit.personal_fields[0].label, "Guests: Phone")
		self.assertEqual(
			[(field.name, field.target) for field in visit.people_links],
			[("host", "User"), ("guests.employee", "Employee")],
		)
		self.assertEqual(visit.can_hold_files, 1)  # the badge of a guest

		tariff = hits["Tariff"]  # a customer is not in the list of people given here
		self.assertEqual((tariff.personal_fields, tariff.people_links, tariff.can_hold_files), ([], [], 0))
		self.assertEqual(tariff.is_single, 1)

	def test_scan_reads_the_definitions_of_the_site(self):
		hits = scan.find_personal_data(
			scan.read_definitions(), scan.DEFAULT_PERSON_DOCTYPES, scan.DEFAULT_FIELD_NAME_HINTS
		)
		self.assertIn("email", [field.name for field in hits["User"].personal_fields])
		self.assertIn(
			("allocated_to", "User"), [(field.name, field.target) for field in hits["ToDo"].people_links]
		)
		self.assertNotIn("DocField", hits)  # a child table

	def test_run_stores_results_once_and_removes_what_is_no_longer_found(self):
		hits = scan.find_personal_data(
			scan.read_definitions(), scan.person_doctypes(), scan.field_name_hints()
		)
		delete_my_data = {entry.get("doctype") for entry in frappe.get_hooks("user_data_fields")}
		assigned = scan.assigned_doctypes()
		nothing_found = [
			name
			for name, hit in hits.items()
			if not hit.personal_fields
			and not hit.people_links
			and name not in delete_my_data
			and name not in assigned
		]
		stale, decided = nothing_found[:2]
		_result(stale)
		_result(decided, no_personal_data=1, reason="Prices only.", personal_fields="a_field_it_had_once")

		counts = scan.run()
		user = frappe.get_doc(RESULT, {"document_type": "User"})
		self.assertEqual(user.found_by, scan.PERSONAL_FIELDS)
		self.assertIn("email", user.personal_fields.split("\n"))
		self.assertEqual(user.status, scan.status_of("User" in assigned, user.no_personal_data))
		contact = frappe.get_doc(RESULT, {"document_type": "Contact"})
		self.assertEqual(contact.in_delete_my_data, 1)  # Frappe's own list names Contact
		self.assertFalse(frappe.db.exists(RESULT, {"document_type": "DocField"}))
		self.assertEqual(counts["found"], frappe.db.count(RESULT))

		# Nothing points at the first any more, so it is gone. The second stays, because a person decided on it,
		# and shows what the scan sees now.
		self.assertFalse(frappe.db.exists(RESULT, {"document_type": stale}))
		kept = frappe.db.get_value(
			RESULT, {"document_type": decided}, ["status", "found_by", "personal_fields"], as_dict=True
		)
		self.assertEqual(
			(kept.status, kept.found_by or "", kept.personal_fields or ""), (scan.NO_PERSONAL_DATA, "", "")
		)

		again = scan.run()
		self.assertEqual((again["new"], again["removed"], again["found"]), (0, 0, counts["found"]))

	def test_no_personal_data_needs_a_reason_and_records_who_decided(self):
		_user(MANAGER, "Data Protection Manager")
		(document_type,) = _free_doctypes(1)
		name = _result(document_type).name
		self.assertEqual(frappe.db.get_value(RESULT, name, "status"), scan.NOT_ASSIGNED)

		frappe.set_user(MANAGER)
		doc = frappe.get_doc(RESULT, name)
		doc.no_personal_data = 1
		self.assertRaises(frappe.ValidationError, doc.save)

		doc = frappe.get_doc(RESULT, name)
		doc.update({"no_personal_data": 1, "reason": "Settings only, no names."})
		doc.save()
		self.assertEqual((doc.status, doc.decided_by), (scan.NO_PERSONAL_DATA, MANAGER))
		self.assertTrue(doc.decided_on)

		doc.no_personal_data = "0"  # as it arrives from outside the form
		doc.save()
		self.assertEqual((doc.status, doc.reason, doc.decided_by), (scan.NOT_ASSIGNED, None, None))

	def test_add_to_a_processing_activity_ticks_the_found_fields_and_the_status_follows(self):
		_user(MANAGER, "Data Protection Manager")
		document_type, other = _free_doctypes(2)
		known = field_options(document_type)[0]["value"]
		result = _result(document_type, personal_fields=f"{known}\nno_such_field")
		untouched = _result(other)

		frappe.set_user(MANAGER)
		activity = _activity("Notes").insert()
		added = results.add_to_processing_activity([result.name], activity.name)
		self.assertEqual(added, [document_type])
		activity.reload()
		row = activity.doctypes[0]
		self.assertEqual((row.document_type, row.personal_fields), (document_type, known))
		self.assertFalse(row.retention_period)  # the period stays open for a person to set
		self.assertEqual(frappe.db.get_value(RESULT, result.name, "status"), scan.ASSIGNED)
		self.assertEqual(frappe.db.get_value(RESULT, untouched.name, "status"), scan.NOT_ASSIGNED)

		# A second time adds nothing, and a doctype a processing activity names cannot be marked.
		self.assertEqual(results.add_to_processing_activity([result.name], activity.name), [])
		self.assertRaises(
			frappe.ValidationError, results.mark_no_personal_data, [result.name], "No names in it."
		)

		activity.reload()
		activity.set("doctypes", [])
		activity.save()
		self.assertEqual(frappe.db.get_value(RESULT, result.name, "status"), scan.NOT_ASSIGNED)

	def test_naming_a_doctype_in_a_processing_activity_removes_the_mark(self):
		(document_type,) = _free_doctypes(1)
		result = _result(document_type, no_personal_data=1, reason="No names in it.")
		self.assertEqual(result.status, scan.NO_PERSONAL_DATA)

		activity = _activity("Notes", rows=[{"document_type": document_type}]).insert()
		result.reload()
		self.assertEqual((result.status, result.no_personal_data, result.reason), (scan.ASSIGNED, 0, None))

		activity.delete()
		self.assertEqual(frappe.db.get_value(RESULT, result.name, "status"), scan.NOT_ASSIGNED)

	def test_only_the_manager_scans_and_decides(self):
		_user(MANAGER, "Data Protection Manager")
		_user(OFFICER, "Data Protection Officer")
		_user(OUTSIDER, "Sales User")
		(document_type,) = _free_doctypes(1)
		name = _result(document_type).name
		activity = _activity("Notes").insert()

		frappe.set_user(MANAGER)
		self.assertTrue(frappe.has_permission(RESULT, "write"))
		self.assertFalse(frappe.has_permission(RESULT, "create"))  # results are made by the scan only
		self.assertFalse(frappe.has_permission(RESULT, "delete"))

		frappe.set_user(OFFICER)
		self.assertTrue(frappe.has_permission(RESULT, "read"))
		self.assertTrue(frappe.has_permission(SETTINGS, "read"))
		self.assertFalse(frappe.has_permission(SETTINGS, "write"))
		self.assertRaises(frappe.PermissionError, results.run_scan)
		self.assertRaises(frappe.PermissionError, results.mark_no_personal_data, [name], "No names in it.")
		self.assertRaises(frappe.PermissionError, results.add_to_processing_activity, [name], activity.name)

		frappe.set_user(OUTSIDER)
		self.assertFalse(frappe.has_permission(RESULT, "read"))
		self.assertFalse(frappe.has_permission(SETTINGS, "read"))
		self.assertRaises(frappe.PermissionError, results.run_scan)

	def test_scan_after_an_update_runs_only_when_switched_on(self):
		with patch.object(scan, "run") as run:
			frappe.db.set_single_value(SETTINGS, "scan_after_update", 0)
			scan.scan_after_update()
			run.assert_not_called()

			frappe.db.set_single_value(SETTINGS, "scan_after_update", 1)
			scan.scan_after_update()
			scan.scan_after_update("another_app")  # as Frappe calls it after an app was installed
			self.assertEqual(run.call_count, 2)

		# A scan that fails does not stop the update.
		with patch.object(scan, "run", side_effect=ValueError("broken")):
			scan.scan_after_update()
