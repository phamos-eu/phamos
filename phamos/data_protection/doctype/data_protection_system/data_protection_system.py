# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data Protection System (#2537): a system where personal data lives, or someone who receives it.

Kinds of data name their systems. A system lists them back, so that one look answers which personal data is
reachable there. That is the question an incident asks first.

Only names are kept: what the system is, who runs it and where. No passwords, keys or other credentials.
"""

import frappe
from frappe.model.document import Document


DOCTYPE = "Data Protection System"
CATEGORY = "Data Protection Category"


class DataProtectionSystem(Document):
	pass


def kinds_of_data(system):
	"""The kinds of data that name `system`, in the order of their names.

	Each comes with its marks, what the system gets of it and the doctypes it is stored in. Kinds of data the
	user may not read are left out."""
	what_it_gets = {
		row.parent: row.what_it_gets
		for row in frappe.get_all(
			"Data Protection Category System",
			filters={"system": system, "parenttype": CATEGORY, "parentfield": "systems"},
			fields=["parent", "what_it_gets"],
		)
	}
	if not what_it_gets:
		return []

	kinds = frappe.get_list(
		CATEGORY,
		filters={"name": ["in", list(what_it_gets)]},
		fields=["name", "special_categories", "files_from_outside", "processed_for_customer"],
		order_by="name asc",
	)
	if not kinds:
		return []

	doctypes = {}
	for row in frappe.get_all(
		"Data Protection Category DocType",
		filters={
			"parent": ["in", [kind.name for kind in kinds]],
			"parenttype": CATEGORY,
			"parentfield": "doctypes",
		},
		fields=["parent", "document_type"],
		order_by="parent asc, idx asc",
	):
		doctypes.setdefault(row.parent, []).append(row.document_type)

	for kind in kinds:
		kind.what_it_gets = what_it_gets[kind.name]
		kind.doctypes = doctypes.get(kind.name, [])
	return kinds


@frappe.whitelist()
def get_kinds_of_data(system: str):
	"""The kinds of data behind a system, for its form: names and marks only, never records."""
	frappe.has_permission(DOCTYPE, "read", doc=system, throw=True)
	return kinds_of_data(system)
