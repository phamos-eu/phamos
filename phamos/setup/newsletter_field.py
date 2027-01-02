# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The link from a Newsletter to its Marketing Content.

Newsletter belongs to Frappe 15, and to the separate app "newsletter" from version 16 on. As a
fixture, the field would make Frappe skip the whole custom_field.json on a site without Newsletter,
so all other custom fields of the app would be missing. Called from after_migrate, and from
after_app_install with the name of the new app. Idempotent.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

NEWSLETTER_FIELD = {
	"fieldname": "custom_marketing_content",
	"label": "Marketing Content",
	"fieldtype": "Link",
	"options": "Marketing Content",
	"insert_after": "subject",
	"read_only": 1,
	"module": "Phamos",
}


def ensure_newsletter_field(app_name=None):
	if frappe.db.exists("DocType", "Newsletter"):
		create_custom_fields({"Newsletter": [NEWSLETTER_FIELD]})
