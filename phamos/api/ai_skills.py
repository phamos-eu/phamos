# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Cockpit API for AI agents: their skills, settings, dry runs and run history.

Doctype-scoped (an agent works on one doctype), so other cockpits can reuse it."""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_datetime, now_datetime

from phamos.ai_agents.registry import load_handler_module

SKILL_EDITABLE = ("skill_name", "enabled", "order", "on_fail", "min_confidence", "description")
RULE_FIELDS = ("enabled", "order", "case_description", "action", "reason")
STATS_DAYS = 30


def _agent(doctype):
	name = frappe.db.get_value("AI Agent", {"applies_to_doctype": doctype}, "name", order_by="enabled desc")
	if not name:
		frappe.throw(_("No AI Agent works on {0}.").format(doctype))
	return frappe.get_doc("AI Agent", name)


def _module(agent):
	return load_handler_module(agent.handler_module)


def _parse(value, default):
	if value in (None, ""):
		return default
	return json.loads(value) if isinstance(value, str) else value


def _skill_stats(agent_name, days=STATS_DAYS):
	"""{skill: {runs, Passed, Uncertain, Failed, Error, Skipped}} over the last `days`."""
	rows = frappe.get_all(
		"AI Agent Run",
		filters={"agent": agent_name, "creation": (">=", add_days(now_datetime(), -days))},
		fields=["steps"],
		order_by="creation desc",
		limit_page_length=2000,
	)
	stats = {}
	for row in rows:
		for step in _parse(row.steps, []) or []:
			entry = stats.setdefault(step.get("skill"), {"runs": 0})
			entry["runs"] += 1
			status = step.get("status") or "Unknown"
			entry[status] = entry.get(status, 0) + 1
	return stats


@frappe.whitelist(methods=["POST"])
def get_ai_skills(doctype="Accounting Receipt"):
	"""The agent of a doctype with its skills (by phase) and 30-day step counts."""
	frappe.has_permission("AI Skill", "read", throw=True)
	agent = _agent(doctype)
	stats = _skill_stats(agent.name)
	skills = frappe.get_all(
		"AI Skill",
		filters={"agent": agent.name, "origin": ("!=", "Suggested")},
		fields=["name", "skill_name", "phase", "order", "enabled", "handler", "party_doctype", "party", "origin",
			"description", "modified"],
		order_by="`tabAI Skill`.`order` asc, creation asc",
	)
	for skill in skills:
		skill["stats"] = stats.get(skill.name, {"runs": 0})
	from phamos.ai_agents.runner import PHASES

	return {
		"agent": {"name": agent.name, "enabled": agent.enabled, "user": agent.user, "llm_model": agent.llm_model},
		"phases": list(PHASES),
		"skills": skills,
		"stats_days": STATS_DAYS,
		"can_write": 1 if frappe.has_permission("AI Skill", "write") else 0,
	}


@frappe.whitelist(methods=["POST"])
def get_ai_skill(name):
	"""One skill for the editor: settings, params with their form fields, prompt rules."""
	skill = frappe.get_doc("AI Skill", name)
	skill.check_permission("read")
	agent = frappe.get_doc("AI Agent", skill.agent)
	module = _module(agent)
	fields, defaults = module.param_fields(skill.handler) if hasattr(module, "param_fields") else ([], {})
	return {
		"name": skill.name,
		"skill_name": skill.skill_name,
		"agent": skill.agent,
		"phase": skill.phase,
		"order": skill.order,
		"enabled": skill.enabled,
		"handler": skill.handler,
		"party_doctype": skill.party_doctype,
		"party": skill.party,
		"condition": skill.condition,
		"on_fail": skill.on_fail,
		"on_fail_options": [o for o in (frappe.get_meta("AI Skill").get_field("on_fail").options or "").split("\n") if o],
		"min_confidence": skill.min_confidence,
		"description": skill.description,
		"origin": skill.origin,
		"params": {**defaults, **(_parse(skill.params, {}) or {})},
		"param_fields": fields,
		"prompt_rules": [{f: row.get(f) for f in ("name",) + RULE_FIELDS} for row in skill.prompt_rules],
		"has_dry_run": 1 if skill.handler in ("extract_document", "classify_lines", "decide_receipt") else 0,
		"modified": str(skill.modified),
		"can_write": 1 if skill.has_permission("write") else 0,
	}


def _clean_params(fields, params):
	"""Keep the known params, coerced to their type and range."""
	clean = dict(params or {})
	for field in fields:
		key = field["key"]
		if key not in clean:
			continue
		if field["type"] == "check":
			clean[key] = 1 if cint(clean[key]) else 0
		elif field["type"] == "int":
			value = cint(clean[key])
			if "min" in field and value < field["min"] or "max" in field and value > field["max"]:
				frappe.throw(_("{0} must be between {1} and {2}.").format(_(field["label"]), field.get("min"), field.get("max")))
			clean[key] = value
	return clean


@frappe.whitelist(methods=["POST"])
def save_ai_skill(name, values, modified=None):
	"""Save the editor: settings, params and prompt rules. A stale `modified` is refused."""
	values = _parse(values, {})
	skill = frappe.get_doc("AI Skill", name)
	skill.check_permission("write")
	if modified and get_datetime(modified) != get_datetime(skill.modified):
		frappe.throw(_("Someone else changed this skill meanwhile. Reload it and try again."), frappe.TimestampMismatchError)
	for field in SKILL_EDITABLE:
		if field in values:
			skill.set(field, values[field])
	if "params" in values:
		module = _module(frappe.get_doc("AI Agent", skill.agent))
		fields, _defaults = module.param_fields(skill.handler) if hasattr(module, "param_fields") else ([], {})
		skill.params = frappe.as_json(_clean_params(fields, _parse(values["params"], {})))
	if "prompt_rules" in values:
		skill.set("prompt_rules", [])
		for i, row in enumerate(_parse(values["prompt_rules"], []) or [], 1):
			if not (row.get("case_description") or row.get("action")):
				continue
			skill.append("prompt_rules", {"enabled": 1 if row.get("enabled", 1) else 0, "order": cint(row.get("order")) or i,
				"case_description": row.get("case_description"), "action": row.get("action"), "reason": row.get("reason")})
	skill.save()
	return get_ai_skill(name)


@frappe.whitelist(methods=["POST"])
def set_skill_enabled(name, enabled):
	skill = frappe.get_doc("AI Skill", name)
	skill.check_permission("write")
	skill.enabled = 1 if cint(enabled) else 0
	skill.save()
	return {"name": skill.name, "enabled": skill.enabled}


@frappe.whitelist(methods=["POST"])
def dry_run_ai_skill(skill, reference_name, params=None, prompt_rules=None):
	"""Run a skill's logic with draft settings on one document; nothing is saved."""
	skill_doc = frappe.get_doc("AI Skill", skill)
	skill_doc.check_permission("read")
	agent = frappe.get_doc("AI Agent", skill_doc.agent)
	doc = frappe.get_doc(agent.applies_to_doctype, reference_name)
	doc.check_permission("read")
	module = _module(agent)
	if not hasattr(module, "dry_run"):
		frappe.throw(_("This agent has no dry run."))
	fields, defaults = module.param_fields(skill_doc.handler) if hasattr(module, "param_fields") else ([], {})
	draft_params = {**defaults, **(_parse(skill_doc.params, {}) or {}), **_clean_params(fields, _parse(params, {}))}
	rules = _parse(prompt_rules, None)
	if rules is None:
		rules = [{f: r.get(f) for f in RULE_FIELDS} for r in skill_doc.prompt_rules]
	frappe.db.savepoint("ai_skill_dry_run")
	try:
		return module.dry_run(skill_doc.handler, doc, draft_params, rules)
	finally:
		frappe.db.rollback(save_point="ai_skill_dry_run")


@frappe.whitelist(methods=["POST"])
def get_agent_runs(doctype="Accounting Receipt", status=None, reference_name=None, limit=50):
	"""Recent runs of the agent, newest first."""
	frappe.has_permission("AI Agent Run", "read", throw=True)
	agent = _agent(doctype)
	filters = {"agent": agent.name}
	if status:
		filters["status"] = status
	if reference_name:
		filters["reference_name"] = reference_name
	rows = frappe.get_all(
		"AI Agent Run",
		filters=filters,
		fields=["name", "reference_doctype", "reference_name", "status", "trigger", "mode", "decision", "confidence",
			"summary", "duration", "llm_calls", "llm_model", "run_flags", "error", "creation", "triggered_by"],
		order_by="creation desc",
		limit_page_length=min(cint(limit) or 50, 200),
	)
	for row in rows:
		flags = _parse(row.pop("run_flags"), []) or []
		row["flag_count"] = sum(1 for f in flags if f.get("severity") in ("warn", "block"))
		row["creation"] = str(row.creation)
	return rows


@frappe.whitelist(methods=["POST"])
def get_agent_run(name):
	"""One run with its steps and flags."""
	run = frappe.get_doc("AI Agent Run", name)
	run.check_permission("read")
	analysis = _parse(run.analysis, {}) or {}
	return {
		"name": run.name,
		"reference_doctype": run.reference_doctype,
		"reference_name": run.reference_name,
		"status": run.status,
		"trigger": run.trigger,
		"mode": run.mode,
		"decision": run.decision,
		"confidence": run.confidence,
		"summary": run.summary,
		"error": run.error,
		"duration": run.duration,
		"llm_model": run.llm_model,
		"llm_calls": run.llm_calls,
		"fields_set": run.fields_set,
		"creation": str(run.creation),
		"steps": _parse(run.steps, []) or [],
		"flags": _parse(run.run_flags, []) or [],
		"classification": analysis.get("classification") or [],
	}


# --- Learning: corrections and suggested rules ---------------------------------------------


def _learning_access(agent, ptype="read"):
	"""Whether the session user may see (read) or decide (write) the agent's learning: judged on a skill of
	that agent, so the per-agent rules apply (Issue Assistant: trainers and System Manager, #2226)."""
	probe = frappe.get_doc({"doctype": "AI Skill", "agent": agent.name})
	return frappe.has_permission("AI Skill", ptype, doc=probe)


@frappe.whitelist(methods=["POST"])
def can_see_learning(doctype="Accounting Receipt"):
	"""For a cockpit's navigation: whether to show the agent's learning view."""
	name = frappe.db.get_value("AI Agent", {"applies_to_doctype": doctype}, "name")
	return 1 if name and _learning_access(frappe.get_doc("AI Agent", name)) else 0


def _learning_days(agent, days):
	if days:
		return cint(days)
	if agent.applies_to_doctype == "Issue":
		from phamos.ai_agents.agents.issue_feedback import DEFAULT_STATS_WINDOW_DAYS, settings_days

		return settings_days("stats_window_days", DEFAULT_STATS_WINDOW_DAYS)
	return 90


def _party_field(doctype):
	meta = frappe.get_meta(doctype)
	return next((f for f in ("supplier", "customer") if meta.has_field(f)), None)


@frappe.whitelist(methods=["POST"])
def get_learning(doctype="Accounting Receipt", days=None):
	"""Open rule suggestions, correction rates, recent runs and the corrections people made to what the AI
	set. The same view serves the Accounting Cockpit and the General Management Cockpit (#2226)."""
	agent = _agent(doctype)
	if not _learning_access(agent):
		frappe.throw(_("You may not see what {0} learns.").format(agent.name), frappe.PermissionError)
	days = _learning_days(agent, days)
	since = add_days(now_datetime(), -days)
	suggestions = frappe.get_all(
		"AI Skill",
		filters={"agent": agent.name, "origin": "Suggested", "dismissed": 0},
		fields=["name", "skill_name", "phase", "handler", "params", "party_doctype", "party", "occurrences",
			"source_run", "description", "modified"],
		order_by="occurrences desc, modified desc",
	)
	for row in suggestions:
		rules = frappe.get_all("AI Prompt Rule", filters={"parent": row.name, "parenttype": "AI Skill"},
			fields=["name", "enabled", "order", "case_description", "action", "reason"], order_by="idx asc")
		row["rules"] = rules
		params = row.pop("params", None)
		row["mapping"] = _parse(params, {}) if row.handler else None
		row["source_reference"] = frappe.db.get_value("AI Agent Run", row.source_run, "reference_name") if row.source_run else None
		row["modified"] = str(row.modified)
	party_field = _party_field(agent.applies_to_doctype)
	from phamos.ai_agents.feedback import NOT_LEARNED_FROM

	runs = frappe.get_all(
		"AI Agent Run",
		filters={"agent": agent.name, "outcome": "Corrected", "creation": (">=", since),
			"trigger": ("not in", NOT_LEARNED_FROM)},
		fields=["name", "reference_name", "corrections", "corrected_by"],
		order_by="creation desc",
		limit_page_length=300,
	)
	corrections = []
	for run in runs:
		party = frappe.db.get_value(agent.applies_to_doctype, run.reference_name, party_field) \
			if run.reference_name and party_field else None
		for c in _parse(run.corrections, []) or []:
			corrections.append({**c, "run": run.name, "reference_name": run.reference_name, "party": party,
				"supplier": party if party_field == "supplier" else None,
				"user_name": frappe.utils.get_fullname(c.get("user") or run.corrected_by)})
	by_field = {}
	for c in corrections:
		by_field[c["field"]] = by_field.get(c["field"], 0) + 1
	completed = frappe.db.count("AI Agent Run", {"agent": agent.name, "status": "Completed", "creation": (">=", since),
		"trigger": ("not in", NOT_LEARNED_FROM)})
	# its own runs, not chat answers (local test 2026-11-28)
	recent = frappe.get_all("AI Agent Run", filters={"agent": agent.name, "status": "Completed",
		"trigger": ("not in", NOT_LEARNED_FROM)},
		fields=["name", "reference_name", "outcome", "corrected_by", "creation", "fields_set"],
		order_by="creation desc", limit_page_length=30)
	for row in recent:
		row["corrected_by_name"] = frappe.utils.get_fullname(row.corrected_by) if row.corrected_by else None
		row["creation"] = str(row.creation)
	from phamos.ai_agents import feedback

	groups = getattr(_module(agent), "LEARNING_GROUPS", None)
	return {
		"agent": agent.name,
		"suggestions": suggestions,
		"corrections": corrections,
		"by_field": by_field,
		"runs": completed,
		"corrected_runs": len(runs),
		"days": days,
		"rates": feedback.rates(agent.name, days, groups),
		"recent_runs": recent,
		"can_write": 1 if _learning_access(agent, "write") else 0,
	}


@frappe.whitelist(methods=["POST"])
def accept_suggestion(name, prompt_rules=None, modified=None):
	"""Turn a suggested rule on: it applies from now on. Never by an AI agent's user (#2225). `prompt_rules`:
	the trainer's edited wording, saved first; a stale `modified` is refused (#2226)."""
	from phamos.ai_agents import feedback

	if prompt_rules is not None:
		feedback._suggested(name)  # who may accept is checked before anything is saved (AI review on !1397)
		save_ai_skill(name, {"prompt_rules": _parse(prompt_rules, [])}, modified=modified)

	feedback.accept_suggestion(name)
	return get_ai_skill(name)


@frappe.whitelist(methods=["POST"])
def dismiss_suggestion(name):
	"""Reject a suggested rule; the same suggestion is not made again."""
	from phamos.ai_agents import feedback

	feedback.dismiss_suggestion(name)
	return {"name": name, "dismissed": 1}
