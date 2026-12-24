# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Follow-up question sets (#1787): defined in code, one module per set, rendered by one generic page.

A set is a dict::

	{
		"key": "prior_erp_experience", "version": 1, "minutes": 3,
		"title": _lt("..."), "summary": _lt("..."), "intro": _lt("..."),
		"offered": function(configuration) -> bool,  # left out: always; else only when it returns True
		"ai_question": True | False | "last",  # the closing "Did you use an AI assistant?": every part, none, last part
		"minutes": 3,  # the time hint; left out, it is estimated per part from the questions (SECONDS)
		"questions": [{"key", "type", "label", "options": [(value, _lt(label))], "show_if": {key: value or [values]},
			"required", "help", "max_length", "min" and "integer" (number), "write_to": ("Opportunity", "<field>"),
			"heading": _lt("..."), "default_from": "<configuration field>",
			"sum_of": [keys], "sum_message": _lt("... {0} ... {1} ..."),
			"columns": [{"key", "type", "label", "required", "max_length"}], "add_label": _lt("...")}],
		"blocks": {"items": "modules" | "integrations", "order": "level", "per_part": 4, "questions": [...]},
	}

Types: single, multi, scale (1–5), text, yesno, number, date, reference, table, set_choice (kick-off only).
- heading: a lead-in line above the question, e.g. above a group of number questions.
- default_from: the answer starts as the configuration's value of that field (one of CONFIGURATION_FIELDS).
- sum_of (number): on Finish, the answered numbers of these questions must add up to this one; sum_message says
  so, with {0} their sum and {1} this answer. The page shows the same check while the prospect types.
- table: rows of the columns (date, text or number), at most MAX_TABLE_ROWS; a row lacking a required column is
  left out. Each row is one answer row: value = its first column, value_text = the row as JSON.
- options_from (single, multi; not in blocks): the name of an option source (register_options). Its options come
  first, the question's own "options" after them. The page gets the source's current options; saving and the
  digest get all of them, so an option switched off while a page is open still counts (#2341).
- write_to: fills an empty Opportunity or Lead field. A table writes the earliest value of its first column.
  ("Implementation Configuration", <one of CONFIGURATION_FIELDS>) replaces the prospect's own step-1 answer; the
  revision "Sent" (#2269) keeps the original.
With blocks, 4 per part unless per_part says otherwise, the set-level questions show on the last part only; the AI
question on every part, or on the last one with "ai_question": "last". Blocks follow the
configuration's order; with "order": "level" (modules only) the highest target level comes first, ties by the
catalogue complexity of the module's web profile (Critical first), then the configuration's order.

The sets themselves are #1788–#1792 and #2325–#2327; each one adds its module to SET_MODULES. A new set is one file plus
translations.
"""

import importlib
import sys
import json
import math

import frappe
from frappe import _, _lt
from frappe.utils import cint, getdate

TYPES = {"single", "multi", "scale", "text", "yesno", "number", "date", "reference", "table", "set_choice"}
COLUMN_TYPES = {"date", "text", "number"}
MAX_TABLE_ROWS = 10
CONFIGURATION = "Implementation Configuration"
BLOCKS_PER_PART = 4
# Integrations asked about, at most: with one per part, each is a page and possibly a mail of its own. The step-1
# answers keep the full list for Sales.
MAX_INTEGRATIONS = 10
# Translation context of short labels ("Items", "Paper") so they don't replace ERPNext's wording elsewhere.
CONTEXT = "Configurator follow-up"
MAX_TEXT = 2000
# Larger numbers are refused: they would not fit an Int field such as planned_hours_per_week.
MAX_NUMBER = 10**9
# Configuration fields a set may prefill from and correct (default_from, write_to): step-1 answers of the prospect.
CONFIGURATION_FIELDS = {"planned_hours_per_week"}
KICKOFF = "kickoff"
REFERENCE_SET = "reference_reading"  # #1792: listed only with the prospect's consent and a matching reference

# Modules of the question sets, registered on first use (#1788–#1792 and #2325–#2327 add theirs here).
SET_MODULES = [
	"phamos.configurator.followups.kickoff",
	"phamos.configurator.followups.prior_erp_experience",
	"phamos.configurator.followups.commitment_confidence",
	"phamos.configurator.followups.processes_team",
	"phamos.configurator.followups.integrations",
	"phamos.configurator.followups.data_migration",
	"phamos.configurator.followups.reference_reading",
	"phamos.configurator.followups.todays_systems",
	"phamos.configurator.followups.hardware_devices",
	"phamos.configurator.followups.company_facts",
]

_registry = {}
_loaded = False
_option_sources = {}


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
		if question.get("default_from") and question["default_from"] not in CONFIGURATION_FIELDS:
			raise ValueError(f"{key}: a question cannot start from {question['default_from']!r}")
		write_to = tuple(question.get("write_to") or ())
		if write_to and write_to[0] == CONFIGURATION and write_to[1] not in CONFIGURATION_FIELDS:
			raise ValueError(f"{key}: a question cannot change {write_to[1]!r}")
		if question["type"] == "table" and (not question.get("columns")
				or any(column.get("type") not in COLUMN_TYPES for column in question["columns"])):
			raise ValueError(f"{key}: a table needs columns of type date, text or number")
	if any(question.get("options_from") for question in (definition.get("blocks") or {}).get("questions") or []):
		raise ValueError(f"{key}: options_from works only on set-level questions, not in blocks")
	blocks = definition.get("blocks")
	if blocks and blocks.get("items") not in ("modules", "integrations"):
		raise ValueError(f"{key}: blocks need items 'modules' or 'integrations'")
	if blocks and blocks.get("order") and (blocks["order"] != "level" or blocks["items"] != "modules"):
		raise ValueError(f"{key}: blocks can only be ordered by level, and only modules")
	if blocks and "per_part" in blocks and not (isinstance(blocks["per_part"], int) and blocks["per_part"] >= 1):
		raise ValueError(f"{key}: per_part must be a whole number of 1 or more")
	if "offered" in definition and not callable(definition["offered"]):
		raise ValueError(f"{key}: offered must be a function of the configuration")
	if definition.get("ai_question", True) not in (True, False, "last"):
		raise ValueError(f"{key}: ai_question is True, False or 'last'")
	_registry[key] = definition


def unregister(key):
	_registry.pop(key, None)


def register_options(name, source):
	"""An option source for questions with options_from=name: source(row, all_options) -> [(value, label, {extra})].

	all_options False: what a page opened now shows. True: every value an answer may hold, for saving and the digest.
	"""
	if not callable(source):
		raise ValueError(f"option source {name!r} must be a function of (row, all_options)")
	_option_sources[name] = source


def with_options(definition, row, all_options=False):
	"""The definition with the options of its options_from questions filled in for ``row``."""
	if not any(question.get("options_from") for question in definition.get("questions") or []):
		return definition
	questions = []
	for question in definition["questions"]:
		name = question.get("options_from")
		if name:
			if name not in _option_sources:
				raise KeyError(f"{definition.get('key')}: no option source {name!r}")
			question = {**question,
				"options": [*_option_sources[name](row, all_options), *(question.get("options") or [])]}
		questions.append(question)
	return {**definition, "questions": questions}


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


def offered(definition, configuration):
	"""Whether the set applies to this configuration, e.g. integrations only when step 1 lists some."""
	return definition["offered"](configuration) if definition.get("offered") else True


def step1_answers(configuration):
	"""The prospect's step-1 answers (the configuration's JSON), {} when unreadable."""
	answers = frappe.parse_json(configuration.answers or "{}") or {}
	return answers if isinstance(answers, dict) else {}


def ordered_keys(set_order=None):
	"""The sets in the recommended order of Configurator Settings, unknown keys left out, unlisted ones last in the
	order of SET_MODULES (#2325: not alphabetical, so "Today's systems" and "Company facts" really come last).
	Sets of other modules (demo, tests) come after those, in the order they were registered."""
	sets = question_sets()
	listed = [key.strip() for key in (set_order or "").splitlines() if key.strip() in sets]
	rank = {getattr(sys.modules.get(module), "KEY", None): i for i, module in enumerate(SET_MODULES)}
	unlisted = sorted((key for key in sets if key not in listed), key=lambda key: rank.get(key, len(SET_MODULES)))
	return list(dict.fromkeys(listed + unlisted))


# --- items and parts -----------------------------------------------------------------------------------------


def block_items(definition, configuration):
	"""The items the set asks about per block: the configuration's modules or integrations, in its order."""
	blocks = definition.get("blocks")
	if not blocks:
		return []
	if blocks["items"] == "modules":
		rows = [row for row in configuration.modules if row.module]
		if blocks.get("order") == "level":
			complexity = _complexity([row.module for row in rows])
			rows = sorted(rows, key=lambda row: (-cint(row.target_level), -complexity.get(row.module, 0)))
		return [row.module for row in rows]
	integrations = step1_answers(configuration).get("integrations")
	items, seen = [], set()
	for item in integrations if isinstance(integrations, list) else []:
		name = " ".join(item.split())[:140] if isinstance(item, str) else ""
		if name and name.casefold() not in seen:  # "DATEV" and " datev" would share their answer keys
			seen.add(name.casefold())
			items.append(name)
	return items[:MAX_INTEGRATIONS]


COMPLEXITY = {"Low": 1, "Medium": 2, "High": 3, "Critical": 4}


def _complexity(modules):
	"""{module: rank} from the modules' web profiles; the highest when a module has several."""
	ranks = {}
	for module, complexity in frappe.get_all("Module Web Profile", filters={"module": ["in", modules or [""]]},
			fields=["module", "complexity"], as_list=True):
		ranks[module] = max(ranks.get(module, 0), COMPLEXITY.get(complexity, 0))
	return ranks


def _per_part(definition):
	return (definition.get("blocks") or {}).get("per_part") or BLOCKS_PER_PART


def part_count(definition, configuration):
	return max(1, -(-len(block_items(definition, configuration)) // _per_part(definition)))


def items_of_part(definition, configuration, part):
	per_part = _per_part(definition)
	return block_items(definition, configuration)[(part - 1) * per_part: part * per_part]


# --- the questions of one part --------------------------------------------------------------------------------


# Seconds a prospect needs per question, by type: a first guess from survey practice (a closed question takes
# 5–10 seconds, a free text half a minute to a minute, often less as many leave it empty). Questions behind a
# show_if are not counted. To be replaced by the measured median once enough parts are answered.
SECONDS = {"single": 10, "yesno": 5, "scale": 10, "multi": 15, "number": 15, "date": 15, "reference": 15,
	"text": 40, "table": 40, "set_choice": 15}


def part_title(definition, configuration, part, titles=None):
	"""What a part is about, for "Continue now: ..." and the mail subject: its blocks' headings."""
	items = items_of_part(definition, configuration, part)
	return ", ".join(str((titles or {}).get(item, item)) for item in items) or None


def question_count(definition, configuration, part):
	"""The questions a part always shows, without the AI question: for "4 short questions" in the mail subject."""
	parts = part_count(definition, configuration)
	return sum(1 for section in questions_of_part(definition, configuration, part, parts)
		for q in section["questions"] if not q.get("show_if") and q["key"] not in ("ai_used", "ai_tool"))


def minutes_of(definition, configuration, part=None):
	"""The time hint in whole minutes, at least 1: the set's fixed "minutes", else estimated from the questions of
	`part`, or of all parts together when `part` is None (the card that offers the set)."""
	if definition.get("minutes"):
		return cint(definition["minutes"])
	parts = part_count(definition, configuration)
	seconds = 0
	for one in [part] if part else range(1, parts + 1):
		for section in questions_of_part(definition, configuration, one, parts):
			seconds += sum(SECONDS.get(q["type"], 15) for q in section["questions"] if not q.get("show_if"))
	return max(1, round(seconds / 60))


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
	ai = definition.get("ai_question", True)
	if ai and (ai != "last" or part == parts) and definition["key"] != KICKOFF:
		sections.append({"item": None, "title": None, "questions": ai_questions()})
	return sections


def default_value(question, configuration):
	"""The answer a question starts with (default_from), as the page shows it; None without one."""
	field = question.get("default_from")
	if not (field in CONFIGURATION_FIELDS and configuration):
		return None
	value = cint(configuration.get(field))
	return str(value) if value > 0 else None


def render_question(question, item=None):
	"""A question as the page gets it: texts translated (in the current language), no write_to."""
	return {
		"key": question["key"],
		"item": item,
		"type": question["type"],
		"heading": str(question["heading"]) if question.get("heading") else "",
		"label": str(question.get("label") or ""),
		"help": str(question["help"]) if question.get("help") else "",
		"required": bool(question.get("required")),
		"max_length": cint(question.get("max_length")) or (MAX_TEXT if question["type"] == "text" else None),
		"min": question.get("min"),
		"integer": bool(question.get("integer")),
		"sum_of": question.get("sum_of") or None,
		"sum_message": str(question["sum_message"]) if question.get("sum_message") else "",
		"add_label": str(question["add_label"]) if question.get("add_label") else "",
		"columns": [{"key": column["key"], "type": column["type"], "label": str(column.get("label") or ""),
			"required": bool(column.get("required")), "max_length": cint(column.get("max_length")) or None}
			for column in question.get("columns") or []] or None,
		"show_if": question.get("show_if") or None,
		"options": [{"value": value, "label": str(label), **(extra[0] if extra else {})}
			for value, label, *extra in question.get("options") or []],
		"reference": question.get("reference"),
	}


def answer_key(key, item=None):
	return f"{key}|{item}" if item else key


def _shown(question, values, item):
	for key, allowed in (question.get("show_if") or {}).items():
		value = values.get(answer_key(key, item), values.get(key))
		allowed = allowed if isinstance(allowed, list) else [allowed]
		# a multi answer is a list: one of its options is enough
		if not any(one in allowed for one in (value if isinstance(value, list) else [value])):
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
				if question["type"] == "table":
					first = one.get(question["columns"][0]["key"])
					rows.append({"part": part, "question_key": question["key"], "block_item": item, "label": label,
						"value": str(first)[:255] if first is not None else None,
						"value_text": json.dumps(one, ensure_ascii=False, sort_keys=True)})
					continue
				text = question["type"] == "text"
				rows.append({"part": part, "question_key": question["key"], "block_item": item, "label": label,
					"value": None if text else str(one)[:255], "value_text": one if text else None})
	if require:
		check_sums(sections, values)
	return rows, ai["ai_used"], ai["ai_tool"], values


def check_sums(sections, values):
	"""sum_of: the answered parts must add up to the total (both answered); otherwise the question's message."""
	for section in sections:
		item = section["item"]
		for question in section["questions"]:
			total = values.get(answer_key(question["key"], item))
			if not question.get("sum_of") or total is None:
				continue
			parts = [values.get(answer_key(key, item)) for key in question["sum_of"]]
			if any(one is None for one in parts):
				continue
			added = sum(float(one) for one in parts)
			if abs(added - float(total)) > 0.001:
				message = question.get("sum_message") or _("{0}: the parts add up to {1}, not {2}.").format(
					str(question.get("label") or question["key"]), "{0}", "{1}")
				frappe.throw(str(message).format(_number(added), _number(float(total))))


def _number(value):
	return str(int(value)) if float(value).is_integer() else str(value)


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
		if number != number or abs(number) > MAX_NUMBER:  # NaN, infinity, or too large for an Int field
			return None
		if question.get("min") is not None and number < question["min"]:
			return None
		if question.get("integer"):
			number = float(math.floor(number + 0.5))  # whole numbers, half up (2.5 → 3), e.g. hours for an Int field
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
		return value if value in {option[0] for option in question.get("options") or []} else None
	if kind == "table":
		return _clean_table(question, value)
	return None


def _clean_table(question, value):
	"""The rows that have every required column, each column checked like a question of its type."""
	if not isinstance(value, list):
		return None
	rows = []
	for raw in value[:MAX_TABLE_ROWS]:
		if not isinstance(raw, dict):
			continue
		row = {}
		for column in question["columns"]:
			cell = _clean_value(column, raw.get(column["key"]))
			if cell is not None:
				row[column["key"]] = cell
		if row and all(column["key"] in row for column in question["columns"] if column.get("required")):
			rows.append(row)
	return rows or None


def write_to_fields(definition, rows):
	"""{(doctype, field): value} of the answered questions that name a standard field to fill."""
	targets, tables = {}, set()
	for question in list(definition.get("questions") or []):
		if question.get("write_to"):
			targets[question["key"]] = tuple(question["write_to"])
			if question["type"] == "table":
				tables.add(question["key"])
	result = {}
	for row in rows:
		if row["question_key"] in targets and not row["block_item"]:
			target, value = targets[row["question_key"]], row["value"] or row["value_text"]
			if row["question_key"] in tables and result.get(target) and value:
				value = min(result[target], value)  # the earliest date of the table
			result[target] = value
	return result
