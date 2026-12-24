# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Someone asks to see a colleague's calendar (#2480). Logic lives in phamos.api.calendar_access."""

import frappe
from frappe.model.document import Document


class CalendarAccessRequest(Document):
	pass


# Only the two people of a request read it, System Managers included: the reason is private.
# Administrator keeps access for support and data requests, like in phamos.cockpits.permissions.


def get_permission_query_conditions(user=None):
	from phamos.api.calendar_access import calendars_decided_by

	user = user or frappe.session.user
	if user == "Administrator":
		return ""
	table = "`tabCalendar Access Request`"
	conditions = [f"{table}.`requested_by` = {frappe.db.escape(user)}"]
	calendars = ", ".join(frappe.db.escape(calendar) for calendar in calendars_decided_by(user))
	if calendars:
		conditions.append(f"{table}.`calendar` in ({calendars})")
	return f"({' or '.join(conditions)})"


def has_permission(doc, ptype=None, user=None):
	from phamos.api.calendar_access import calendars_decided_by

	user = user or frappe.session.user
	return user == "Administrator" or doc.requested_by == user or doc.calendar in calendars_decided_by(user)
