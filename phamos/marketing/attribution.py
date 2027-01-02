# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Where a Lead, Opportunity or sales document came from, on ERPNext 15 and 16.

ERPNext 16 replaced the DocType "Lead Source" by "UTM Source" and renamed the fields:

	ERPNext 15: source, campaign ("campaign_name" on Lead, links to Campaign)
	ERPNext 16: utm_source, utm_campaign (links to UTM Campaign, a mirror of Campaign)

Our APIs keep the name "source" towards the pages. Only this module knows the two versions.
"""

import frappe


def uses_utm():
	return bool(frappe.get_meta("Lead").has_field("utm_source"))


def source_doctype():
	return "UTM Source" if uses_utm() else "Lead Source"


def source_field():
	return "utm_source" if uses_utm() else "source"


def campaign_field(doctype):
	if uses_utm():
		return "utm_campaign"
	return "campaign_name" if doctype == "Lead" else "campaign"


def campaign_link(campaign):
	"""What the campaign field links to for an ERPNext Campaign: itself, or its UTM Campaign."""
	if not campaign or not uses_utm():
		return campaign
	return frappe.db.get_value("UTM Campaign", {"crm_campaign": campaign}) or (
		campaign if frappe.db.exists("UTM Campaign", campaign) else None
	)


def attribution(doctype, source=None, campaign=None):
	"""The values to set on a new document of `doctype`."""
	return {source_field(): source, campaign_field(doctype): campaign_link(campaign)}


def new_source(name):
	doctype = source_doctype()
	return frappe.get_doc({"doctype": doctype, "name" if doctype == "UTM Source" else "source_name": name})
