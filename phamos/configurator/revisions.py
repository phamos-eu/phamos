# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Revisions of an Implementation Configuration (#2269).

One configuration per record; its revisions keep the states worth comparing ("entered → quoted"):
- on Sent: revision 1, what the visitor sent
- on Quoted: the state the quotation was based on
- "Save revision": a state saved by hand, e.g. after a clarification call

A snapshot is the configuration's answers in the shape of the downloaded answers file
(staff.configuration_answers), so the summary can be built from it again.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, cstr, now_datetime

DOCTYPE = "Implementation Configuration Revision"
CONFIGURATION = "Implementation Configuration"
# Status changes that make a revision on their own, with the revision's source.
AUTOMATIC = {"Sent": "Sent", "Quoted": "Quoted"}
MAX_NOTE = 500


def snapshot_of(doc):
	from phamos.configurator.staff import configuration_answers

	return configuration_answers(doc)


def make_revision(doc, source, note=None):
	"""A new revision of `doc` (a saved configuration). Returns its name."""
	# Lock the configuration: two revisions at once must not get the same number.
	frappe.db.get_value(CONFIGURATION, doc.name, "name", for_update=True)
	latest = frappe.get_all(DOCTYPE, filters={"configuration": doc.name}, pluck="revision_number",
		order_by="revision_number desc", limit=1)
	number = cint(latest[0] if latest else 0) + 1
	revision = frappe.get_doc({
		"doctype": DOCTYPE,
		"configuration": doc.name,
		"revision_number": number,
		"source": source,
		"made_on": now_datetime(),
		"made_by": frappe.session.user,
		"note": cstr(note).strip()[:MAX_NOTE] or None,
		"snapshot": json.dumps(snapshot_of(doc), sort_keys=True, default=str),
	})
	revision.insert(ignore_permissions=True)  # made by the system; nobody creates one by hand
	return revision.name


def on_status_change(doc):
	"""Implementation Configuration.on_update: Sent and Quoted each make a revision."""
	source = AUTOMATIC.get(doc.status)
	if source and doc.has_value_changed("status"):
		make_revision(doc, source)


def delete_revisions(configuration):
	"""Implementation Configuration.on_trash: the revisions go with their configuration."""
	frappe.flags.in_configuration_delete = True
	try:
		for name in frappe.get_all(DOCTYPE, filters={"configuration": configuration}, pluck="name"):
			frappe.delete_doc(DOCTYPE, name, ignore_permissions=True, force=True)
	finally:
		frappe.flags.in_configuration_delete = False


def first_sent(configuration):
	"""The revision with what the visitor sent (the first one of source Sent), or None."""
	return frappe.db.get_value(DOCTYPE, {"configuration": configuration, "source": "Sent"}, "name",
		order_by="revision_number asc")


def as_configuration(doc, revision):
	"""An unsaved copy of `doc` with the answers of `revision`, for the summary view.

	Contact, language, dates sent and links stay those of `doc`: a revision keeps only the answers.
	"""
	snapshot = json.loads(frappe.db.get_value(DOCTYPE, revision, "snapshot") or "{}")
	copy = frappe.get_doc(doc.as_dict(no_default_fields=False))
	for field in ("main_interest", "used_erpnext_before", "hosting", "sla", "priority_order", "budget_range",
			"start_date", "go_live_target", "planned_hours_per_week", "number_of_users"):
		copy.set(field, snapshot.get(field) or None)
	copy.set("modules", [{"module": row.get("module"), "target_level": row.get("target_level"),
		"felt_depth": row.get("felt_depth"), "go_live_date": row.get("go_live_date") or None,
		"went_live_on": row.get("went_live_on") or None, "comments": row.get("comments") or None}
		for row in snapshot.get("modules") or []])
	copy.answers = json.dumps(snapshot.get("answers") or {"schema": 1})
	copy.skipped = json.dumps(snapshot.get("skipped") or [])
	return copy


@frappe.whitelist(methods=["POST"])
def save_revision(configuration, note=None):
	"""'Save revision': a snapshot of the configuration as it is now. An unchanged state is not saved twice."""
	doc = frappe.get_doc(CONFIGURATION, configuration)
	doc.check_permission("write")
	latest = frappe.db.get_value(DOCTYPE, {"configuration": doc.name}, "snapshot", order_by="revision_number desc")
	current = snapshot_of(doc)
	if latest and json.loads(latest) == json.loads(json.dumps(current, default=str)):
		return {"revision": None, "message": _("Nothing changed since the last revision.")}
	name = make_revision(doc, "Saved by hand", note)
	return {"revision": name, "revision_number": frappe.db.get_value(DOCTYPE, name, "revision_number"),
		"message": _("Revision {0} saved.").format(frappe.db.get_value(DOCTYPE, name, "revision_number"))}


def revision_summary(revision):
	"""Jinja (print format "Configuration Revision Summary"): the summary of a revision, read-only."""
	from phamos.configurator.summary import configurator_summary

	# The roles that may read a revision (System Manager, Sales Manager, Sales User, phamos Implementation) all
	# read Implementation Configuration too; the check keeps it so if either side's permissions change.
	doc = frappe.get_doc(CONFIGURATION, revision.configuration)
	doc.check_permission("read")
	return configurator_summary(as_configuration(doc, revision.name))
