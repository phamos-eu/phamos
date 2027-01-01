# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Processing Activity (#2536): one processing activity in the data protection register.

It says what the data is for, whose data it is, and in which doctypes and fields it is stored, with the period
each is kept. It also names the systems where the data lives and who receives it (#2537). The register only
writes this down: nothing here reads, changes or deletes records of the doctypes it names.

The scan results of its doctypes follow it (#2538): a doctype that a processing activity names counts as assigned.

What a processing activity still lacks is stored with it as its open points (#2539): purpose, legal basis, periods,
systems. Nothing is decided by that: it only shows where a person still has to decide.

The data protection officer approves a processing activity (#2540). Saving never approves, and a later change to what a
processing activity says takes the approval back. The record of processing is made of the approved ones.

The module must be able to move into an app of its own, so it links to nothing that only this app has.
"""

import frappe
from frappe import _
from frappe.model import no_value_fields, table_fields
from frappe.model.document import Document
from frappe.utils import cint, cstr, now_datetime

from phamos.data_protection import scan


DOCTYPE = "Processing Activity"
TO_CHECK = "To Check"
APPROVED = "Approved"
OFFICER = "Data Protection Officer"

# What a processing activity says. A change to any of it takes an approval back.
CONTENT_FIELDS = (
	"activity_name",
	"responsible",
	"special_categories",
	"files_from_outside",
	"processed_for_customer",
	"purpose",
	"data_subjects",
	"legal_basis",
	"legal_basis_details",
)
CONTENT_ROWS = {
	"doctypes": (
		"document_type",
		"personal_fields",
		"retention_period",
		"retention_unit",
		"counted_from",
		"counted_from_detail",
		"at_the_end",
		"note",
	),
	"systems": ("system", "what_it_gets"),
}


class ProcessingActivity(Document):
	def onload(self):
		# The stored summary carries the labels as the doctype defines them; the form shows the user's language.
		for row in self.doctypes:
			row.personal_fields_display = ", ".join(
				field_labels(row.document_type, _names(row.personal_fields))
			)

	def validate(self):
		self.validate_doctypes()
		self.validate_systems()
		self.set_open_points()
		self.keep_or_take_back_approval()

	def keep_or_take_back_approval(self):
		"""Nobody approves by saving, whatever the request says: only `approve` does. And a change to what an
		approved processing activity says takes the approval back."""
		if self.flags.approval:
			return
		before = None if self.is_new() else self.get_doc_before_save()
		if before and before.status == APPROVED:
			if content(before) == content(self):
				self.status, self.approved_by, self.approved_on = (
					APPROVED,
					before.approved_by,
					before.approved_on,
				)
				return
			frappe.msgprint(
				_("This processing activity was approved. Your change sets it back to {0}.").format(
					frappe.bold(_(TO_CHECK))
				),
				alert=True,
			)
		self.status, self.approved_by, self.approved_on = TO_CHECK, None, None

	def after_rename(self, old, new, merge=False):
		# The name is part of what was approved.
		take_back([new], _("It was renamed from {0}.").format(old))

	def set_open_points(self):
		points = open_points(self)
		self.open_points = "\n".join(points)
		self.open_count = len(points)

	def on_update(self):
		before = self.get_doc_before_save()
		scan.sync_status(
			[row.document_type for row in self.doctypes]
			+ [row.document_type for row in (before.doctypes if before else [])]
		)

	def after_delete(self):
		scan.sync_status([row.document_type for row in self.doctypes])

	def validate_systems(self):
		seen = set()
		for row in self.systems:
			if row.system in seen:
				frappe.throw(
					_("Row {0}: {1} is already in this list.").format(row.idx, frappe.bold(row.system))
				)
			seen.add(row.system)

	def validate_doctypes(self):
		seen = set()
		for row in self.doctypes:
			if row.document_type in seen:
				frappe.throw(
					_("Row {0}: {1} is already in this list.").format(row.idx, frappe.bold(row.document_type))
				)
			seen.add(row.document_type)

			names = _names(row.personal_fields)
			known = {option["value"] for option in field_options(row.document_type)}
			for name in names:
				if name not in known:
					frappe.throw(
						_("Row {0}: {1} has no field {2} that can hold data.").format(
							row.idx, frappe.bold(row.document_type), frappe.bold(name)
						)
					)
			row.personal_fields = "\n".join(names)
			row.personal_fields_display = ", ".join(field_labels(row.document_type, names, translate=False))

			if row.retention_period and not row.retention_unit:
				frappe.throw(_("Row {0}: choose a unit for the period.").format(row.idx))


def open_points(doc):
	"""What a processing activity still lacks, as keys that the form and the overview turn into words.

	``periods:2/3`` means: for 2 of its 3 doctypes the period or what happens at the end is not set."""
	points = []
	if not (doc.purpose or "").strip():
		points.append("purpose")
	if not doc.legal_basis:
		points.append("legal_basis")
	if not doc.doctypes:
		points.append("doctypes")
	else:
		open_rows = sum(
			1
			for row in doc.doctypes
			if not (cint(row.retention_period) and row.retention_unit and row.at_the_end)
		)
		if open_rows:
			points.append(f"periods:{open_rows}/{len(doc.doctypes)}")
	if not doc.systems:
		points.append("systems")
	return points


def open_point_labels(points):
	"""The open points in words, for the overview and the record. The form has the same words."""
	words = {
		"purpose": _("the purpose"),
		"legal_basis": _("the legal basis"),
		"doctypes": _("the doctypes"),
		"systems": _("the systems and receivers"),
	}
	labels = []
	for point in points:
		key, _sep, detail = point.partition(":")
		if key == "periods":
			open_rows, _sep, all_rows = detail.partition("/")
			labels.append(
				_("the period or what happens at the end for {0} of {1} doctypes").format(open_rows, all_rows)
			)
		else:
			labels.append(words.get(key, key))
	return labels


def content(doc):
	"""Everything a processing activity says, as plain text, to see whether a save changed any of it."""
	return (
		[cstr(doc.get(fieldname) or "") for fieldname in CONTENT_FIELDS],
		{
			table: [[cstr(row.get(fieldname) or "") for fieldname in fieldnames] for row in doc.get(table)]
			for table, fieldnames in CONTENT_ROWS.items()
		},
	)


def take_back(names, reason):
	"""Set approved processing activities back to "To Check" because something they rest on changed, and say why.

	For a rename and for a change to a system they name: the person was allowed to make that change, and it
	writes the three approval fields only. The note in the timeline keeps the reason."""
	for name in names:
		if frappe.db.get_value(DOCTYPE, name, "status") != APPROVED:
			continue
		frappe.db.set_value(DOCTYPE, name, {"status": TO_CHECK, "approved_by": None, "approved_on": None})
		frappe.get_doc(DOCTYPE, name).add_comment("Info", _("Back to {0}: {1}").format(_(TO_CHECK), reason))


@frappe.whitelist(methods=["POST"])
def approve(processing_activity: str, modified: str | None = None):
	"""The data protection officer approves a processing activity as it stands now.

	`modified` is when the version the officer is looking at was saved. If somebody changed the processing activity
	after that, the approval is refused: nobody approves what they have not seen."""
	return _set_approval(processing_activity, approved=True, modified=modified)


@frappe.whitelist(methods=["POST"])
def take_back_approval(processing_activity: str, modified: str | None = None):
	"""The data protection officer takes an approval back. `modified` is accepted and not needed."""
	return _set_approval(processing_activity, approved=False)


def _set_approval(processing_activity, approved, modified=None):
	if OFFICER not in frappe.get_roles():
		frappe.throw(
			_("Only the data protection officer approves a processing activity."), frappe.PermissionError
		)
	doc = frappe.get_doc(DOCTYPE, processing_activity)
	doc.check_permission("read")
	if approved and modified and cstr(doc.modified) != cstr(modified):
		frappe.throw(_("This processing activity was changed in the meantime. Reload it and check it again."))
	doc.flags.approval = True
	if approved:
		doc.status, doc.approved_by, doc.approved_on = APPROVED, frappe.session.user, now_datetime()
	else:
		doc.status, doc.approved_by, doc.approved_on = TO_CHECK, None, None
	# The officer reads the register and does not write it. This changes the three approval fields only, and
	# the save records who did it in the history of the processing activity.
	doc.save(ignore_permissions=True)
	return doc.status


def _names(text):
	"""The field names of a row, in their order and each only once."""
	names = []
	for name in (text or "").replace(",", "\n").split("\n"):
		name = name.strip()
		if name and name not in names:
			names.append(name)
	return names


def field_options(document_type, translate=False):
	"""The fields of `document_type` that can hold data, then those of its child tables as ``table.field``.

	Custom fields are included. Layout fields (sections, buttons, HTML) are left out. A link field also says
	which doctype it points at."""
	if not document_type or not frappe.db.exists("DocType", document_type):
		return []
	label = _ if translate else (lambda text: text)
	options = []
	for df in frappe.get_meta(document_type).fields:
		if df.fieldtype in table_fields:
			if not df.options or not frappe.db.exists("DocType", df.options):
				continue
			for child_df in frappe.get_meta(df.options).fields:
				if child_df.fieldtype not in no_value_fields:
					options.append(
						{
							"value": f"{df.fieldname}.{child_df.fieldname}",
							"label": label(child_df.label or child_df.fieldname),
							"group": label(df.label or df.fieldname),
							"target": _target(child_df),
						}
					)
		elif df.fieldtype not in no_value_fields:
			options.append(
				{
					"value": df.fieldname,
					"label": label(df.label or df.fieldname),
					"group": "",
					"target": _target(df),
				}
			)
	return options


def _target(df):
	"""The doctype a link field points at."""
	return (df.options or "") if df.fieldtype == "Link" else ""


def field_labels(document_type, names, translate=True):
	"""The labels of `names`, a child table's field as "Table: Field". A name the doctype no longer has stays as it is."""
	by_name = {option["value"]: option for option in field_options(document_type, translate=translate)}
	labels = []
	for name in names:
		option = by_name.get(name)
		if not option:
			labels.append(name)
		elif option["group"]:
			labels.append(f"{option['group']}: {option['label']}")
		else:
			labels.append(option["label"])
	return labels


@frappe.whitelist()
def get_field_options(document_type: str):
	"""The fields to tick for a doctype in the register: names and labels only, never records.

	Asked for by the form, so that people who keep the register need no rights on the doctypes they describe."""
	frappe.has_permission(DOCTYPE, "read", throw=True)
	return field_options(document_type, translate=True)
