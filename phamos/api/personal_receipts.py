# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""My Accounting Receipts in the Personal Cockpit (phamos/phamos#2295, #2297).

The Employee role has no permission on Accounting Receipt. Employees see their own receipts
through this module: it resolves the session user's active Employee on the server and never takes
an employee from the browser. A receipt is mine when its `employee` is me. `uploaded_by` does not
count: on e-mailed receipts it is the sender address, which anyone can forge.
"""

import html
import mimetypes
import os

import frappe
from frappe import _
from frappe.utils import cint, cstr, escape_html, strip_html

from phamos.accounting.intake import IntakeError, create_receipt_for
from phamos.accounting.receipt_pdf import as_receipt_pdf
from phamos.api import issue_chat
from phamos.cockpits.settings import COCKPIT_SETTINGS
from phamos.cockpits.workdays import _employee
from phamos.phamos.doctype.accounting_receipt.accounting_receipt import REVOKED, ai_users


DOCTYPE = "Accounting Receipt"
SWITCH = "personal_accounting_receipts"
DEFAULT_STATUS = "Inbox"
LIST_LIMIT = 500
LIST_FIELDS = (
	"name",
	"title",
	"creation",
	"posting_date",
	"status",
	"receipt_type",
	"supplier_name",
	"sum",
	"currency",
	"is_paid",
	"sent_to_datev",
)
LAYOUT_FIELDTYPES = ("Section Break", "Column Break", "Tab Break", "HTML", "Button", "Heading", "Fold")
# Shown elsewhere on the page, or needed only by the form. `employee` is always the reader.
OWN_PLACE_FIELDS = (
	"title",
	"status",
	"cancel_reason",
	"employee",
	"receipt_attached",
	"attachment",
	"pdf_attachment_choice",
)
MAX_COMMENT = 2000
LINKED_RECORDS = ("purchase_invoice", "payment_request", "payment_entry", "expense_claim", "journal_entry")
# Types a browser may show inside the cockpit. Anything else is offered as a download.
INLINE_TYPES = ("application/pdf", "image/jpeg", "image/png")


def is_enabled():
	return bool(cint(frappe.db.get_single_value(COCKPIT_SETTINGS, SWITCH)))


def _status(row):
	"""The status as accounting sees it. On version-15 paying and sending to DATEV mostly set only
	their checkbox, so those count before a status from the board (develop writes the status)."""
	status = row.get("status") or DEFAULT_STATUS
	if status == REVOKED:
		return status
	if row.get("is_paid"):
		return "Paid"
	if row.get("sent_to_datev") and status != "Paid":
		return "Sent to DATEV"
	return status


def _my_employee():
	return _employee(frappe.session.user)


def _my_receipt(name):
	"""The receipt, if the page is switched on and the receipt is mine. A receipt that does not
	exist gives the same answer as someone else's, so names cannot be tried out."""
	employee = is_enabled() and _my_employee()
	if not employee or frappe.db.get_value(DOCTYPE, cstr(name), "employee") != employee:
		frappe.throw(_("This receipt is not available to you."), frappe.PermissionError)
	return frappe.get_doc(DOCTYPE, cstr(name))


def can_read_receipt(name, user=None):
	"""Whether the user may read the receipt: by role (accounting), or because it is theirs."""
	user = user or frappe.session.user
	if frappe.has_permission(DOCTYPE, "read", doc=name, user=user):
		return True
	employee = is_enabled() and _employee(user)
	return bool(employee) and frappe.db.get_value(DOCTYPE, name, "employee") == employee


def get_my_receipts():
	"""{"enabled", "has_employee", "receipts"}. Never raises for a missing switch or Employee:
	the sidebar asks this for everyone."""
	enabled = is_enabled()
	employee = _my_employee() if enabled else None
	receipts = []
	if employee:
		# ignores permissions on purpose: the filter on the user's own Employee is the access check
		receipts = frappe.get_all(
			DOCTYPE,
			filters={"employee": employee},
			fields=list(LIST_FIELDS),
			order_by="creation desc",
			limit=LIST_LIMIT,
		)
		for row in receipts:
			row.status = _status(row)
	return {"enabled": enabled, "has_employee": bool(employee), "receipts": receipts}


def get_my_receipt(name):
	doc = _my_receipt(name)
	return {
		**{field: doc.get(field) for field in LIST_FIELDS},
		"status": _status(doc),
		"cancel_reason": doc.get("cancel_reason"),
		"file": _file_info(doc),
		"fields": _filled_fields(doc),
		"items": _items(doc),
		"comments": _my_comments(doc),
		"can_revoke": _can_revoke(doc),
	}


def _filled_fields(doc):
	"""Every filled field accounting sees on the form, in form order (PM, 2026-12-04)."""
	rows = []
	for df in doc.meta.fields:
		if df.hidden or df.fieldtype in LAYOUT_FIELDTYPES + frappe.model.table_fields:
			continue
		value = doc.get(df.fieldname)
		if df.fieldname in OWN_PLACE_FIELDS or value in (None, "", 0, 0.0):
			continue
		if df.fieldtype == "Text Editor":
			value = strip_html(cstr(value)).strip()
			if not value:
				continue
		rows.append(
			{"fieldname": df.fieldname, "label": _(df.label), "fieldtype": df.fieldtype, "value": value}
		)
	return rows


def _items(doc):
	fields = ("item_name", "qty", "rate", "amount", "tax_rate", "expense_account")
	return [{field: row.get(field) for field in fields} for row in doc.get("items") or []]


def _my_comments(doc):
	"""What I wrote on the receipt when handing it in, oldest first, as plain text."""
	rows = frappe.get_all(
		"Comment",
		filters={
			"reference_doctype": DOCTYPE,
			"reference_name": doc.name,
			"comment_type": "Comment",
			"owner": frappe.session.user,
		},
		fields=["content", "creation"],
		order_by="creation asc",
	)
	return [
		{"text": html.unescape(strip_html(row.content.replace("<br>", "\n"))), "creation": row.creation}
		for row in rows
	]


def hand_in(filename, content, comment=None):
	"""Hand one file in to accounting: {"receipt", "title"}, or {"duplicate_of", "title"} when
	accounting already has this file (`duplicate_of` is None unless that receipt is mine).

	Supplier comes from my Employee and only if set there; what the receipt is, accounting
	decides (PM, 2026-12-04).
	"""
	employee = is_enabled() and _my_employee()
	if not employee:
		frappe.throw(_("You cannot hand in receipts here."), frappe.PermissionError)
	comment = cstr(comment).strip()
	if len(comment) > MAX_COMMENT:
		frappe.throw(_("The comment is longer than {0} characters.").format(MAX_COMMENT))

	title = os.path.splitext(os.path.basename(cstr(filename).strip()))[0] or _("Receipt")
	try:
		result = create_receipt_for(
			employee,
			title,
			title,
			as_receipt_pdf(content),
			supplier=frappe.db.get_value("Employee", employee, "custom_supplier"),
		)
	except IntakeError as e:
		frappe.throw(str(e))

	if duplicate := result.get("duplicate_of"):
		if frappe.db.get_value(DOCTYPE, duplicate, "employee") != employee:
			result["duplicate_of"] = None
	elif comment:
		_post_comment(frappe.get_doc(DOCTYPE, result["receipt"]), comment)
	return result


def _post_comment(doc, comment):
	"""The comment opens the receipt's Raven chat (#2300). Without Raven, without anyone from accounting
	to read it there, or when the chat fails, it stays a Comment on the receipt: handing in never
	fails because of the chat, and no comment ends where nobody reads it."""
	me = frappe.session.user
	if (
		issue_chat.is_enabled()
		and issue_chat._raven_user(me)
		and any(user != me for user in issue_chat.receipt_accountants(doc))
	):
		frappe.db.savepoint("receipt_chat")
		try:
			issue_chat.ensure_chat(doc, intro=comment)
			return
		except Exception:
			frappe.db.rollback(save_point="receipt_chat")
			frappe.clear_messages()  # the receipt is handed in; the browser must not show an error
			frappe.log_error(title=f"Record chat: could not start the chat of {doc.name}")
	doc.add_comment("Comment", "<p>{0}</p>".format(escape_html(comment).replace("\n", "<br>")))


def get_chat(name):
	return issue_chat.get_chat(_my_receipt(name))


def ensure_chat(name):
	return issue_chat.ensure_chat(_my_receipt(name))


def _can_revoke(doc):
	"""I handed it in and accounting has not started on it. The AI does not count as accounting
	(PM, 2026-12-04), nor do comments and chat messages."""
	if doc.owner != frappe.session.user or _status(doc) not in (DEFAULT_STATUS, "Needs Decision"):
		return False
	if any(doc.get(field) for field in LINKED_RECORDS):
		return False
	ai = ai_users()
	# a booking writes without a Version, but it leaves its user as the last one to change the receipt
	if doc.modified_by not in {doc.owner, *ai}:
		return False
	# the employee too: the PDF reading after a hand-in runs, and saves, as them
	return not frappe.db.exists(
		"Version", {"ref_doctype": DOCTYPE, "docname": doc.name, "owner": ("not in", [doc.owner, *ai])}
	)


def revoke(name):
	"""Take one of my receipts back. It is then locked for accounting too (PM, 2026-12-04)."""
	_my_receipt(name)
	try:
		# Accounting and the AI lock the row while they save (throw_if_revoked), so whoever comes
		# second sees what the first did. Not waiting: an AI run can hold the row for a minute.
		frappe.db.get_value(DOCTYPE, name, "name", for_update=True, wait=False)
	except (frappe.QueryTimeoutError, frappe.QueryDeadlockError):
		frappe.throw(_("The receipt is being read right now. Please try again in a minute."))
	doc = frappe.get_doc(DOCTYPE, name, for_update=True)
	if not _can_revoke(doc):
		frappe.throw(_("Accounting has already started on this receipt. Please ask them to stop it."))
	# Not doc.save(): that would teach the account library from the AI's proposals as if a person had confirmed them.
	frappe.db.set_value(DOCTYPE, name, "status", REVOKED)
	doc.add_comment("Info", _("revoked this receipt"))
	issue_chat.on_receipt_revoked(name)
	return get_my_receipt(name)


def _receipt_file(doc):
	"""The File behind the receipt's attachment, or its oldest PDF. Only files attached to this
	receipt: the attachment field is plain text and could name any private file."""
	filters = {"attached_to_doctype": DOCTYPE, "attached_to_name": doc.name}
	for extra in ({"file_url": doc.attachment} if doc.attachment else None, {"file_url": ("like", "%.pdf")}):
		if extra and (
			name := frappe.db.get_value("File", {**filters, **extra}, "name", order_by="creation asc")
		):
			return frappe.get_doc("File", name)
	return None


def _content_type(file):
	guessed = mimetypes.guess_type(cstr(file.file_name or file.file_url))[0]
	return guessed if guessed in INLINE_TYPES else None


def _file_info(doc):
	file = _receipt_file(doc)
	if not file:
		return None
	return {"file_name": file.file_name, "content_type": _content_type(file)}


def get_my_receipt_file(name):
	"""Send the file. Accounting files most receipts, so the employee does not own the File and
	Frappe's own /private/files link would refuse them."""
	file = _receipt_file(_my_receipt(name))
	if not file or not os.path.exists(file.get_full_path()):
		frappe.throw(_("This receipt has no file."), frappe.DoesNotExistError)
	content = file.get_content()
	content_type = _content_type(file)
	frappe.local.response.update(
		{
			"type": "download",
			"filename": file.file_name,
			"filecontent": content.encode() if isinstance(content, str) else content,
			"content_type": content_type or "application/octet-stream",
			"display_content_as": "inline" if content_type else "attachment",
		}
	)
