# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The follow-up invite and reminder subjects name the part when a set has several (#1791).

Only templates whose subject is still the old default are changed; wording Sales edited in Desk stays.
"""

import frappe

from phamos.configurator.setup import DEFAULT_TEMPLATES, OLD_SUBJECTS, SUBJECTS


def execute():
	for (kind, lang), subject in SUBJECTS.items():
		name = DEFAULT_TEMPLATES[kind][lang]
		if frappe.db.get_value("Email Template", name, "subject") == OLD_SUBJECTS[(kind, lang)]:
			frappe.db.set_value("Email Template", name, "subject", subject, update_modified=False)
