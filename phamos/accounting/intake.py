# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Create Accounting Receipts from files employees hand in (#2298).

version-15 has only this part of develop's module; names and results are the same, so the rest
(uploads by accounting, e-mails) can follow without touching the callers.
"""

import re

import frappe
from erpnext import get_default_company
from frappe.core.doctype.file.utils import get_content_hash
from frappe.utils import cstr
from frappe.utils.file_manager import save_file

DOCTYPE = "Accounting Receipt"
PDF_MAGIC = b"%PDF"


class IntakeError(frappe.ValidationError):
	pass


def create_receipt_for(employee, title, pdf_name, pdf_content, supplier=None):
	"""One receipt an employee hands in (#2298). Returns {"receipt", "title"}, or
	{"duplicate_of", "title"} when a receipt already holds this file.

	Employees have no permission on Accounting Receipt, so the insert ignores permissions: the
	caller has checked that `employee` is the session user's own Employee.
	"""
	return _receipt_with_pdf(
		title,
		pdf_name,
		pdf_content,
		frappe.session.user,
		allow_duplicate=False,
		values={"employee": employee, "supplier": supplier},
		ignore_permissions=True,
	)


def _receipt_with_pdf(
	title, pdf_name, pdf_content, uploaded_by, allow_duplicate, values=None, ignore_permissions=False
):
	duplicate_of = None if allow_duplicate else find_duplicate(pdf_content)
	if duplicate_of:
		return {"title": title, "duplicate_of": duplicate_of}

	company = get_default_company()
	currency = (company and frappe.get_cached_value("Company", company, "default_currency")) or "EUR"
	receipt = frappe.get_doc(
		{
			"doctype": DOCTYPE,
			"title": _free_title(title),
			"company": company,
			"currency": currency,
			"conversion_rate": 1,
			"receipt_attached": "Yes",
			"uploaded_by": uploaded_by,
			**(values or {}),
		}
	)
	receipt.insert(ignore_permissions=ignore_permissions)
	file = save_file(_safe_filename(pdf_name, ".pdf"), pdf_content, DOCTYPE, receipt.name, is_private=1)
	# Frappe lets a File's owner delete it or make it public at any time, and an employee's receipt
	# must stay as it was handed in (#2298).
	file.db_set("owner", "Administrator", update_modified=False)

	from phamos.phamos.doctype.accounting_receipt.accounting_receipt import _sync_attachment_field

	_sync_attachment_field(receipt.name)  # sets the attachment and queues the AI reading
	return {"title": receipt.title, "receipt": receipt.name}


def _free_title(title):
	"""The title, numbered when it is taken: on version-15 `title` is unique, and many people call
	their file "invoice.pdf"."""
	free, number = title[:140], 1
	while frappe.db.exists(DOCTYPE, {"title": free}):
		number += 1
		suffix = f" ({number})"
		free = title[: 140 - len(suffix)] + suffix
	return free


def find_duplicate(content):
	"""Receipt (not cancelled or revoked) that already holds a file with exactly this content."""
	rows = frappe.get_all(
		"File",
		filters={"content_hash": get_content_hash(content), "attached_to_doctype": DOCTYPE},
		pluck="attached_to_name",
	)
	for name in rows:
		# most receipts have no status on version-15; a File can outlive its receipt
		if frappe.db.exists(DOCTYPE, name) and frappe.db.get_value(DOCTYPE, name, "status") not in (
			"Cancelled",
			"Revoked",
		):
			return name
	return None


def _safe_filename(name, extension=""):
	base = re.sub(r"[^\w.\- ]+", "_", cstr(name)).strip(" ._") or "receipt"
	base = base[:120]
	if extension and not base.lower().endswith(extension):
		base += extension
	return base
