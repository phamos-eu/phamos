# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data Protection System (#2537): a system where personal data lives, or someone who receives it.

Processing activities name their systems. A system lists them back, so that one look answers which personal data is
reachable there. That is the question an incident asks first.

Only names are kept: what the system is, who runs it and where. No passwords, keys or other credentials.

A change to what a system says takes back the approval of the processing activities that name it (#2540): the record of
processing prints the system with them.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from phamos.data_protection.doctype.processing_activity.processing_activity import take_back


DOCTYPE = "Data Protection System"
ACTIVITY = "Processing Activity"


# What the record of processing prints of a system.
RECORD_FIELDS = ("operator", "located_in", "location_details", "purpose", "contract")


class DataProtectionSystem(Document):
	def on_update(self):
		if self.get_doc_before_save() and any(self.has_value_changed(name) for name in RECORD_FIELDS):
			take_back(named_by(self.name), _("The system {0} was changed.").format(self.name))

	def after_rename(self, old, new, merge=False):
		take_back(named_by(new), _("The system {0} was renamed to {1}.").format(old, new))


def named_by(system):
	"""The names of the processing activities that name `system`."""
	return frappe.get_all(
		"Processing Activity System",
		filters={"system": system, "parenttype": ACTIVITY, "parentfield": "systems"},
		pluck="parent",
	)


def processing_activities(system):
	"""The processing activities that name `system`, in the order of their names.

	Each comes with its marks, what the system gets of it and the doctypes it is stored in. Processing activities the
	user may not read are left out."""
	what_it_gets = {
		row.parent: row.what_it_gets
		for row in frappe.get_all(
			"Processing Activity System",
			filters={"system": system, "parenttype": ACTIVITY, "parentfield": "systems"},
			fields=["parent", "what_it_gets"],
		)
	}
	if not what_it_gets:
		return []

	activities = frappe.get_list(
		ACTIVITY,
		filters={"name": ["in", list(what_it_gets)]},
		fields=["name", "special_categories", "files_from_outside", "processed_for_customer"],
		order_by="name asc",
	)
	if not activities:
		return []

	doctypes = {}
	for row in frappe.get_all(
		"Processing Activity DocType",
		filters={
			"parent": ["in", [activity.name for activity in activities]],
			"parenttype": ACTIVITY,
			"parentfield": "doctypes",
		},
		fields=["parent", "document_type"],
		order_by="parent asc, idx asc",
	):
		doctypes.setdefault(row.parent, []).append(row.document_type)

	for activity in activities:
		activity.what_it_gets = what_it_gets[activity.name]
		activity.doctypes = doctypes.get(activity.name, [])
	return activities


@frappe.whitelist()
def get_processing_activities(system: str):
	"""The processing activities behind a system, for its form: names and marks only, never records."""
	frappe.has_permission(DOCTYPE, "read", doc=system, throw=True)
	return processing_activities(system)
