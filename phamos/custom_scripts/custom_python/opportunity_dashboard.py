from frappe import _


def get_opportunity_dashboard_data(data):
	"""Show the Implementation Features configured in this Opportunity (#1968) and the configuration a prospect sent
	(#2561) under its connections.

	Both link back with the fieldname "opportunity", which ERPNext's Opportunity
	dashboard already uses for its own links, so no non_standard_fieldnames are needed.
	"""
	data["transactions"].append({"label": _("Implementation"), "items": ["Implementation Configuration", "Implementation Feature"]})
	return data
