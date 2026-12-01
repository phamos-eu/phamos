# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Schema the Configurator adds to standard doctypes (#2247), created in code on ``after_migrate``. Idempotent.

Lead gets the follow-up consent of "Send to phamos". Lead already has the old top section "Phamos"
(fixture ``custom_phamos_section``); new fields on such doctypes go into that section rather than a second
"Implementation Specific" one (see phamos/marketing/setup.py and phamos/cockpits/setup.py for the convention).
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from phamos.marketing.crm import ensure_lead_source
from phamos.marketing.defaults import LEAD_DIRECTION_FIELD, LEAD_SOURCE_DIRECTIONS

LEAD_SOURCE = "Configurator"
CONSENT_FIELD = "phamos_contact_consent"
CONSENT_ON_FIELD = "phamos_contact_consent_on"

LEAD_FIELDS = {
	"Lead": [
		{
			"fieldname": CONSENT_FIELD, "fieldtype": "Check", "label": "Consent to Follow-up Questions",
			"insert_after": "custom_status_comment_modified_date", "read_only": 1, "no_copy": 1, "default": "0",
			"module": "Configurator",
			"description": "The person agreed to follow-up questions for their quotation request.",
		},
		{
			"fieldname": CONSENT_ON_FIELD, "fieldtype": "Datetime", "label": "Consent Given On",
			"insert_after": CONSENT_FIELD, "read_only": 1, "no_copy": 1, "module": "Configurator",
			"description": "When the person last agreed. Set automatically.",
		},
	],
}


def after_migrate():
	ensure_lead_fields()
	ensure_lead_source(LEAD_SOURCE)
	# phamos.marketing.setup sets the directions of existing sources only, and it runs before this hook.
	if frappe.db.has_column("Lead Source", LEAD_DIRECTION_FIELD) and not frappe.db.get_value(
		"Lead Source", LEAD_SOURCE, LEAD_DIRECTION_FIELD
	):
		frappe.db.set_value("Lead Source", LEAD_SOURCE, LEAD_DIRECTION_FIELD, LEAD_SOURCE_DIRECTIONS[LEAD_SOURCE],
			update_modified=False)


def ensure_lead_fields():
	# The old "Phamos" section is a fixture of this app; without it the fields would land after a missing field
	# and Frappe puts them at the end of the form, which is still correct, only less visible.
	create_custom_fields(LEAD_FIELDS, update=True)
	frappe.clear_cache(doctype="Lead")
