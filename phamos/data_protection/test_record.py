# Copyright (c) 2027, phamos.eu and contributors
# See license.txt

"""Approval, overview and the record of processing (#2540). The tests roll back and must not commit."""

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.data_protection import record, scan
from phamos.data_protection.doctype.processing_activity.processing_activity import (
	APPROVED,
	TO_CHECK,
	approve,
	take_back_approval,
)
from phamos.data_protection.doctype.processing_activity.test_processing_activity import (
	MANAGER,
	OFFICER,
	OUTSIDER,
	PREFIX,
	_activity,
	_user,
)
from phamos.data_protection.report.data_protection_overview.data_protection_overview import execute


test_ignore = ["User", "DocType"]
ACTIVITY = "Processing Activity"
SYSTEM = "Data Protection System"


class TestApprovalOverviewAndRecord(FrappeTestCase):
	def setUp(self):
		_user(MANAGER, "Data Protection Manager")
		_user(OFFICER, "Data Protection Officer")
		_user(OUTSIDER, "Sales User")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _activity(self, name="Approval", **values):
		"""A processing activity with nothing open, written by the manager."""
		frappe.set_user(MANAGER)
		system = frappe.get_doc(
			{"doctype": SYSTEM, "system_name": f"{PREFIX}{name} System", "operator": "Somebody"}
		).insert()
		values.setdefault("purpose", "Testing")
		values.setdefault("legal_basis", "Contract")
		return _activity(
			name,
			rows=[
				{
					"document_type": "User",
					"personal_fields": "email",
					"retention_period": 2,
					"retention_unit": "Years",
					"counted_from": "Last Changed",
					"at_the_end": "Delete",
				}
			],
			systems=[{"system": system.name, "what_it_gets": "Everything"}],
			**values,
		).insert()

	def _approved(self, name="Approval"):
		doc = self._activity(name)
		frappe.set_user(OFFICER)
		approve(doc.name)
		frappe.set_user(MANAGER)
		return frappe.get_doc(ACTIVITY, doc.name)

	def test_only_the_officer_approves(self):
		doc = self._activity()
		self.assertEqual(doc.status, TO_CHECK)
		self.assertRaises(frappe.PermissionError, approve, doc.name)

		frappe.set_user(OFFICER)
		self.assertEqual(approve(doc.name), APPROVED)
		doc.reload()
		self.assertEqual(doc.status, APPROVED)
		self.assertEqual(doc.approved_by, OFFICER)
		self.assertTrue(doc.approved_on)

		self.assertEqual(take_back_approval(doc.name), TO_CHECK)
		doc.reload()
		self.assertFalse(doc.approved_by)
		self.assertFalse(doc.approved_on)

	def test_nobody_approves_what_they_have_not_seen(self):
		doc = self._activity()
		seen = str(doc.modified)
		doc.purpose = "Changed after the officer opened it"
		doc.save()

		frappe.set_user(OFFICER)
		self.assertRaises(frappe.ValidationError, approve, doc.name, seen)
		self.assertEqual(frappe.db.get_value(ACTIVITY, doc.name, "status"), TO_CHECK)
		self.assertEqual(approve(doc.name, str(doc.modified)), APPROVED)

	def test_saving_never_approves(self):
		doc = self._activity(status=APPROVED, approved_by=MANAGER)
		self.assertEqual(doc.status, TO_CHECK)
		self.assertFalse(doc.approved_by)

		doc.status = APPROVED
		doc.approved_by = MANAGER
		doc.save()
		self.assertEqual(doc.status, TO_CHECK)
		self.assertFalse(doc.approved_by)

	def test_a_change_takes_the_approval_back(self):
		doc = self._approved()

		# Saving without a change keeps it.
		doc.save()
		self.assertEqual(doc.status, APPROVED)
		self.assertEqual(doc.approved_by, OFFICER)

		doc.doctypes[0].retention_period = 3
		doc.save()
		self.assertEqual(doc.status, TO_CHECK)
		self.assertFalse(doc.approved_by)
		self.assertFalse(doc.approved_on)

	def test_a_changed_system_takes_the_approval_back(self):
		doc = self._approved()
		system = frappe.get_doc(SYSTEM, doc.systems[0].system)

		# Who answers for a system is not printed with the processing activity.
		system.responsible = MANAGER
		system.save()
		self.assertEqual(frappe.db.get_value(ACTIVITY, doc.name, "status"), APPROVED)

		system.operator = "Somebody else"
		system.save()
		self.assertEqual(frappe.db.get_value(ACTIVITY, doc.name, ["status", "approved_by"]), (TO_CHECK, None))
		self.assertTrue(
			frappe.db.exists(
				"Comment",
				{
					"reference_doctype": ACTIVITY,
					"reference_name": doc.name,
					"content": ["like", "%was changed%"],
				},
			)
		)

	def test_a_rename_takes_the_approval_back(self):
		doc = self._approved()
		# What a rename calls at its end. The rename itself is left out: it is Frappe's, and tests must not commit.
		doc.after_rename("An older name", doc.name)
		self.assertEqual(frappe.db.get_value(ACTIVITY, doc.name, "status"), TO_CHECK)

	def test_the_overview_says_what_is_missing(self):
		done = self._approved("Overview Done")
		frappe.set_user(MANAGER)
		empty = _activity("Overview Empty").insert()

		_columns, rows, _message, _chart, summary = execute()
		by_name = {row["processing_activity"]: row for row in rows}

		row = by_name[done.name]
		self.assertEqual(row["open_fields"], [])
		self.assertEqual((row["approved"], row["doctypes"], row["systems"]), (1, 1, 1))
		self.assertEqual(row["legal_basis"], "Contract")

		row = by_name[empty.name]
		self.assertEqual(row["open_fields"], ["purpose", "legal_basis", "doctypes", "systems"])
		self.assertEqual((row["approved"], row["purpose"], row["legal_basis"]), (0, "open", "open"))

		done.legal_basis = ""
		done.doctypes[0].at_the_end = ""
		done.save()
		row = {row["processing_activity"]: row for row in execute()[1]}[done.name]
		self.assertEqual(row["open_fields"], ["legal_basis", "periods"])
		self.assertEqual(row["periods"], "1 of 1 open")
		self.assertEqual(row["approved"], 0)

		numbers = {item["label"]: item["value"] for item in summary}
		self.assertEqual(numbers["Processing Activities"], len(rows))
		self.assertEqual(numbers["Approved"] + numbers["To Check"], len(rows))
		if frappe.db.count(scan.RESULT):
			self.assertEqual(
				numbers["Doctypes Not Assigned"], frappe.db.count(scan.RESULT, {"status": scan.NOT_ASSIGNED})
			)
		else:
			self.assertEqual(numbers["Doctypes Not Assigned"], "Not scanned yet")

	def test_the_record_holds_the_approved_processing_activities_only(self):
		approved = self._approved("Record Approved")
		waiting = self._activity("Record Waiting")

		frappe.set_user(OFFICER)
		html = record.html()
		self.assertIn(approved.name, html)
		self.assertNotIn(waiting.name, html)
		self.assertIn("2 Years, counted from: Last Changed", html)
		self.assertIn(approved.systems[0].system, html)
		self.assertIn("Somebody", html)
		# It says that processing activities are missing.
		self.assertIn("processing activities: the ones the data protection officer has approved", html)

		record.download()
		self.assertTrue(frappe.local.response.filecontent.startswith(b"%PDF"))
		self.assertEqual(frappe.local.response.type, "pdf")

		frappe.set_user(OUTSIDER)
		self.assertRaises(frappe.PermissionError, record.download)
