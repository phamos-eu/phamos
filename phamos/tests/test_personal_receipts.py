# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""My Accounting Receipts in the Personal Cockpit (phamos/phamos#2297), as Employee-only users."""

from io import BytesIO
from unittest import skipUnless
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils.file_manager import save_file
from PIL import Image
from pypdf import PdfReader, PdfWriter

from phamos.accounting.receipt_pdf import as_receipt_pdf
from phamos.api import accounting_spa
from phamos.api import issue_chat
from phamos.api import personal_cockpit as pc
from phamos.api import personal_receipts as pr
from phamos.phamos.doctype.accounting_receipt import accounting_receipt as receipt_module
from phamos.phamos.doctype.accounting_receipt import data_extract, mistral_pdf
from phamos.setup.employee_supplier import ensure_employee_supplier_field
from phamos.tests.test_employee_supplier import make_supplier
from phamos.tests.test_personal_checkin import _ensure_employee, _ensure_user


# the real function: ReceiptCase replaces it in its module
EXTRACT = mistral_pdf.extract_from_pdf_and_update_ar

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


def blank_pdf(pages=1):
	"""A PDF whose content no other test has."""
	writer, buffer = PdfWriter(), BytesIO()
	for _page in range(pages):
		writer.add_blank_page(width=200, height=200)
	writer.add_metadata({"/Title": frappe.generate_hash()})
	writer.write(buffer)
	return buffer.getvalue()


class ReceiptCase(FrappeTestCase):
	"""Two employees with a receipt each, one user without an Employee, the switch on."""

	def setUp(self):
		# after every test, so that the titles stay free. Added first, so it runs after the files are deleted.
		self.addCleanup(frappe.db.rollback)
		frappe.set_user("Administrator")
		for user in (ME, OTHER, NO_EMPLOYEE):
			_ensure_user(user)
			frappe.get_doc("User", user).remove_roles("System Manager", "Accounts Manager", "Accounts User")
		self.me = _ensure_employee(ME)
		self.other = _ensure_employee(OTHER)
		self._switch(1)
		# no PDF reading for test receipts
		runner = patch("phamos.phamos.doctype.accounting_receipt.mistral_pdf.extract_from_pdf_and_update_ar")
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

	def test_a_pdf_becomes_my_receipt_and_is_read(self):
		with patch.object(frappe, "enqueue") as enqueue:
			result = self._hand_in()
		doc = frappe.get_doc(pr.DOCTYPE, result["receipt"])
		self.assertEqual((doc.employee, doc.uploaded_by), (self.me, ME))
		self.assertEqual(doc.title, "Invoice November")
		file = frappe.db.get_value(
			"File", {"attached_to_name": doc.name}, ["file_url", "is_private"], as_dict=True
		)
		self.assertEqual((doc.attachment, file.is_private), (file.file_url, 1))
		readings = [call for call in enqueue.call_args_list if call.kwargs.get("accounting_receipt_name") == doc.name]
		self.assertEqual(len(readings), 1)
		self.assertIn(doc.name, [row.name for row in pc.get_my_receipts()["receipts"]])

	def test_files_with_the_same_name_do_not_clash(self):
		# numbered, so that accounting can tell them apart
		titles = [self._hand_in(user=user)["title"] for user in (ME, OTHER, ME)]
		self.assertEqual(titles, ["Invoice November", "Invoice November (2)", "Invoice November (3)"])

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


class TestRevokeReceipt(ReceiptCase):
	"""Revoking, and the lock on a revoked receipt (phamos/phamos#2299)."""

	AI = "pr-ai@example.com"
	ACCOUNTANT = "pr-accounts@example.com"

	def setUp(self):
		super().setUp()
		_ensure_user(self.AI)
		_ensure_user(self.ACCOUNTANT)
		frappe.get_doc("User", self.ACCOUNTANT).add_roles("Accounts User", "Accounts Manager")
		frappe.set_user(ME)
		self.receipt = self._receipt("PR handed in", self.me).name
		self.extract = EXTRACT

	def _as(self, user, change):
		"""Change the receipt as someone else, then be the employee again."""
		frappe.set_user(user)
		doc = frappe.get_doc(pr.DOCTYPE, self.receipt)
		change(doc)
		frappe.set_user(ME)

	def _status(self):
		return frappe.db.get_value(pr.DOCTYPE, self.receipt, "status")

	def _assert_cannot_revoke(self):
		status = self._status()
		self.assertFalse(pc.get_my_receipt(self.receipt)["can_revoke"])
		with self.assertRaisesRegex(frappe.ValidationError, "already started"):
			pc.revoke_receipt(self.receipt)
		self.assertEqual(self._status(), status)

	def _version(self, owner):
		"""Frappe writes no Version in tests."""
		doc = frappe.get_doc({"doctype": "Version", "ref_doctype": pr.DOCTYPE, "docname": self.receipt, "data": "{}"})
		doc.insert(ignore_permissions=True)
		frappe.db.set_value("Version", doc.name, "owner", owner, update_modified=False)

	def test_not_after_accounting_changed_something_and_the_pdf_was_read_again(self):
		# the last change is mine, but accounting has been on it
		self._version(self.ACCOUNTANT)
		self._assert_cannot_revoke()

	def test_i_can_revoke_a_fresh_receipt(self):
		self.assertTrue(pc.get_my_receipt(self.receipt)["can_revoke"])
		detail = pc.revoke_receipt(self.receipt)
		self.assertEqual((detail["status"], detail["can_revoke"]), ("Revoked", False))

	def test_the_pdf_reading_is_not_accounting_starting(self):
		# it runs as the employee, whose hand-in queued it
		from phamos.phamos.doctype.accounting_receipt.data_extract import update_accounting_receipt_from_extracted

		self.assertTrue(update_accounting_receipt_from_extracted(self.receipt, {"sum": 12})["updated"])
		self._version(ME)
		self.assertEqual(pc.revoke_receipt(self.receipt)["status"], "Revoked")

	def test_a_late_pdf_reading_ends_quietly(self):
		pc.revoke_receipt(self.receipt)
		with patch.object(frappe, "log_error") as log:
			self.assertEqual(self.extract(self.receipt), {"ok": False, "reason": "revoked"})
		log.assert_not_called()

	def test_paid_and_sent_show_without_a_status(self):
		for field, status in (("sent_to_datev", "Sent to DATEV"), ("is_paid", "Paid")):
			frappe.db.set_value(pr.DOCTYPE, self.receipt, field, 1, update_modified=False)
			self.assertEqual(pc.get_my_receipt(self.receipt)["status"], status)
			self._assert_cannot_revoke()

	def test_comments_do_not_count(self):
		self._as(self.ACCOUNTANT, lambda doc: doc.add_comment("Comment", "Which project?"))
		self.assertTrue(pc.get_my_receipt(self.receipt)["can_revoke"])

	def test_not_after_accounting_changed_something(self):
		def change(doc):
			doc.note = "Project 7"
			doc.save(ignore_permissions=True)

		self._as(self.ACCOUNTANT, change)
		self._assert_cannot_revoke()

	def test_not_after_a_booking_that_leaves_no_version(self):
		self._as(self.ACCOUNTANT, lambda doc: doc.db_set("supplier_reference", "X"))
		self._assert_cannot_revoke()

	def test_not_once_a_record_is_linked_or_it_was_sent(self):
		for field, value in (("purchase_invoice", "PINV-TEST"), ("sent_to_datev", 1)):
			with self.subTest(field):
				frappe.db.set_value(pr.DOCTYPE, self.receipt, field, value, update_modified=False)
				self._assert_cannot_revoke()
				frappe.db.set_value(
					pr.DOCTYPE, self.receipt, field, None if value != 1 else 0, update_modified=False
				)

	def test_not_someone_elses_and_not_one_accounting_created(self):
		with self.assertRaises(frappe.PermissionError):
			pc.revoke_receipt(self.theirs.name)
		self.assertFalse(pc.get_my_receipt(self.mine.name)["can_revoke"])  # created by Administrator

	def test_a_revoked_receipt_is_locked_for_accounting(self):
		pc.revoke_receipt(self.receipt)

		def save(doc):
			doc.note = "late"
			doc.save(ignore_permissions=True)

		def reopen(doc):
			doc.status = "Inbox"
			doc.save(ignore_permissions=True)

		for change in (save, reopen, lambda doc: doc.db_set("purchase_invoice", "X")):
			with self.assertRaisesRegex(frappe.ValidationError, "revoked by the employee"):
				self._as(self.ACCOUNTANT, change)
		self.assertEqual(self._status(), "Revoked")

	def test_an_open_document_from_before_cannot_undo_it(self):
		"""A PDF reading or an open form holds the receipt as it was before."""
		held = frappe.get_doc(pr.DOCTYPE, self.receipt)
		pc.revoke_receipt(self.receipt)
		with self.assertRaisesRegex(frappe.ValidationError, "revoked by the employee"):
			held.db_set("supplier_reference", "late")
		self.assertEqual(self._status(), "Revoked")

	def test_it_is_not_sent_to_datev(self):
		from phamos.phamos.doctype.accounting_receipt.accounting_receipt import send_to_datev

		pc.revoke_receipt(self.receipt)
		frappe.set_user("Administrator")
		with patch("frappe.sendmail") as sendmail:
			result = send_to_datev(self.receipt)
		self.assertFalse(result["ok"])
		self.assertIn("revoked", result["message"])
		sendmail.assert_not_called()

	def test_accounting_cannot_set_the_status_itself(self):
		def revoke(doc):
			doc.status = "Revoked"
			doc.save(ignore_permissions=True)

		with self.assertRaisesRegex(frappe.ValidationError, "Only the employee"):
			self._as(self.ACCOUNTANT, revoke)

	def test_the_same_file_can_be_handed_in_again(self):
		from phamos.accounting.intake import find_duplicate

		content = blank_pdf()
		self._attach(self.mine, content=content)
		self.assertEqual(find_duplicate(content), self.mine.name)
		frappe.db.set_value(pr.DOCTYPE, self.mine.name, "status", "Revoked")
		self.assertIsNone(find_duplicate(content))

	def test_the_accounting_board_leaves_it_out(self):
		def names():
			frappe.set_user("Administrator")
			board = {row["name"] for row in accounting_spa.get_receipts()}
			frappe.set_user(ME)
			return board

		# older receipts on version-15 have no status at all
		frappe.db.set_value(pr.DOCTYPE, self.theirs.name, "status", None)
		self.assertLessEqual({self.receipt, self.theirs.name}, names())
		pc.revoke_receipt(self.receipt)
		self.assertNotIn(self.receipt, names())
		self.assertIn(self.theirs.name, names())


class TestReceiptAccess(ReceiptCase):
	"""Ways around the cockpit's own checks."""

	def setUp(self):
		super().setUp()
		frappe.set_user(ME)
		self.receipt = pr.hand_in("access.pdf", blank_pdf(), "")["receipt"]
		self.addCleanup(frappe.set_user, "Administrator")

	def test_the_employee_is_never_read_from_a_pdf(self):
		frappe.set_user("Administrator")
		mine = frappe.db.get_value(pr.DOCTYPE, self.receipt, "employee")
		theirs = pr._employee(OTHER)
		data_extract.update_accounting_receipt_from_extracted(
			self.receipt, {"employee": theirs, "Employee": theirs, "supplier_reference": "R-1"}
		)
		self.assertEqual(
			frappe.db.get_value(pr.DOCTYPE, self.receipt, ["employee", "supplier_reference"]), (mine, "R-1")
		)

	def test_accounting_sees_whose_receipt_it_is(self):
		frappe.set_user("Administrator")
		employee = frappe.db.get_value(pr.DOCTYPE, self.receipt, "employee")
		row = accounting_spa.get_receipt(self.receipt)
		self.assertEqual(row["employee"], employee)
		self.assertEqual(row["employee_name"], frappe.db.get_value("Employee", employee, "employee_name"))
		doc = self._receipt("PR nobody", None)
		self.assertIsNone(accounting_spa.get_receipt(doc.name)["employee_name"])

	def test_a_site_without_raven_can_correct_the_employee(self):
		frappe.set_user("Administrator")
		doc = frappe.get_doc(pr.DOCTYPE, self.receipt)
		former, doc.employee = doc.employee, pr._employee(OTHER)
		doc.save()
		with (
			patch.object(frappe, "get_installed_apps", return_value=["frappe", "erpnext", "phamos"]),
			patch.object(issue_chat, "find_channel", return_value=None) as find_channel,
		):
			issue_chat._remove_former_employee(doc, former)
		find_channel.assert_not_called()

	def test_desk_methods_need_permission_on_the_receipt(self):
		for user in (OTHER, ME):
			frappe.set_user(user)
			for call in (
				lambda: data_extract.apply_extracted_data(self.receipt, {"employee": pr._employee(OTHER)}),
				lambda: mistral_pdf.extract_from_pdf_for_review(self.receipt),
				lambda: mistral_pdf.extract_from_pdf_now(self.receipt),
				lambda: receipt_module.send_to_datev(self.receipt),
				lambda: receipt_module.get_datev_send_info(self.receipt),
			):
				self.assertRaises(frappe.PermissionError, call)

	def test_i_cannot_delete_or_publish_the_file(self):
		file = frappe.get_doc("File", {"attached_to_doctype": pr.DOCTYPE, "attached_to_name": self.receipt})
		for ptype in ("write", "delete"):
			self.assertFalse(file.has_permission(ptype))
		self.assertRaises(frappe.PermissionError, frappe.delete_doc, "File", file.name)
		self.assertTrue(pr.get_my_receipt(self.receipt)["file"])


@skipUnless("raven" in frappe.get_installed_apps(), "Raven is not installed")
class TestReceiptChat(ReceiptCase):
	"""One Raven chat per receipt, for the employee and accounting (phamos/phamos#2300)."""

	ACCOUNTANT = "pr-accounts@example.com"
	WORKSPACE = "pr-chat-test"
	SETTINGS = ("enable_issue_chat", "issue_chat_workspace")

	def setUp(self):
		super().setUp()
		_ensure_user(self.ACCOUNTANT)
		# version-15 lets only System Managers read receipts, unless the site has its own permissions
		frappe.get_doc("User", self.ACCOUNTANT).add_roles(
			"Accounts User", "Accounts Manager", "Raven User", "System Manager"
		)
		for user in (ME, OTHER):
			frappe.get_doc("User", user).add_roles("Raven User")
		if not frappe.db.exists("Raven Workspace", self.WORKSPACE):
			frappe.get_doc(
				{"doctype": "Raven Workspace", "workspace_name": self.WORKSPACE, "type": "Private"}
			).insert(ignore_permissions=True)
		before = {field: frappe.db.get_single_value("phamos Settings", field) for field in self.SETTINGS}
		self.addCleanup(self._chat_settings, before)
		self._chat_settings(dict(zip(self.SETTINGS, (1, self.WORKSPACE), strict=True)))
		frappe.set_user(ME)

	def _chat_settings(self, values):
		for field, value in values.items():
			frappe.db.set_single_value("phamos Settings", field, value)

	def _hand_in(self, comment):
		result = pr.hand_in("chat.pdf", blank_pdf(), comment)
		return frappe.get_doc(pr.DOCTYPE, result["receipt"])

	def _channel(self, doc):
		return issue_chat.find_channel(pr.DOCTYPE, doc.name)

	def _messages(self, doc, message_type="Text"):
		return frappe.get_all(
			"Raven Message",
			filters={"channel_id": self._channel(doc).name, "message_type": message_type},
			fields=["text", "owner", "link_doctype"],
			order_by="creation asc",
		)

	def test_my_comment_opens_the_chat_with_accounting(self):
		doc = self._hand_in("Two nights <b>& breakfast</b>")
		first = self._messages(doc)[0]
		self.assertEqual(first.owner, ME)
		self.assertIn("Two nights &lt;b&gt;&amp; breakfast&lt;/b&gt;", first.text)
		self.assertFalse(first.link_doctype)  # no card: the employee could not load it
		members = issue_chat.channel_member_users(self._channel(doc))
		self.assertIn(ME, members)
		self.assertIn(self.ACCOUNTANT, members)
		self.assertNotIn(OTHER, members)
		self.assertEqual(pc.get_my_receipt(doc.name)["comments"], [])  # not twice

	def test_no_comment_no_chat_until_someone_starts_it(self):
		doc = self._hand_in("")
		self.assertIsNone(self._channel(doc))
		frappe.set_user(self.ACCOUNTANT)
		self.assertTrue(accounting_spa.ensure_receipt_chat(doc.name)["is_member"])
		frappe.set_user(ME)
		self.assertTrue(pc.get_receipt_chat(doc.name)["is_member"])

	def test_someone_elses_chat_is_refused(self):
		for call in (pc.get_receipt_chat, pc.ensure_receipt_chat):
			with self.assertRaises(frappe.PermissionError):
				call(self.theirs.name)
		for call in (accounting_spa.get_receipt_chat, accounting_spa.ensure_receipt_chat):
			with self.assertRaises(frappe.PermissionError):
				call(self.mine.name)

	def test_nobody_else_can_be_added_to_the_chat(self):
		doc = self._hand_in("Hello")
		channel = self._channel(doc)
		with self.assertRaises(frappe.PermissionError):
			issue_chat._ensure_members(channel, [OTHER])

	def test_without_the_chat_the_comment_stays_a_comment(self):
		self._chat_settings({"enable_issue_chat": 0})
		doc = self._hand_in("Two nights")
		self.assertIsNone(self._channel(doc))
		self.assertEqual([c["text"] for c in pc.get_my_receipt(doc.name)["comments"]], ["Two nights"])

	def _own_channel(self, **values):
		channel = frappe.get_doc(
			{"doctype": "Raven Channel", "channel_name": "planted", "type": "Private", "workspace": self.WORKSPACE, **values}
		)
		channel.flags.do_not_add_member = True
		return channel

	def test_nobody_can_plant_the_chat_of_a_receipt(self):
		doc = self._hand_in("")
		link = {"linked_doctype": pr.DOCTYPE, "linked_document": doc.name}
		with self.assertRaises(frappe.PermissionError):
			self._own_channel(**link).insert(ignore_permissions=True)
		channel = self._own_channel().insert(ignore_permissions=True)
		channel.update(link)
		with self.assertRaises(frappe.PermissionError):
			channel.save(ignore_permissions=True)
		self.assertIsNone(self._channel(doc))

	def test_the_chat_cannot_be_opened_up(self):
		doc = self._hand_in("Hello")
		for change in ({"type": "Public"}, {"linked_document": None, "linked_doctype": None}):
			channel = frappe.get_doc("Raven Channel", self._channel(doc).name)
			channel.update(change)
			with self.assertRaises(frappe.PermissionError):
				channel.save(ignore_permissions=True)
		channel = frappe.get_doc("Raven Channel", self._channel(doc).name)
		channel.channel_description = "Still editable"
		channel.save(ignore_permissions=True)

	def test_a_corrected_employee_changes_who_is_in_the_chat(self):
		doc = self._hand_in("Hello")
		self.assertIn(ME, issue_chat.channel_member_users(self._channel(doc)))
		frappe.set_user("Administrator")
		doc.reload()
		doc.employee = pr._employee(OTHER)
		doc.save()
		self.assertNotIn(ME, issue_chat.channel_member_users(self._channel(doc)))

	def test_accounting_can_start_the_chat_when_the_employee_left(self):
		doc = self._hand_in("")
		with patch.object(pr, "_employee", return_value=None):
			self.assertNotIn(ME, issue_chat._receipt_users(doc))

	def test_a_comment_nobody_would_read_in_the_chat_stays_a_comment(self):
		with patch.object(issue_chat, "receipt_accountants", return_value=[]):
			doc = self._hand_in("Two nights")
		self.assertIsNone(self._channel(doc))
		self.assertEqual([c["text"] for c in pc.get_my_receipt(doc.name)["comments"]], ["Two nights"])

	def test_accounting_without_read_permission_is_left_out(self):
		doc = self._hand_in("")
		self.assertIn(self.ACCOUNTANT, issue_chat.receipt_accountants(doc))
		with patch.object(frappe, "has_permission", return_value=False):
			self.assertEqual(issue_chat.receipt_accountants(doc), [])

	def test_a_failing_chat_does_not_stop_the_hand_in(self):
		with patch.object(issue_chat, "_post_receipt_intro", side_effect=frappe.ValidationError("raven")):
			doc = self._hand_in("Two nights")
		self.assertIsNone(self._channel(doc))  # no half-made chat
		self.assertEqual([c["text"] for c in pc.get_my_receipt(doc.name)["comments"]], ["Two nights"])

	def test_revoking_says_so_and_archives_the_chat(self):
		doc = self._hand_in("Hello")
		pc.revoke_receipt(doc.name)
		self.assertTrue(self._channel(doc).is_archived)
		self.assertIn("revoked the receipt", self._messages(doc, "System")[-1].text)

	def test_a_finished_receipt_archives_the_chat(self):
		doc = self._hand_in("Hello")
		frappe.set_user(self.ACCOUNTANT)
		doc = frappe.get_doc(pr.DOCTYPE, doc.name)
		doc.status = "Paid"
		doc.save()
		self.assertTrue(self._channel(doc).is_archived)
