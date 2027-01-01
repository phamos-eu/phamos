# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data Protection Category (#2536): one kind of personal data in the data protection register.

It says what the data is for, whose data it is, and in which doctypes and fields it is stored, with the period
each is kept. It also names the systems where the data lives and who receives it (#2537). The register only
writes this down: nothing here reads, changes or deletes records of the doctypes it names.

The module must be able to move into an app of its own, so it links to nothing that only this app has.
"""

import frappe
from frappe import _
from frappe.model import no_value_fields, table_fields
from frappe.model.document import Document


DOCTYPE = "Data Protection Category"


class DataProtectionCategory(Document):
	def onload(self):
		# The stored summary carries the labels as the doctype defines them; the form shows the user's language.
		for row in self.doctypes:
			row.personal_fields_display = ", ".join(
				field_labels(row.document_type, _names(row.personal_fields))
			)

	def validate(self):
		self.validate_doctypes()
		self.validate_systems()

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

	Custom fields are included. Layout fields (sections, buttons, HTML) are left out."""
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
						}
					)
		elif df.fieldtype not in no_value_fields:
			options.append({"value": df.fieldname, "label": label(df.label or df.fieldname), "group": ""})
	return options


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
