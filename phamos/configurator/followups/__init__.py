# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Follow-up question sets (#1787): defined in code, one module per set, rendered by one generic page.

A set is a dict::

	{
		"key": "prior_erp_experience", "version": 1, "minutes": 3,
		"title": _lt("..."), "summary": _lt("..."), "intro": _lt("..."),
		"ai_question": True,  # the closing "Did you use an AI assistant?" (default True)
		"questions": [{"key", "type", "label", "options": [(value, _lt(label))], "show_if": {key: value or [values]},
			"required", "help", "max_length", "min" (number), "write_to": ("Opportunity", "<field>"),
			"heading": _lt("... {0} ..."), "heading_value": "<configuration field>", "heading_without": _lt("...")}],
		"blocks": {"items": "modules" | "integrations", "questions": [...]},  # one block per item, 4 per part
	}

Types: single, multi, scale (1–5), text, yesno, number, date, reference, set_choice (kick-off only).
A heading is a lead-in line above the question, e.g. above a group of number questions. With heading_value, {0}
is the configuration's value of that field (one of HEADING_FIELDS); without a value, heading_without is shown.
With blocks, the set-level questions show on the last part only; the AI question on every part.

The sets themselves are #1788–#1792; each one adds its module to SET_MODULES. A new set is one file plus
translations.
"""

import importlib

import frappe
from frappe import _, _lt
from frappe.utils import cint, getdate

TYPES = {"single", "multi", "scale", "text", "yesno", "number", "date", "reference", "set_choice"}
BLOCKS_PER_PART = 4
MAX_TEXT = 2000
# Configuration fields a heading may show: only plain numbers the prospect entered themselves.
HEADING_FIELDS = {"planned_hours_per_week"}
KICKOFF = "kickoff"
REFERENCE_SET = "reference_reading"  # #1792: listed only with the prospect's consent and a matching reference

# Modules of the question sets, registered on first use (#1788–#1792 add theirs here).
SET_MODULES = [
	"phamos.configurator.followups.kickoff",
	"phamos.configurator.followups.prior_erp_experience",
	"phamos.configurator.followups.commitment_confidence",
]

_registry = {}
_loaded = False


def register(definition):
	"""Add a set. Checks the definition, so a mistake shows when the set is loaded, not on a prospect's page."""
	key = definition.get("key")
	if not key or not isinstance(key, str):
		raise ValueError("a question set needs a key")
	questions = list(definition.get("questions") or []) + list((definition.get("blocks") or {}).get("questions") or [])
	for question in questions:
		if question.get("type") not in TYPES:
			raise ValueError(f"{key}: unknown question type {question.get('type')!r}")
	for question in questions:
		if question.get("heading_value") and question["heading_value"] not in HEADING_FIELDS:
			raise ValueError(f"{key}: a heading cannot show {question['heading_value']!r}")
	blocks = definition.get("blocks")
	if blocks and blocks.get("items") not in ("modules", "integrations"):
		raise ValueError(f"{key}: blocks need items 'modules' or 'integrations'")
	_registry[key] = definition


def unregister(key):
	_registry.pop(key, None)


DEMO_MODULE = "phamos.configurator.followups.demo"


def _load():
	global _loaded
	if not _loaded:
		for module in SET_MODULES:
			importlib.import_module(module)
		# Demo sets for a local test, only with "configurator_demo_followups": 1 in the site config.
		if frappe.conf.get("configurator_demo_followups"):
			importlib.import_module(DEMO_MODULE)
		_loaded = True


def get_set(key):
	_load()
	return _registry.get(key)


def question_sets():
	"""All sets the prospect can choose from (not the kick-off), by key."""
	_load()
	return {key: definition for key, definition in _registry.items() if key != KICKOFF}


def ordered_keys(set_order=None):
	"""The sets in the recommended order of Configurator Settings, unknown keys left out, unlisted ones last."""
	sets = question_sets()
	listed = [key.strip() for key in (set_order or "").splitlines() if key.strip() in sets]
	return list(dict.fromkeys(listed + sorted(set(sets) - set(listed))))


# --- items and parts -----------------------------------------------------------------------------------------


def block_items(definition, configuration):
	"""The items the set asks about per block: the configuration's modules or integrations, in its order."""
	blocks = definition.get("blocks")
	if not blocks:
		return []
	if blocks["items"] == "modules":
		return [row.module for row in configuration.modules if row.module]
	answers = frappe.parse_json(configuration.answers or "{}") or {}
	integrations = answers.get("integrations") if isinstance(answers, dict) else None
	return [str(item)[:140] for item in integrations or [] if isinstance(item, str) and item.strip()]


def part_count(definition, configuration):
	items = block_items(definition, configuration)
	return max(1, -(-len(items) // BLOCKS_PER_PART))


def items_of_part(definition, configuration, part):
	items = block_items(definition, configuration)
	return items[(part - 1) * BLOCKS_PER_PART: part * BLOCKS_PER_PART]


# --- the questions of one part --------------------------------------------------------------------------------


def ai_questions():
	return [
		{"key": "ai_used", "type": "single", "required": False,
			"label": _lt("Did you use an AI assistant for these answers? That is fine, it just helps us read them."),
			"options": [("No", _lt("No")), ("Partly", _lt("Partly")), ("Mostly", _lt("Mostly"))]},
		{"key": "ai_tool", "type": "text", "required": False, "max_length": 140, "label": _lt("Which one?"),
			"show_if": {"ai_used": ["Partly", "Mostly"]}},
	]


def questions_of_part(definition, configuration, part, parts, titles=None):
	"""Sections of one part: [{"item", "title", "questions"}]. `item` is None for set-level questions."""
	sections = []
	titles = titles or {}
	for item in items_of_part(definition, configuration, part):
		sections.append({"item": item, "title": titles.get(item, item), "questions": definition["blocks"]["questions"]})
	if part == parts and definition.get("questions"):
		sections.append({"item": None, "title": None, "questions": definition["questions"]})
	if definition.get("ai_question", True) and definition["key"] != KICKOFF:
		sections.append({"item": None, "title": None, "questions": ai_questions()})
	return sections


def render_heading(question, configuration=None):
	"""The lead-in line above a question, with the configuration's value filled in; "" without a heading."""
	if not question.get("heading"):
		return ""
	field = question.get("heading_value")
	if not field:
		return str(question["heading"])
	value = cint(configuration.get(field)) if configuration and field in HEADING_FIELDS else 0
	if value <= 0:
		return str(question.get("heading_without") or "")
	return str(question["heading"]).format(value)


def render_question(question, item=None, configuration=None):
	"""A question as the page gets it: texts translated (in the current language), no write_to."""
	return {
		"key": question["key"],
		"item": item,
		"type": question["type"],
		"heading": render_heading(question, configuration),
		"label": str(question.get("label") or ""),
		"help": str(question["help"]) if question.get("help") else "",
		"required": bool(question.get("required")),
		"max_length": cint(question.get("max_length")) or (MAX_TEXT if question["type"] == "text" else None),
		"min": question.get("min"),
		"show_if": question.get("show_if") or None,
		"options": [{"value": value, "label": str(label), **(extra[0] if extra else {})}
			for value, label, *extra in question.get("options") or []],
	}


def answer_key(key, item=None):
	return f"{key}|{item}" if item else key


def _shown(question, values, item):
	for key, allowed in (question.get("show_if") or {}).items():
		value = values.get(answer_key(key, item), values.get(key))
		allowed = allowed if isinstance(allowed, list) else [allowed]
		if value not in allowed:
			return False
	return True


def clean_answers(sections, posted, part, require=True):
	"""Posted answers {"key" or "key|item": value} checked against the part's questions.

	Returns (rows, ai_used, ai_tool, values). Unknown keys are dropped, options allow-listed, texts capped,
	block questions limited to the part's items; with `require`, required questions (after show_if) must be
	answered.
	"""
	posted = posted if isinstance(posted, dict) else {}
	rows, values = [], {}
	ai = {"ai_used": None, "ai_tool": None}
	# First pass: every value that passes its question's own check, so show_if can look at it.
	for section in sections:
		item = section["item"]
		for question in section["questions"]:
			key = answer_key(question["key"], item)
			value = _clean_value(question, posted.get(key))
			if value not in (None, "", []):
				values[key] = value
	for section in sections:
		item = section["item"]
		for question in section["questions"]:
			key = answer_key(question["key"], item)
			if not _shown(question, values, item):
				values.pop(key, None)
				continue
			value = values.get(key)
			if value in (None, "", []):
				if require and question.get("required"):
					frappe.throw(_("Please answer: {0}").format(str(question.get("label") or question["key"])))
				continue
			if item is None and question["key"] in ai:  # the closing AI question goes to its own fields
				ai[question["key"]] = value
				continue
			label = str(question.get("label") or question["key"])[:1000]
			for one in value if isinstance(value, list) else [value]:
				text = question["type"] == "text"
				rows.append({"part": part, "question_key": question["key"], "block_item": item, "label": label,
					"value": None if text else str(one)[:255], "value_text": one if text else None})
	return rows, ai["ai_used"], ai["ai_tool"], values


def _clean_value(question, value):
	kind = question["type"]
	options = [option[0] for option in question.get("options") or []]
	if value in (None, "", []):
		return None
	if kind in ("single", "set_choice"):
		return value if isinstance(value, str) and value in options else None
	if kind == "multi":
		value = value if isinstance(value, list) else [value]
		return [one for one in dict.fromkeys(v for v in value if isinstance(v, str)) if one in options] or None
	if kind == "yesno":
		return value if value in ("Yes", "No") else None
	if kind == "scale":
		return str(value) if str(value) in {"1", "2", "3", "4", "5"} else None
	if kind == "number":
		try:
			number = float(value)
		except (TypeError, ValueError):
			return None
		if number != number or number in (float("inf"), float("-inf")):  # NaN, infinity
			return None
		if question.get("min") is not None and number < question["min"]:
			return None
		return str(int(number)) if number.is_integer() else str(number)
	if kind == "date":
		if not isinstance(value, str) or len(value) != 10:
			return None
		try:
			day = getdate(value)
		except Exception:
			return None
		return str(day) if day else None
	if kind == "text":
		if not isinstance(value, str):
			return None
		limit = cint(question.get("max_length")) or MAX_TEXT
		return value.strip()[:limit] or None
	if kind == "reference":
		return value if value in ("read", "skipped") else None
	return None


def write_to_fields(definition, rows):
	"""{(doctype, field): value} of the answered questions that name a standard field to fill."""
	targets = {}
	for question in list(definition.get("questions") or []):
		if question.get("write_to"):
			targets[question["key"]] = tuple(question["write_to"])
	result = {}
	for row in rows:
		if row["question_key"] in targets and not row["block_item"]:
			result[targets[row["question_key"]]] = row["value"] or row["value_text"]
	return result
