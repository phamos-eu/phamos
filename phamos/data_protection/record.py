# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The record of processing activities as a PDF (#2540), made of the approved processing activities.

A simple layout first. What an authority expects to see is for the data protection officer to say. The record
prints what the register holds and nothing else: names of doctypes, fields and systems, never a record of them.
A processing activity that is not approved is not in it, and the first page says how many are missing.
"""

import frappe
from frappe import _
from frappe.utils import cint, format_date, format_datetime, get_fullname, today
from frappe.utils.pdf import get_pdf

from phamos.data_protection.doctype.processing_activity.processing_activity import (
	APPROVED,
	field_labels,
	open_point_labels,
)
from phamos.data_protection.doctype.processing_activity.processing_activity import (
	DOCTYPE as ACTIVITY,
)


SYSTEM = "Data Protection System"
SETTINGS = "Data Protection Settings"
TEMPLATE = "phamos/data_protection/templates/record_of_processing.html"


def period_text(row):
	"""How long the data of a doctype is kept, in words. "open" while it is not decided."""
	if not (cint(row.retention_period) and row.retention_unit):
		return _("open")
	text = f"{cint(row.retention_period)} {_(row.retention_unit)}"
	if row.counted_from:
		start = _(row.counted_from)
		if row.counted_from_detail:
			start += f" ({row.counted_from_detail})"
		text += ", " + _("counted from: {0}").format(start)
	return text


def describe(doc):
	"""One processing activity as the record prints it."""
	systems = []
	for row in doc.systems:
		system = (
			frappe.db.get_value(
				SYSTEM, row.system, ["operator", "located_in", "location_details", "purpose"], as_dict=True
			)
			or frappe._dict()
		)
		systems.append(
			{
				"name": row.system,
				"operator": system.operator,
				"location": ", ".join(
					part for part in (_(system.located_in or ""), system.location_details) if part
				),
				"purpose": system.purpose,
				"what_it_gets": row.what_it_gets,
			}
		)
	return {
		"name": doc.name,
		"purpose": doc.purpose,
		"data_subjects": doc.data_subjects,
		"legal_basis": _(doc.legal_basis) if doc.legal_basis else "",
		"legal_basis_details": doc.legal_basis_details,
		"responsible": get_fullname(doc.responsible) if doc.responsible else "",
		"special_categories": doc.special_categories,
		"files_from_outside": doc.files_from_outside,
		"processed_for_customer": doc.processed_for_customer,
		"doctypes": [
			{
				"name": _(row.document_type),
				"fields": ", ".join(field_labels(row.document_type, (row.personal_fields or "").split("\n")))
				if row.personal_fields
				else "",
				"period": period_text(row),
				"at_the_end": _(row.at_the_end) if row.at_the_end else _("open"),
				"note": row.note,
			}
			for row in doc.doctypes
		],
		"systems": systems,
		"open_points": open_point_labels((doc.open_points or "").split("\n")) if doc.open_points else [],
		"approved_by": get_fullname(doc.approved_by) if doc.approved_by else "",
		"approved_on": format_datetime(doc.approved_on) if doc.approved_on else "",
	}


def context():
	"""What the template prints. Only processing activities the user may read, and of those only the approved ones."""
	names = frappe.get_list(ACTIVITY, filters={"status": APPROVED}, order_by="name asc", pluck="name")
	return {
		"activities": [describe(frappe.get_doc(ACTIVITY, name)) for name in names],
		"all_count": frappe.db.count(ACTIVITY),
		"controller": frappe.db.get_single_value(SETTINGS, "controller"),
		"officer": frappe.db.get_single_value(SETTINGS, "data_protection_officer"),
		"printed_on": format_date(today()),
		"printed_by": get_fullname(frappe.session.user),
	}


def html():
	return frappe.render_template(TEMPLATE, context())


@frappe.whitelist()
def download():
	"""The record of processing as a PDF, for everyone who may read the processing activities."""
	frappe.has_permission(ACTIVITY, "read", throw=True)
	frappe.local.response.filename = f"record-of-processing-{today()}.pdf"
	frappe.local.response.filecontent = get_pdf(html(), {"margin-top": "18mm", "margin-bottom": "18mm"})
	frappe.local.response.type = "pdf"
