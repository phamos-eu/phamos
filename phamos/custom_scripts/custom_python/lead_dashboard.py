from frappe import _


def get_lead_dashboard_data(data):
	"""Show the Lead's event tickets (phamos/phamos#2215) and configurations (#2561) under its connections.

	All of them link back with the fieldname "lead", which ERPNext's Lead dashboard already uses, so no
	non_standard_fieldnames are needed.
	"""
	data["transactions"].append({"label": _("Events"), "items": ["Event Ticket Order", "Attendee"]})
	data["transactions"].append({"label": _("Implementation"), "items": ["Implementation Configuration"]})
	return data
