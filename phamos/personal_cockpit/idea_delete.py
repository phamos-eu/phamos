# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Delete an Idea from the Personal Cockpit: only its owner may do it.

The owner may not have the Delete role on the Idea doctype, so the owner is checked first.
The delete itself is `frappe.delete_doc`, which runs the existing Idea clean-up of votes,
writing sessions and the "came from" link on child ideas. That clean-up is not written again here.
"""

import frappe
from frappe import _

IDEA = "Idea"


@frappe.whitelist(methods=["POST"])
def delete_idea(name):
	"""Delete the Idea `name` for good. Only the user who owns it may do this."""
	if not name or not isinstance(name, str):
		frappe.throw(_("Idea is required."), frappe.ValidationError)

	doc = frappe.get_doc(IDEA, name)
	if doc.owner != frappe.session.user:
		frappe.throw(_("Could not delete the idea"), frappe.PermissionError)

	# The owner check above is the permission check, so the delete skips the role check.
	frappe.delete_doc(IDEA, name, ignore_permissions=True)
	return {"deleted": name}
