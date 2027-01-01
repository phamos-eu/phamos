import frappe
from frappe import _


def get_data():
	# From version 16 on, Newsletter is an app of its own, which a site may not have.
	marketing = [d for d in ("Newsletter", "Checklist") if frappe.db.exists("DocType", d)]
	return {
		"fieldname": "event",
		"non_standard_fieldnames": {"Newsletter": "custom_marketing_content", "Checklist": "reference_record"},
		"transactions": [
			# The orders of the event and their tickets (phamos/phamos#1728).
			{"label": _("Tickets"), "items": ["Event Ticket Order", "Attendee"]},
			{"label": _("Marketing"), "items": marketing},
		],
	}
