# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""My Accounting Receipts in the Personal Cockpit (phamos/phamos#2297), as Employee-only users."""

from io import BytesIO
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils.file_manager import save_file
from PIL import Image
from pypdf import PdfReader, PdfWriter

from phamos.accounting.receipt_pdf import as_receipt_pdf
from phamos.api import personal_cockpit as pc
from phamos.api import personal_receipts as pr
from phamos.setup.employee_supplier import ensure_employee_supplier_field
from phamos.tests.test_accounting_receipt_intake import blank_pdf
from phamos.tests.test_employee_supplier import make_supplier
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


class ReceiptCase(FrappeTestCase):
	"""Two employees with a receipt each, one user without an Employee, the switch on."""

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


class TestPersonalReceipts(ReceiptCase):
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


def _photo(size=(40, 20), color="red", fmt="JPEG", **options):
	out = BytesIO()
	Image.new("RGB", size, color).save(out, fmt, **options)
	return out.getvalue()


class TestHandInReceipt(ReceiptCase):
	"""Handing in (phamos/phamos#2298)."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_employee_supplier_field()  # a site that was installed but never migrated lacks it

	def _hand_in(self, content=None, filename="Invoice November.pdf", comment=None, user=ME):
		"""As the browser does it: upload_file has read the file, then calls the endpoint."""
		frappe.set_user(user)
		frappe.local.uploaded_file = blank_pdf() if content is None else content
		frappe.local.uploaded_filename = filename
		frappe.local.form_dict = frappe._dict(comment=comment)
		result = pc.hand_in_receipt()
		if result.get("receipt"):
			for file in frappe.get_all("File", {"attached_to_name": result["receipt"]}, pluck="name"):
				self.addCleanup(frappe.delete_doc, "File", file, force=True, ignore_permissions=True)
		return result

	def test_a_pdf_becomes_my_receipt_in_the_inbox_and_is_read_by_the_ai(self):
		with patch("phamos.ai_agents.runner.enqueue_run") as enqueue:
			result = self._hand_in()
		doc = frappe.get_doc(pr.DOCTYPE, result["receipt"])
		self.assertEqual((doc.employee, doc.uploaded_by, doc.status), (self.me, ME, "Inbox"))
		self.assertEqual(doc.title, "Invoice November")
		file = frappe.db.get_value(
			"File", {"attached_to_name": doc.name}, ["file_url", "is_private"], as_dict=True
		)
		self.assertEqual((doc.attachment, file.is_private), (file.file_url, 1))
		enqueue.assert_called_once()
		self.assertIn(doc.name, [row.name for row in pc.get_my_receipts()["receipts"]])

	def test_the_supplier_comes_only_from_my_employee(self):
		self.assertFalse(frappe.db.get_value(pr.DOCTYPE, self._hand_in()["receipt"], "supplier"))
		frappe.set_user("Administrator")
		supplier = make_supplier("_Test Hand In Firm")
		frappe.db.set_value("Employee", self.me, "custom_supplier", supplier)
		self.assertEqual(frappe.db.get_value(pr.DOCTYPE, self._hand_in()["receipt"], "supplier"), supplier)

	def test_another_employee_cannot_read_what_i_handed_in(self):
		receipt = self._hand_in()["receipt"]
		frappe.set_user(OTHER)
		for read in (pc.get_my_receipt, pc.get_my_receipt_file):
			with self.assertRaises(frappe.PermissionError):
				read(receipt)
		file = frappe.get_doc("File", {"attached_to_name": receipt})
		self.assertFalse(file.has_permission("read", user=OTHER))

	def test_the_comment_is_kept_as_text(self):
		receipt = self._hand_in(comment="Lunch <b>& more</b>\nsecond line")["receipt"]
		content = frappe.db.get_value(
			"Comment", {"reference_name": receipt, "comment_type": "Comment"}, "content"
		)
		self.assertNotIn("<b>", content)
		self.assertEqual(
			pc.get_my_receipt(receipt)["comments"][0]["text"], "Lunch <b>& more</b>\nsecond line"
		)

	def test_my_duplicate_is_named_someone_elses_is_not(self):
		content = blank_pdf()
		first = self._hand_in(content)["receipt"]
		self.assertEqual(self._hand_in(content)["duplicate_of"], first)
		theirs = self._hand_in(content, user=OTHER)
		self.assertNotIn("receipt", theirs)
		self.assertIsNone(theirs["duplicate_of"])

	def test_the_same_photo_twice_is_a_duplicate(self):
		photo = _photo(color="blue")
		first = self._hand_in(photo, "IMG_1.jpg")["receipt"]
		self.assertEqual(self._hand_in(photo, "IMG_1 copy.jpg").get("duplicate_of"), first)

	def test_the_pdf_of_a_photo_carries_no_date_of_today(self):
		# else the same photo handed in a second later would be a new file
		self.assertIn(b"19700101", as_receipt_pdf(_photo()))

	def test_a_photo_becomes_an_upright_pdf(self):
		exif = Image.Exif()
		exif[0x0112] = 6  # rotate a quarter turn
		page = PdfReader(BytesIO(as_receipt_pdf(_photo(exif=exif)))).pages[0]
		self.assertGreater(page.mediabox.height, page.mediabox.width)

	def test_unusable_files_are_refused_with_a_reason(self):
		locked = PdfWriter()
		locked.add_blank_page(width=100, height=100)
		locked.encrypt("secret")
		out = BytesIO()
		locked.write(out)
		cases = {
			"empty": b"",
			"password": out.getvalue(),
			"cannot be read": b"%PDF-1.4 broken",
			"PDF, JPG or PNG": b"<html>invoice.pdf</html>",
			"more than 50 pages": blank_pdf(pages=51),
			"larger than": b"%PDF" + b"0" * (20 * 1024 * 1024),
		}
		before = frappe.db.count(pr.DOCTYPE)
		for reason, content in cases.items():
			with self.subTest(reason), self.assertRaisesRegex(frappe.ValidationError, reason):
				self._hand_in(content)
		self.assertEqual(frappe.db.count(pr.DOCTYPE), before)

	def test_a_picture_that_unpacks_to_too_much_is_refused(self):
		with patch("phamos.accounting.receipt_pdf.MAX_PIXELS", 100):
			with self.assertRaisesRegex(frappe.ValidationError, "too large"):
				self._hand_in(_photo())

	def test_without_employee_or_switch_nothing_can_be_handed_in(self):
		with self.assertRaises(frappe.PermissionError):
			self._hand_in(user=NO_EMPLOYEE)
		frappe.set_user("Administrator")
		self._switch(0)
		with self.assertRaises(frappe.PermissionError):
			self._hand_in()
