# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Staff mode of the configurator (#2248): Sales and implementation staff describe an existing Implementation,
a Lead or an Opportunity on the same page, logged in.

One configuration per record (#2269): when the visitor sent one for this record (its Lead or Opportunity, or the
Implementation it was linked to later), staff mode loads and saves that one; its revision 1 keeps what the visitor sent. Otherwise staff mode keeps its own Staff configuration,
always Draft: no Lead, no mail, no consent, and no follow-up questions (#1787 starts only from Visitor
configurations). Staff mode never changes a visitor configuration's contact, status or links. The Implementation
itself is never changed; it stays the source of truth.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, getdate

from phamos.configurator import revisions
from phamos.configurator.submit import _answers, _date, _parse, is_sales_or_staff

# The records staff can describe, with the link field of Implementation Configuration that points to them.
RECORD_FIELDS = {"Implementation": "implementation", "Lead": "lead", "Opportunity": "opportunity"}
DEFAULT_LEVEL = 4
ANSWER_FIELDS = ("main_interest", "used_erpnext_before", "number_of_users", "hosting", "sla", "start_date", "go_live_target",
	"planned_hours_per_week", "priority_order", "budget_range")


def _check(doctype, name):
	"""Staff roles, a known record type, and read permission on that record."""
	if not is_sales_or_staff():
		frappe.throw(_("Only sales and implementation staff can describe a record."), frappe.PermissionError)
	if doctype not in RECORD_FIELDS:
		frappe.throw(_("A configuration can describe an Implementation, a Lead or an Opportunity."))
	if not name or not frappe.db.exists(doctype, name):
		frappe.throw(_("{0} {1} was not found.").format(_(doctype), name), frappe.DoesNotExistError)
	if not frappe.has_permission(doctype, "read", doc=name):
		frappe.throw(_("You can't read {0} {1}.").format(_(doctype), name), frappe.PermissionError)


def _configuration(doctype, name, origin):
	"""The record's configuration of `origin`.

	A Staff configuration belongs to exactly one record: an Opportunity's also carries its Lead, so the Lead's own
	one is the one without an Opportunity (and without an Implementation). A Visitor configuration carries both the
	Lead and the Opportunity it created, so both find it; with several, the newest.
	"""
	filters = {RECORD_FIELDS[doctype]: name, "origin": origin}
	if origin == "Staff":
		for field in RECORD_FIELDS.values():
			if field != RECORD_FIELDS[doctype]:
				filters[field] = ["is", "not set"]
	return frappe.db.get_value("Implementation Configuration", filters, "name", order_by="creation desc")


def _title(doctype, name):
	"""The company the record stands for, for the page and the configuration's company name."""
	if doctype == "Implementation":
		customer = frappe.db.get_value("Implementation", name, "customer")
		return (customer and frappe.db.get_value("Customer", customer, "customer_name")) or name
	if doctype == "Lead":
		values = frappe.db.get_value("Lead", name, ["company_name", "lead_name"], as_dict=True)
		return values.company_name or values.lead_name or name
	values = frappe.db.get_value("Opportunity", name, ["customer_name", "title"], as_dict=True)
	return values.customer_name or values.title or name


def _iso(value):
	return str(getdate(value)) if value else ""


def configuration_answers(doc):
	"""A configuration in the shape of the page's answers (spa_shared/configurator/model.js)."""
	answers = {field: doc.get(field) or "" for field in ANSWER_FIELDS}
	for field in ("start_date", "go_live_target"):
		answers[field] = _iso(doc.get(field))
	for field in ("planned_hours_per_week", "number_of_users"):
		answers[field] = doc.get(field) or None
	answers["modules"] = [{"module": row.module, "target_level": cint(row.target_level) or DEFAULT_LEVEL,
		"felt_depth": cint(row.get("felt_depth")) or None, "go_live_date": _iso(row.go_live_date),
		"went_live_on": _iso(row.get("went_live_on")), "comments": row.comments or ""} for row in doc.modules]
	answers["skipped"] = _json(doc.skipped, [])
	answers["answers"] = _json(doc.answers, {"schema": 1})
	return answers


def _json(value, default):
	if not value:
		return default
	if isinstance(value, str):
		try:
			return json.loads(value)
		except ValueError:
			return default
	return value


def implementation_answers(name):
	"""Prefill from the Implementation: its modules with levels and target dates, and its start date."""
	implementation = frappe.get_doc("Implementation", name)
	modules, seen = [], set()
	for row in implementation.modules:
		if not row.module or row.module in seen:
			continue
		seen.add(row.module)
		level = cint(row.target_level)
		modules.append({"module": row.module, "target_level": level if 1 <= level <= 6 else DEFAULT_LEVEL,
			"go_live_date": _iso(row.target_date), "comments": row.comments or ""})
	return {"modules": modules, "start_date": _iso(implementation.start_date), "answers": {"schema": 1}}


@frappe.whitelist(methods=["GET"])
def get_for_record(doctype, name):
	"""What the page shows for a record: its configuration, else a prefill.

	``source`` says where the answers come from: "visitor" (the configuration the visitor sent, which staff mode
	now edits), "staff" (the record's Staff configuration), "implementation" (the Implementation's modules) or
	"empty".
	"""
	_check(doctype, name)
	result = {"doctype": doctype, "name": name, "title": _title(doctype, name), "configuration": None}
	existing, source = _record_configuration(doctype, name)
	if existing:
		doc = frappe.get_doc("Implementation Configuration", existing)
		return {**result, "configuration": existing, "source": source, "answers": configuration_answers(doc)}
	if doctype == "Implementation":
		return {**result, "source": "implementation", "answers": implementation_answers(name)}
	return {**result, "source": "empty", "answers": {}}


def _record_configuration(doctype, name):
	"""(configuration, source) of the record: the visitor's one first, else its Staff one, else (None, None)."""
	visitor = _configuration(doctype, name, "Visitor")
	if visitor:
		return visitor, "visitor"
	staff = _configuration(doctype, name, "Staff")
	return (staff, "staff") if staff else (None, None)


def _set_went_live(rows, answers, existing, doctype):
	"""The day each module went live (#2571): only staff can say it, and only for an Implementation.

	A page opened before this field existed doesn't send it; then the stored date stays."""
	stored = {row.module: row.went_live_on for row in frappe.get_all("Configuration Module",
		filters={"parent": existing, "parenttype": "Implementation Configuration"}, fields=["module", "went_live_on"])
	} if existing else {}
	# _answers has checked the shape of the modules
	modules = (answers.get("modules") or []) if isinstance(answers, dict) else []
	sent = {row["module"].strip(): row["went_live_on"] for row in modules if "went_live_on" in row
	} if doctype == "Implementation" else {}
	for row in rows:
		row["went_live_on"] = _date(sent[row["module"]]) if row["module"] in sent else stored.get(row["module"])


@frappe.whitelist(methods=["POST"])
def save_for_record(doctype, name, payload):
	"""Save the answers into the record's one configuration. Sends nothing.

	The visitor's configuration gets only the answers; its contact, status and links stay. Otherwise the Staff
	configuration is created or updated, always Draft.
	"""
	_check(doctype, name)
	payload = _parse(payload)
	values = _answers(payload.get("answers"), offered_only=False)
	existing, source = _record_configuration(doctype, name)
	_set_went_live(values["modules"], payload.get("answers"), existing, doctype)
	if source == "visitor":
		doc = frappe.get_doc("Implementation Configuration", existing)
		# Sent before revisions existed: keep what the visitor sent before the first staff edit.
		if not revisions.first_sent(doc.name):
			revisions.make_revision(doc, "Sent", _("Kept before the first staff edit."))
		doc.set("modules", [])
		doc.update(values)
		doc.save(ignore_permissions=True)  # the record permission was checked in _check
		return {"configuration": doc.name, "source": source, "saved_on": str(doc.modified)}
	doc = frappe.get_doc("Implementation Configuration", existing) if existing else frappe.new_doc(
		"Implementation Configuration")
	doc.set("modules", [])
	doc.update({
		**values,
		"origin": "Staff",
		"status": "Draft",
		RECORD_FIELDS[doctype]: name,
		"company_name": _title(doctype, name),
		"language": frappe.local.lang if frappe.local.lang in ("de", "en") else "en",
	})
	if doctype == "Opportunity" and not doc.lead:
		party = frappe.db.get_value("Opportunity", name, ["opportunity_from", "party_name"], as_dict=True)
		if party.opportunity_from == "Lead":
			doc.lead = party.party_name
	doc.save(ignore_permissions=True)  # the record permission was checked in _check
	return {"configuration": doc.name, "source": "staff", "saved_on": str(doc.modified)}
