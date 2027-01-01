# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data Protection Scan Result (#2538): a doctype the scan found, and what was decided about it.

The scan (``phamos.data_protection.scan``) makes and updates these records. A person only decides: add the
doctype to a processing activity, or mark it as holding no personal data, with a reason. The status follows from that.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, now_datetime

from phamos.data_protection import scan
from phamos.data_protection.doctype.processing_activity.processing_activity import field_options


DOCTYPE = scan.RESULT
ACTIVITY = scan.ACTIVITY


class DataProtectionScanResult(Document):
	def onload(self):
		# The stored texts carry the labels as the doctype defines them; the form shows the user's language.
		self.personal_fields_display = ", ".join(_labels(self.document_type, self.personal_fields))
		self.people_links_display = ", ".join(
			_labels(self.document_type, self.people_links, with_target=True)
		)
		activities = scan.processing_activities(self.document_type)
		# Only the processing activities the user may read.
		self.set_onload(
			"processing_activities",
			frappe.get_list(ACTIVITY, filters={"name": ["in", activities]}, pluck="name", order_by="name asc")
			if activities
			else [],
		)

	def validate(self):
		activities = scan.processing_activities(self.document_type)
		# Outside the form the tick arrives as text ("0"), which would count as set.
		self.no_personal_data = cint(self.no_personal_data)
		if self.no_personal_data:
			if not (self.reason or "").strip():
				frappe.throw(
					_("Give a reason why {0} holds no personal data.").format(frappe.bold(self.document_type))
				)
			if activities:
				frappe.throw(
					_("{0} is in the processing activity {1}. Remove it there first.").format(
						frappe.bold(self.document_type), frappe.bold(", ".join(activities))
					)
				)
			if (
				not self.decided_by
				or self.has_value_changed("no_personal_data")
				or self.has_value_changed("reason")
			):
				self.decided_by = frappe.session.user
				self.decided_on = now_datetime()
		else:
			self.reason = None
			self.decided_by = None
			self.decided_on = None
		self.status = scan.status_of(bool(activities), self.no_personal_data)


def _labels(document_type, names, with_target=False):
	"""The labels of the field names in `names` (one per line), in the user's language."""
	by_name = {option["value"]: option for option in field_options(document_type, translate=True)}
	labels = []
	for name in scan.lines(names):
		option = by_name.get(name)
		if not option:
			labels.append(name)  # the doctype no longer has this field; the next scan drops it
			continue
		label = f"{option['group']}: {option['label']}" if option["group"] else option["label"]
		if with_target and option.get("target"):
			label = f"{label} ({_(option['target'])})"
		labels.append(label)
	return labels


def _list(value):
	"""A list sent by the browser arrives as JSON text."""
	value = frappe.parse_json(value) if isinstance(value, str) else value
	if not isinstance(value, list) or not value:
		frappe.throw(_("Choose at least one scan result."))
	return value


@frappe.whitelist(methods=["POST"])
def run_scan():
	"""Start the scan. For the people who keep the register."""
	frappe.has_permission(DOCTYPE, "write", throw=True)
	return scan.run()


@frappe.whitelist(methods=["POST"])
def add_to_processing_activity(results: str | list, processing_activity: str):
	"""Add the doctypes of these scan results to a processing activity, with the fields the scan found already ticked.

	The period and what happens at the end stay open: a person sets them in the processing activity."""
	results = _list(results)
	frappe.has_permission(DOCTYPE, "read", throw=True)
	frappe.has_permission(ACTIVITY, "write", doc=processing_activity, throw=True)

	activity = frappe.get_doc(ACTIVITY, processing_activity)
	listed = {row.document_type for row in activity.doctypes}
	added = []
	for result in frappe.get_list(
		DOCTYPE,
		filters={"name": ["in", results]},
		fields=["document_type", "personal_fields", "people_links"],
		order_by="document_type asc",
	):
		if result.document_type in listed:
			continue
		known = {option["value"] for option in field_options(result.document_type)}
		names = [
			name
			for name in scan.lines(result.personal_fields) + scan.lines(result.people_links)
			if name in known
		]
		activity.append(
			"doctypes", {"document_type": result.document_type, "personal_fields": "\n".join(names)}
		)
		listed.add(result.document_type)
		added.append(result.document_type)
	if added:
		activity.save()
	return added


@frappe.whitelist(methods=["POST"])
def mark_no_personal_data(results: str | list, reason: str):
	"""Mark these scan results as holding no personal data, all with the same reason."""
	results = _list(results)
	frappe.has_permission(DOCTYPE, "write", throw=True)
	for name in results:
		doc = frappe.get_doc(DOCTYPE, name)
		doc.check_permission("write")
		doc.no_personal_data = 1
		doc.reason = reason
		doc.save()
	return len(results)
