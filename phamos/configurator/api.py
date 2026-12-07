# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Sales' view of the configurator follow-ups (#1793): the band on the Lead, the digest, the actions.

Reading needs read permission on the Lead (band) or the configuration (digest); every action needs write
permission on the configuration (phamos.configurator.followups.sales).
"""

import frappe
from frappe import _
from frappe.utils import flt

from phamos.configurator.followups import KICKOFF, get_set
from phamos.configurator.followups import digest, sales
from phamos.configurator.followups.engine import DOCTYPE

ROW_FIELDS = ["name", "question_set", "sequence", "part", "part_count", "status", "skip_reason", "sent_on",
	"completed_on", "response_hours", "ai_used", "todo", "reference"]


def latest_configuration(lead):
	"""The lead's configuration sent last (the one whose chain runs), or None."""
	names = frappe.get_all("Implementation Configuration", filters={"lead": lead, "submitted_on": ["is", "set"]},
		pluck="name", order_by="submitted_on desc, creation desc", limit=1)
	return names[0] if names else None


@frappe.whitelist()
def list_followups_for_lead(lead):
	"""The rows of the lead's latest sent configuration in sequence order, with the prospect's ranking and the
	standard fields Sales steers by; None when the lead has none."""
	frappe.has_permission("Lead", "read", doc=lead, throw=True)
	name = latest_configuration(lead)
	if not name:
		return None
	config = frappe.db.get_value("Implementation Configuration", name, ["name", "priority_order", "top_priority",
		"followups_paused", "opportunity", "status"], as_dict=True)
	rows = frappe.get_all(DOCTYPE, filters={"configuration": name}, fields=ROW_FIELDS,
		order_by="sequence asc, part asc")
	open_todos = set(frappe.get_all("ToDo", filters={"name": ["in", [r.todo for r in rows if r.todo] or [""]],
		"status": "Open"}, pluck="name"))
	for row in rows:
		definition = get_set(row.question_set)
		row.set_title = str((definition or {}).get("title") or row.question_set)
		row.kickoff = row.question_set == KICKOFF
		row.response_hours = flt(row.response_hours, 1) if row.response_hours else None
		row.open_todo = row.todo if row.todo in open_todos else None
		row.actions = sales.available_actions(row)
	opportunity = frappe.db.get_value("Opportunity", config.opportunity, ["sales_stage", "expected_closing"],
		as_dict=True) if config.opportunity else {}
	return {
		"configuration": name,
		"status": config.status,
		"paused": bool(config.followups_paused),
		"can_write": bool(frappe.has_permission("Implementation Configuration", "write", doc=name)),
		"priority_order": config.priority_order,
		"top_priority": config.top_priority,
		"ranking": digest.ranking_label(config.priority_order),
		"qualification_status": frappe.db.get_value("Lead", lead, "qualification_status"),
		"opportunity": config.opportunity,
		"sales_stage": (opportunity or {}).get("sales_stage"),
		"expected_closing": (opportunity or {}).get("expected_closing"),
		"rows": rows,
	}


@frappe.whitelist()
def get_digest(configuration=None, followup=None):
	"""The digest of a configuration, or one row's answers (`followup`), as HTML."""
	if followup:
		configuration = frappe.db.get_value(DOCTYPE, followup, "configuration")
	if not configuration:
		raise frappe.DoesNotExistError
	frappe.has_permission("Implementation Configuration", "read", doc=configuration, throw=True)
	return digest.render_row(followup) if followup else digest.render(configuration)


@frappe.whitelist()
def followup_actions(name):
	"""The actions that fit the row, for its buttons; none without write permission on its configuration."""
	row = frappe.get_doc(DOCTYPE, name)
	row.check_permission("read")
	if not frappe.has_permission("Implementation Configuration", "write", doc=row.configuration):
		return []
	return sales.available_actions(row)


@frappe.whitelist(methods=["POST"])
def followup_action(name, action, reference=None):
	"""Send now, Skip, Resend, Ask again or Pick reference on a follow-up row; returns the row to show."""
	row = sales.run(name, action, reference)
	messages = {"send_now": _("Sent."), "skip": _("Skipped."), "resend": _("Sent again."),
		"ask_again": _("Asked again: {0}").format(row.name), "pick_reference": _("Reference set and sent.")}
	return {"name": row.name, "status": row.status, "message": messages[action]}


@frappe.whitelist(methods=["POST"])
def set_chain_paused(configuration, paused):
	"""Pause or resume the configuration's follow-up chain."""
	return {"paused": sales.set_paused(configuration, paused)}
