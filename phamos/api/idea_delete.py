# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Delete an Idea (ISS-002242): only its creator may do it, and the delete is permanent.

The creator may not have delete rights on the Idea doctype, so access is checked here first and
the record is then removed with `ignore_permissions`, the same way `issue_chat` does it.
"""

import frappe
from frappe import _

IDEA = "Idea"


def _link_fields():
	"""(doctype, fieldname) pairs of every Link field that points to Idea, standard or custom.

	Child tables and single doctypes are left out: a child table goes away with its parent.
	"""
	rows = frappe.get_all(
		"DocField", filters={"fieldtype": "Link", "options": IDEA}, fields=["parent", "fieldname"]
	)
	rows += frappe.get_all(
		"Custom Field", filters={"fieldtype": "Link", "options": IDEA}, fields=["dt as parent", "fieldname"]
	)

	found = []
	for row in rows:
		pair = (row.parent, row.fieldname)
		if row.parent == IDEA or pair in found:
			continue
		kind = frappe.db.get_value("DocType", row.parent, ["istable", "issingle"])
		if not kind or kind[0] or kind[1]:
			continue
		if not frappe.db.table_exists(row.parent):
			continue
		found.append(pair)
	return found


def _delete_linked(name):
	"""Remove the records that link to the idea (votes and the like), or Frappe refuses the delete."""
	for doctype, fieldname in _link_fields():
		for linked in frappe.get_all(doctype, filters={fieldname: name}, pluck="name"):
			frappe.delete_doc(doctype, linked, ignore_permissions=True, force=True)


@frappe.whitelist()
def delete_idea(name):
	"""Delete the Idea `name` for good. Only the user who created it may do this."""
	if not name or not isinstance(name, str):
		frappe.throw(_("Idea is required."), frappe.ValidationError)

	doc = frappe.get_doc(IDEA, name)
	if doc.owner != frappe.session.user:
		frappe.throw(_("Only the creator of an idea can delete it."), frappe.PermissionError)

	_delete_linked(name)
	frappe.delete_doc(IDEA, name, ignore_permissions=True)
	return name
