# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The follow-up digest (#1793): what the prospect answered, on one page, for Sales.

`render(configuration)` lists the prospect's ranking, the order in which they chose the sets, then every answered
part with its timings, the AI note and the answers; the reading set also names its reference. Sets not answered
close the page with their status. It is used by the "all answered" mail to the sales contact, the Comment on the
Opportunity when the chain completes, and the Sales Cockpit band (`render_row` for one part).

Each part is shown in the prospect's language, as they saw it: the question texts are the ones stored on the
answer rows, option values are turned into the option labels of that language. Signals only, no verdict.
"""

import json

import frappe
from frappe import _
from frappe.translate import print_language
from frappe.utils import escape_html, flt, format_datetime

from phamos.configurator.followups import CONTEXT, KICKOFF, REFERENCE_SET, get_set, part_title, with_options

DOCTYPE = "Configurator Follow-up"
PRIORITY_LABELS = {"time": "Time", "budget": "Budget", "scope": "Scope"}


def render(configuration):
	"""One HTML page with every answered part of the configuration's chain."""
	from phamos.configurator.followups.engine import _config

	config = _config(configuration)
	rows = [frappe.get_doc(DOCTYPE, name) for name in frappe.get_all(DOCTYPE,
		filters={"configuration": config.name}, pluck="name", order_by="sequence asc, part asc")]
	with print_language("en" if config.language == "en" else "de"):
		html = [f"<h3>{escape_html(config.company_name or config.contact_name or config.name)}</h3>"]
		ranking = ranking_label(config.priority_order)
		if ranking:
			html.append(_line(_("Ranking"), ranking))
		order = chosen_order(rows)
		if order:
			html.append(_line(_("Chosen order"), " › ".join(order)))
		answered = [row for row in rows if row.status == "Completed" and row.question_set != KICKOFF]
		for row in answered:
			html.append(_row_html(row, config))
		if not answered:
			html.append(f"<p>{escape_html(_('No questions answered yet.'))}</p>")
		others = [row for row in rows if row.status != "Completed" and row.question_set != KICKOFF]
		if others:
			items = "".join(f"<li>{escape_html(_title(row, config))}: {escape_html(_(row.status))}"
				f"{escape_html(' (' + row.skip_reason + ')') if row.skip_reason else ''}</li>" for row in others)
			html.append(f"<p><b>{escape_html(_('Not answered'))}</b></p><ul>{items}</ul>")
	return "\n".join(html)


def render_row(row):
	"""One part's answers, as in the digest."""
	from phamos.configurator.followups.engine import _config

	row = frappe.get_doc(DOCTYPE, row) if isinstance(row, str) else row
	config = _config(row.configuration)
	with print_language("en" if config.language == "en" else "de"):
		return _row_html(row, config)


def ranking_label(priority_order):
	""""time,budget,scope" → "Time › Budget › Scope", translated."""
	keys = [key.strip() for key in (priority_order or "").split(",") if key.strip() in PRIORITY_LABELS]
	return " › ".join(_(PRIORITY_LABELS[key], context=CONTEXT) for key in keys)


def chosen_order(rows):
	"""The set titles in the order they were sent, each once; the kick-off and sets never sent left out."""
	titles = []
	for row in rows:
		if row.question_set == KICKOFF or row.status == "Planned" or not get_set(row.question_set):
			continue
		title = str(get_set(row.question_set).get("title") or row.question_set)
		if title not in titles:
			titles.append(title)
	return titles


def _title(row, config):
	definition = get_set(row.question_set)
	title = str((definition or {}).get("title") or row.question_set)
	if row.part_count > 1:
		about = part_title(definition, config, row.part, _module_titles()) if definition else None
		title += " · " + _("part {0} of {1}").format(row.part, row.part_count) + (f": {about}" if about else "")
	return title


def _row_html(row, config):
	facts = []
	if row.sent_on:
		facts.append(_("Sent {0}").format(format_datetime(row.sent_on)))
	if row.completed_on:
		facts.append(_("answered {0}").format(format_datetime(row.completed_on)))
	if row.response_hours:
		facts.append(_("after {0} h").format(flt(row.response_hours, 1)))
	if row.ai_used:
		facts.append(_("AI assistant: {0}").format(_(row.ai_used)) + (f" ({row.ai_tool})" if row.ai_tool else ""))
	html = [f"<h4>{escape_html(_title(row, config))}</h4>", f"<p><small>{escape_html(' · '.join(facts))}</small></p>"]
	if row.question_set == REFERENCE_SET and row.reference:
		html.append(_line(_("Reference"), _reference_title(row.reference)))
	labels = _option_labels(row)
	columns = _columns(row)
	groups = {}
	for answer in row.answers:
		groups.setdefault(answer.block_item or "", {}).setdefault((answer.question_key, answer.label), []).append(
			_value(answer, labels.get(answer.question_key, {}), columns.get(answer.question_key)))
	titles = _module_titles()
	for item, questions in groups.items():
		if item:
			html.append(f"<p><b>{escape_html(titles.get(item, item))}</b></p>")
		html.append("<ul>" + "".join(f"<li>{escape_html(label or key)}: {escape_html(', '.join(values))}</li>"
			for (key, label), values in questions.items()) + "</ul>")
	if not row.answers:
		html.append(f"<p>{escape_html(_('No answers.'))}</p>")
	return "\n".join(html)


def _value(answer, labels, order=None):
	if answer.value_text is not None and answer.value is not None:  # a table row: its columns
		try:
			cells = json.loads(answer.value_text)
		except ValueError:
			return answer.value
		if not isinstance(cells, dict):
			return answer.value
		# The stored row is sorted by key; show it in the table's column order (#2325).
		keys = [key for key in order or () if key in cells] + [key for key in cells if key not in (order or ())]
		return " · ".join(str(cells[key]) for key in keys if cells[key] not in (None, ""))
	if answer.value_text is not None:
		return answer.value_text
	return str(labels.get(answer.value, answer.value or ""))


def _option_labels(row):
	"""{question_key: {value: label}} in the current language; options_from questions with all their options."""
	import phamos.configurator.followups.engine  # noqa: F401 (registers the "reference" option source)

	definition = get_set(row.question_set)
	if not definition:
		return {}
	definition = with_options(definition, row, all_options=True)
	questions = [*definition.get("questions", []), *(definition.get("blocks") or {}).get("questions", [])]
	return {q["key"]: {value: label for value, label, *_extra in q.get("options") or []} for q in questions}


def _columns(row):
	"""{question_key: [column keys]} of the set's table questions, in their order."""
	definition = get_set(row.question_set) or {}
	questions = [*definition.get("questions", []), *(definition.get("blocks") or {}).get("questions", [])]
	return {q["key"]: [column["key"] for column in q["columns"]] for q in questions if q.get("columns")}


def _reference_title(name):
	"""The reference as the prospect saw it (its public, anonymised title), with its page."""
	from phamos.configurator.followups.engine import reference_card

	card = reference_card(name, frappe.local.lang)
	return f"{card['title']} ({card['url']})" if card else name


def _module_titles():
	return dict(frappe.get_all("Implementation Module", fields=["name", "module_name"], as_list=True))


def _line(label, value):
	return f"<p><b>{escape_html(label)}:</b> {escape_html(value)}</p>"
