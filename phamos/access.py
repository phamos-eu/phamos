# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Access checks shared by whitelisted functions of several modules (#2522)."""

import frappe
from frappe import _


def only_for_desk_users():
	"""Refuse website accounts and visitors. For functions that staff of every role may use and that
	read with frappe.get_all or the query builder, which check no permission. Where a DocType fits,
	use its permission instead."""
	if frappe.session.user == "Administrator":
		return
	if frappe.get_cached_value("User", frappe.session.user, "user_type") != "System User":
		frappe.throw(_("Not permitted"), frappe.PermissionError)
