# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""My Accounting Receipts in the Personal Cockpit (phamos/phamos#2297), as Employee-only users."""

from io import BytesIO
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils.file_manager import save_file
from pypdf import PdfWriter

from phamos.api import personal_cockpit as pc
from phamos.api import personal_receipts as pr
from phamos.tests.test_personal_checkin import _ensure_employee, _ensure_user


ME = "pr-me@example.com"
OTHER = "pr-other@example.com"
NO_EMPLOYEE = "pr-nobody@example.com"


def _pdf():
	"""A real one-page PDF: Frappe reads uploaded PDFs and refuses broken ones."""
	writer, buffer = PdfWriter(), BytesIO()
	writer.add_blank_page(width=200, height=200)
	writer.write(buffer)
	return buffer.getvalue()


PDF = _pdf()


class TestPersonalReceipts(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		for user in (ME, OTHER, NO_EMPLOYEE):
			_ensure_user(user)
			frappe.get_doc("User", user).remove_roles("System Manager", "Accounts Manager", "Accounts User")
		self.me = _ensure_employee(ME)
		self.other = _ensure_employee(OTHER)
		self._switch(1)
		# no AI run for test receipts
		runner = patch("phamos.ai_agents.runner.enqueue_run")
		runner.start()
		self.addCleanup(runner.stop)
		self.mine = self._receipt("PR mine", self.me)
		self.theirs = self._receipt("PR theirs", self.other)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.local.response = frappe._dict()

	def _switch(self, value):
		frappe.db.set_single_value(pr.COCKPIT_SETTINGS, pr.SWITCH, value)

	def _receipt(self, title, employee, **values):
		return frappe.get_doc(
			{
				"doctype": pr.DOCTYPE,
				"title": title,
				"employee": employee,
				"currency": "EUR",
				"conversion_rate": 1,
				**values,
			}
		).insert(ignore_permissions=True)

	def _attach(self, receipt, file_name="receipt.pdf", content=PDF):
		file = save_file(file_name, content, pr.DOCTYPE, receipt.name, is_private=1)
		self.addCleanup(frappe.delete_doc, "File", file.name, force=True, ignore_permissions=True)
		return file

	def test_the_list_holds_only_my_receipts(self):
		frappe.set_user(ME)
		data = pc.get_my_receipts()
		names = [row.name for row in data["receipts"]]
		self.assertTrue(data["enabled"] and data["has_employee"])
		self.assertIn(self.mine.name, names)
		self.assertNotIn(self.theirs.name, names)
		self.assertEqual(next(r.status for r in data["receipts"] if r.name == self.mine.name), "Inbox")

	def test_someone_elses_receipt_and_file_are_refused(self):
		self._attach(self.theirs)
		frappe.set_user(ME)
		for read in (pc.get_my_receipt, pc.get_my_receipt_file):
			with self.assertRaises(frappe.PermissionError):
				read(self.theirs.name)

	def test_a_missing_receipt_answers_like_someone_elses(self):
		frappe.set_user(ME)
		answers = []
		for name in (self.theirs.name, "AR-does-not-exist"):
			with self.assertRaises(frappe.PermissionError) as raised:
				pc.get_my_receipt(name)
			answers.append(str(raised.exception))
		self.assertEqual(answers[0], answers[1])

	def test_uploaded_by_gives_no_access(self):
		# the sender address of an e-mail can be forged
		receipt = self._receipt("PR e-mailed", self.other, uploaded_by=ME)
		frappe.set_user(ME)
		self.assertNotIn(receipt.name, [row.name for row in pc.get_my_receipts()["receipts"]])
		with self.assertRaises(frappe.PermissionError):
			pc.get_my_receipt(receipt.name)

	def test_a_receipt_without_employee_belongs_to_nobody(self):
		receipt = self._receipt("PR nobody", None)
		frappe.set_user(NO_EMPLOYEE)
		with self.assertRaises(frappe.PermissionError):
			pc.get_my_receipt(receipt.name)

	def test_without_an_employee_the_list_is_empty(self):
		frappe.set_user(NO_EMPLOYEE)
		self.assertEqual(pc.get_my_receipts(), {"enabled": True, "has_employee": False, "receipts": []})

	def test_switched_off_nothing_is_available(self):
		self._attach(self.mine)
		self._switch(0)
		frappe.set_user(ME)
		self.assertEqual(pc.get_my_receipts(), {"enabled": False, "has_employee": False, "receipts": []})
		for read in (pc.get_my_receipt, pc.get_my_receipt_file):
			with self.assertRaises(frappe.PermissionError):
				read(self.mine.name)

	def test_the_detail_shows_the_filled_fields_as_text(self):
		self.mine.update({"note": "<p>Please <b>check</b></p>", "supplier_reference": "INV-7", "sum": 12.5})
		self.mine.save(ignore_permissions=True)
		frappe.set_user(ME)
		detail = pc.get_my_receipt(self.mine.name)
		fields = {row["fieldname"]: row["value"] for row in detail["fields"]}
		self.assertEqual(fields["note"], "Please check")
		self.assertEqual(fields["supplier_reference"], "INV-7")
		self.assertNotIn("payment_reference", fields)  # empty
		self.assertNotIn("ai_document_hash", fields)  # hidden on the form
		self.assertIsNone(detail["file"])

	def test_i_can_open_a_file_accounting_attached(self):
		self._attach(self.mine)
		frappe.set_user(ME)
		self.assertEqual(pc.get_my_receipt(self.mine.name)["file"]["content_type"], "application/pdf")
		pc.get_my_receipt_file(self.mine.name)
		response = frappe.local.response
		self.assertEqual(response.filecontent, PDF)
		self.assertEqual(response.display_content_as, "inline")

	def test_the_attachment_field_cannot_name_another_receipts_file(self):
		file = self._attach(self.theirs, "theirs.pdf")
		frappe.db.set_value(pr.DOCTYPE, self.mine.name, "attachment", file.file_url)
		frappe.set_user(ME)
		self.assertIsNone(pc.get_my_receipt(self.mine.name)["file"])
		with self.assertRaises(frappe.DoesNotExistError):
			pc.get_my_receipt_file(self.mine.name)

	def test_a_web_page_is_a_download_not_a_page(self):
		file = self._attach(self.mine, "receipt.html", b"<script>alert(1)</script>")
		frappe.db.set_value(pr.DOCTYPE, self.mine.name, "attachment", file.file_url)
		frappe.set_user(ME)
		pc.get_my_receipt_file(self.mine.name)
		self.assertEqual(frappe.local.response.display_content_as, "attachment")
		self.assertEqual(frappe.local.response.content_type, "application/octet-stream")
