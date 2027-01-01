# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Issue field "Duplicate of" (#2316): it marks only, points to the original, merging fills it."""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.custom_scripts.custom_python.issue_dashboard import get_issue_dashboard_data
from phamos.patches.v1_0 import issue_duplicate_of_from_merged
from phamos.phriend import duplicates, setup


@patch("frappe.enqueue")
class TestIssueDuplicateOf(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		setup.ensure_issue_fields()
		setup.ensure_merged_status()

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("duplicate_of")
		frappe.db.set_single_value("Phriend Settings", {"enabled": 1, "allowed_role": None})
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="duplicate_of")
		frappe.clear_document_cache("Phriend Settings", "Phriend Settings")

	def issue(self, title, **fields):
		doc = frappe.get_doc({"doctype": "Issue", "subject": title, **fields})
		doc.flags.ignore_mandatory = True
		with patch("phamos.ai_agents.runner.enqueue_run"):
			return doc.insert(ignore_permissions=True)

	def test_marks_only(self, _enqueue):
		original = self.issue("Login fails")
		copy = self.issue("Cannot log in", status="Open")
		copy.duplicate_of = original.name
		copy.save(ignore_permissions=True)
		self.assertEqual(
			frappe.db.get_value("Issue", copy.name, ["status", "duplicate_of"]), ("Open", original.name)
		)

	def test_not_itself_and_no_chain(self, _enqueue):
		original = self.issue("Login fails")
		copy = self.issue("Cannot log in", duplicate_of=original.name)
		myself = self.issue("Myself")
		myself.duplicate_of = myself.name
		with self.assertRaises(frappe.ValidationError):
			myself.save(ignore_permissions=True)
		third = self.issue("Login broken")
		third.duplicate_of = copy.name  # a duplicate of a duplicate
		with self.assertRaisesRegex(frappe.ValidationError, original.name):
			third.save(ignore_permissions=True)
		other = self.issue("Sign-in page")
		original.reload()
		original.duplicate_of = other.name  # an original with duplicates can't become one
		with self.assertRaisesRegex(frappe.ValidationError, original.name):
			original.save(ignore_permissions=True)
		copy.reload()
		copy.subject = "Cannot log in at all"  # an unrelated save of a duplicate still works
		copy.save(ignore_permissions=True)

	def test_existing_chain_does_not_block_other_saves(self, _enqueue):
		"""A chain that did not come through the form (import, two saves at once) never locks the Issue."""
		first, second, third = (self.issue(title) for title in ("One", "Two", "Three"))
		frappe.db.set_value("Issue", second.name, "duplicate_of", first.name)
		frappe.db.set_value("Issue", third.name, "duplicate_of", second.name)
		third.reload()
		third.status = "Replied"
		third.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Issue", third.name, "status"), "Replied")

	def test_connections_list_duplicates(self, _enqueue):
		data = get_issue_dashboard_data({"fieldname": "issue", "transactions": []})
		self.assertIn({"label": "Duplicates", "items": ["Issue"]}, data["transactions"])
		self.assertEqual(data["non_standard_fieldnames"]["Issue"], "duplicate_of")

	def phriend(self, title):
		return self.issue(
			f"[Bug] {title}",
			phriend_type="Bug",
			phriend_reported_by_name="Sara Khan",
			phriend_ref_doctype="Timesheet",
		).name

	def test_merge_fills_it_and_moves_earlier_duplicates(self, _enqueue):
		a = self.phriend("Timesheet does not save")
		b = self.phriend("Save button greyed out")
		early = self.issue("Saving fails", duplicate_of=b).name
		with patch("frappe.desk.doctype.notification_log.notification_log.enqueue_create_notification"):
			duplicates.merge_issues([a, b], keep=a)
		self.assertEqual(
			frappe.db.get_value("Issue", b, ["status", "phriend_merged_into", "duplicate_of"]),
			("Merged", a, a),
		)
		self.assertEqual(frappe.db.get_value("Issue", early, "duplicate_of"), a)
		self.assertFalse(frappe.db.get_value("Issue", a, "duplicate_of"))

	def test_kept_issue_becomes_the_original(self, _enqueue):
		b = self.phriend("Save button greyed out")
		a = self.phriend("Timesheet does not save")
		frappe.db.set_value("Issue", a, "duplicate_of", b)
		with patch("frappe.desk.doctype.notification_log.notification_log.enqueue_create_notification"):
			duplicates.merge_issues([a, b], keep=a)
		self.assertFalse(frappe.db.get_value("Issue", a, "duplicate_of"))
		self.assertEqual(frappe.db.get_value("Issue", b, "duplicate_of"), a)

	def test_kept_duplicate_passes_on_its_original(self, _enqueue):
		x = self.issue("The real original").name
		a = self.phriend("Timesheet does not save")
		b = self.phriend("Save button greyed out")
		frappe.db.set_value("Issue", a, "duplicate_of", x)
		with patch("frappe.desk.doctype.notification_log.notification_log.enqueue_create_notification"):
			duplicates.merge_issues([a, b], keep=a)
		self.assertEqual(frappe.db.get_value("Issue", b, ["phriend_merged_into", "duplicate_of"]), (a, x))

	def test_patch_fills_it_from_earlier_merges(self, _enqueue):
		"""Follows merges of merges, skips self-links; a second run changes nothing."""
		a = self.issue("Kept").name
		b = self.issue("Merged earlier").name
		c = self.issue("Merged before that").name
		loop = self.issue("Merged into itself").name
		frappe.db.set_value("Issue", b, {"phriend_merged_into": a, "duplicate_of": None})
		frappe.db.set_value("Issue", c, {"phriend_merged_into": b, "duplicate_of": None})
		frappe.db.set_value("Issue", loop, {"phriend_merged_into": loop, "duplicate_of": None})
		issue_duplicate_of_from_merged.execute()
		self.assertEqual(frappe.db.get_value("Issue", b, "duplicate_of"), a)
		self.assertEqual(frappe.db.get_value("Issue", c, "duplicate_of"), a)  # to the final original
		self.assertFalse(frappe.db.get_value("Issue", loop, "duplicate_of"))
		marks = {"duplicate_of": ("is", "set")}
		before = frappe.get_all("Issue", filters=marks, fields=["name", "duplicate_of", "modified"])
		issue_duplicate_of_from_merged.execute()
		self.assertCountEqual(
			frappe.get_all("Issue", filters=marks, fields=["name", "duplicate_of", "modified"]), before
		)
