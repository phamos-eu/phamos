# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data that ERPNext 16 and HRMS 16 leave behind in old columns when a site is upgraded.

They take over the lists (Lead Source, Campaign), but not the value on each document: every Lead would
lose its source, every Interview its round. The old columns and tables stay in the database, so the values
can be copied from there.

Not a patch: this code is on version 15 sites too, where a patch would be marked as done before there is
anything to copy. It runs after each migrate, and each part only once on a site (`_once`).
"""

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from phamos.marketing import attribution
from phamos.marketing.defaults import LEAD_DIRECTION_FIELD


def after_migrate():
	if attribution.uses_utm():
		_once("phamos_v16_attribution", copy_attribution)
	if not frappe.db.exists("DocType", "Interview Round") and frappe.db.exists("DocType", "Interview Type"):
		_once("phamos_v16_interview_rounds", copy_interview_rounds)
		use_interview_type()


def _once(key, method):
	if frappe.db.get_default(key):
		return
	method()
	frappe.db.set_default(key, "1")


# --- source and campaign ----------------------------------------------------------------------------------


def copy_attribution():
	for doctype in _doctypes_with("utm_source"):
		_copy_link(doctype, "source", "utm_source", "UTM Source")
	for doctype in _doctypes_with("utm_campaign"):
		for old in ("campaign_name", "campaign"):
			_copy_link(doctype, old, "utm_campaign", "UTM Campaign", key="crm_campaign")
	_copy_source_directions()


def _doctypes_with(fieldname):
	return frappe.get_all("DocField", filters={"fieldname": fieldname, "fieldtype": "Link"}, pluck="parent", distinct=True)


def _copy_link(doctype, old, new, target, key="name"):
	"""Fill `new` from the old column where it is empty. A column that is still a field is not an old one."""
	meta = frappe.get_meta(doctype)
	if meta.issingle or meta.has_field(old) or not frappe.db.has_column(doctype, old):
		return
	if not frappe.db.has_column(target, key):
		key = "name"
	# Table and column names come from the DocTypes and the constants above, never from a user.
	frappe.db.sql(
		f"""update `tab{doctype}` doc join `tab{target}` target on target.`{key}` = doc.`{old}`
		set doc.`{new}` = target.name
		where ifnull(doc.`{old}`, '') != '' and ifnull(doc.`{new}`, '') = ''"""
	)


def _copy_source_directions():
	"""The direction a person chose for a Lead Source wins over our defaults (phamos/phamos#574)."""
	if not frappe.db.table_exists("Lead Source") or not frappe.db.has_column("UTM Source", LEAD_DIRECTION_FIELD):
		return
	if LEAD_DIRECTION_FIELD not in frappe.db.get_table_columns("Lead Source"):
		return
	frappe.db.sql(
		f"""update `tabUTM Source` new join `tabLead Source` old on old.name = new.name
		set new.`{LEAD_DIRECTION_FIELD}` = old.`{LEAD_DIRECTION_FIELD}`
		where ifnull(old.`{LEAD_DIRECTION_FIELD}`, '') != ''"""
	)


# --- interview rounds -------------------------------------------------------------------------------------


def copy_interview_rounds():
	"""HRMS 16 has no Interview Round any more: an Interview Type now has the designation, skills and
	interviewers. HRMS's own patch for this is switched off, so each round becomes a type here."""
	if not frappe.db.table_exists("Interview Round"):
		return
	rounds = frappe.db.sql(
		"select name, designation, expected_average_rating from `tabInterview Round`", as_dict=True
	)
	for row in rounds:
		_round_to_type(row)
	for doctype in _doctypes_with("interview_type"):
		_copy_link(doctype, "interview_round", "interview_type", "Interview Type")


def _round_to_type(row):
	values = {"designation": row.designation, "expected_average_rating": row.expected_average_rating}
	if frappe.db.exists("Interview Type", row.name):
		frappe.db.set_value("Interview Type", row.name, values)
	else:
		# db_insert: an old round may miss a field that is required today
		doc = frappe.get_doc({"doctype": "Interview Type", "interview_type_name": row.name, **values})
		doc.name = row.name
		doc.db_insert()
	for table in ("Expected Skill Set", "Interviewer"):
		frappe.db.set_value(
			table, {"parenttype": "Interview Round", "parent": row.name}, "parenttype", "Interview Type"
		)


def use_interview_type():
	"""Our own link to an Interview Round points to Interview Type."""
	field = frappe.get_meta("Job Opening Interview Config").get_field("interview_round")
	if field.options != "Interview Type":
		make_property_setter(
			"Job Opening Interview Config", "interview_round", "options", "Interview Type", "Text",
			validate_fields_for_doctype=False,
		)
