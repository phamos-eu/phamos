# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Delete an Idea from the Personal Cockpit. Only the owner of the idea may do it.

The votes, writing sessions and the "came from" link on child ideas are cleaned up by the
existing delete of the Idea. That clean-up is not written a second time here.
"""

import frappe
from frappe import _

IDEA = "Idea"


@frappe.whitelist(methods=["POST"])
def delete_idea(name):
	"""Delete the Idea `name` for good. Only the owner of the idea may do this."""
	if not name or not isinstance(name, str):
		frappe.throw(_("Idea is required."), frappe.ValidationError)

	doc = frappe.get_doc(IDEA, name)
	if doc.owner != frappe.session.user:
		frappe.throw(_("Could not delete the idea"), frappe.PermissionError)

	# The owner check is done, so the owner needs no separate Delete role on the doctype.
	frappe.delete_doc(IDEA, name, ignore_permissions=True)
	return {"deleted": name}
