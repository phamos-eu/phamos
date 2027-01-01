# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""What a prospect configured, as plain texts in the configuration's language (#2247).

One source for the print format "Configuration Summary", the summary page behind the mailed link and the
mail itself. Every value here is plain text: the templates escape it (jinja in print formats and www pages
does not escape on its own), and most of it was typed by an anonymous visitor.
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate

from phamos.configurator.doctype.implementation_configuration.implementation_configuration import (
	PRIORITY_KEYS,
	_parse_json,
)

LANGUAGES = ("en", "de")

# Free answers of the configurator page (Implementation Configuration.answers), by group. A group may also be
# an object of its own ({"operation": {"migration": …}}); both shapes are read.
OPERATION_ANSWERS = {
	"migration": "Data migration",
	"integrations": "Interfaces to other systems",
	"training": "User training",
}
# Answers chosen from a list are stored as keys; these are the words the page shows for them
# (spa_shared/configurator/screens.js). Anything else, such as an older free text, is shown as it is.
CHOICE_LABELS = {
	"migration": {
		"none": "Nothing, we start fresh",
		"master_data": "Master data",
		"open_items": "Master data and open invoices and orders",
		"history": "Everything, including past years",
	},
	"training": {
		"none": "No training needed",
		"key_users": "Key users",
		"all_users": "Everyone who will use the system",
	},
}
WISH_ANSWERS = {
	# The page asks "What do you do differently from others in your industry?"
	"different": "Different from others",
	"challenge": "Biggest challenge",
	"wish": "Wishes",
}

# Questions a visitor may skip, for the list of skipped ones; unknown keys are shown as they are.
QUESTION_LABELS = {
	"main_interest": "Main interest",
	"used_erpnext_before": "Used ERPNext before",
	"modules": "Modules",
	"apps": "Add-ons and apps",
	"number_of_users": "Number of users",
	"hosting": "Hosting",
	"sla": "Support agreement (SLA)",
	"start_date": "Start date",
	"go_live_target": "Go-live target",
	"special_dates": "Dates to know",
	"planned_hours_per_week": "Planned hours per week",
	"priority_order": "Priorities",
	"budget_range": "Budget range",
	**OPERATION_ANSWERS,
	**WISH_ANSWERS,
}

MAX_TEXT = 2000


def language_of(doc):
	return _supported(doc.get("language"))


def _supported(lang):
	lang = (lang or "en").split("-")[0].lower()
	return lang if lang in LANGUAGES else "en"


def configurator_summary(doc, lang=None):
	"""Sections of the summary of an Implementation Configuration, translated into its language, or into `lang`
	for a reader at phamos (#2561).

	Exposed to jinja (hooks ``jinja``) for the print format; takes the document, never a name, so a template
	only shows what it already has.
	"""
	if not isinstance(doc, frappe.model.document.Document) or doc.doctype != "Implementation Configuration":
		raise TypeError("configurator_summary expects an Implementation Configuration document")
	lang = _supported(lang) if lang else language_of(doc)

	def t(text):
		return _(text, lang=lang)

	def date(value):
		return getdate(value).strftime("%d.%m.%Y" if lang == "de" else "%Y-%m-%d") if value else None

	answers = _parse_json(doc.answers, "answers") or {}
	answers = answers if isinstance(answers, dict) else {}
	skipped = _parse_json(doc.skipped, "skipped") or []

	modules = []
	for row in doc.modules:
		title = frappe.db.get_value("Implementation Module", row.module, "module_name") or row.module
		# No target level: step 1 doesn't ask it, the consultant sets it (#2375).
		modules.append(frappe._dict(
			title=t(title),
			# the customer's felt depth (#2381), "7/10". An Int column reads 0 for rows from before it existed, and a
			# chosen module never has depth 0, so 0 means "not given" and shows nothing.
			depth=f"{cint(row.felt_depth)}/10" if cint(row.felt_depth) else "",
			go_live=date(row.go_live_date),
			comments=_text(row.comments),
		))

	priorities = [t(PRIORITY_KEYS[key]) for key in (doc.priority_order or "").split(",") if key in PRIORITY_KEYS]
	time = [
		(t("Start date"), date(doc.start_date)),
		(t("Go-live target"), date(doc.go_live_target)),
		(t("Dates to know"), _special_dates(answers.get("special_dates"), date)),
		(t("Planned hours per week"), str(cint(doc.planned_hours_per_week)) if doc.planned_hours_per_week else None),
		(t("Priorities"), " > ".join(priorities) if priorities else None),
		(t("Budget range"), t(doc.budget_range) if doc.budget_range else None),
	]
	operation = [
		(t("Number of users"), str(cint(doc.number_of_users)) if doc.number_of_users else None),
		(t("Hosting"), _item_name(doc.hosting) or _undecided(answers, skipped, "hosting", t)),
		(t("Support agreement (SLA)"), _item_name(doc.sla) or _undecided(answers, skipped, "sla", t)),
		*[(t(label), _answer(answers, "operation", key, t)) for key, label in OPERATION_ANSWERS.items()],
	]
	wishes = [(t(label), _answer(answers, "wishes", key, t)) for key, label in WISH_ANSWERS.items()]
	needs = [
		(t("Main interest"), t(doc.main_interest) if doc.main_interest else None),
		(t("Used ERPNext before"), t(doc.used_erpnext_before) if doc.used_erpnext_before else None),
	]

	return frappe._dict(
		lang=lang,
		title=t("Your configuration"),
		reference=doc.name,
		contact=[row for row in ((t("Name"), _text(doc.contact_name)), (t("Company"), _text(doc.company_name)),
			(t("Email"), _text(doc.contact_email))) if row[1]],
		sent_on=date(doc.submitted_on),
		needs=[row for row in needs if row[1]],
		modules=modules,
		modules_go_live=any(m.go_live for m in modules),
		modules_depth=any(m.depth for m in modules),
		# apps the catalog doesn't list, typed by the visitor (#2377)
		other_apps=_answer(answers, "apps", "other_apps", t),
		operation=[row for row in operation if row[1]],
		time=[row for row in time if row[1]],
		wishes=[row for row in wishes if row[1]],
		skipped=[t(QUESTION_LABELS[key]) if key in QUESTION_LABELS else _text(key) for key in skipped
			if isinstance(key, str)],
		labels=frappe._dict(
			sent_on=t("Sent on"), reference=t("Reference"), contact=t("Contact"), needs=t("What you need"),
			modules=t("Modules"), depth=t("Felt depth"), live_by=t("Live by"), other_apps=t("Other apps"), no_modules=t("No modules chosen yet."),
			operation=t("Hosting and operation"), time=t("Time and budget"), wishes=t("Your wishes"),
			skipped=t("Questions you skipped"), next_steps=t("Next steps"),
		),
		next_steps=[
			t("We will look at your configuration and prepare your quotation."),
			t("We send you follow-up questions by e-mail only after you confirm them on your online summary."),
		],
	)


def _special_dates(value, date):
	"""The dates to know in one line: rows {date, label} of the page, or an older free text."""
	if isinstance(value, str):
		return _text(value) or None
	if not isinstance(value, list):
		return None
	parts = []
	for row in value:
		if not isinstance(row, dict):
			continue
		try:
			day = date(row.get("date")) if row.get("date") else None
		except Exception:
			day = None  # not a date: the label still counts
		label = _text(row.get("label"))
		if day or label:
			parts.append(": ".join(filter(None, (day, label))))
	return _text("; ".join(parts)) or None


def _undecided(answers, skipped, key, t):
	""""Not decided yet" when the visitor chose that row for hosting or support (#2378): the key is in
	`unknown` but not skipped. "I don't know" skips the question too, and is listed with the skipped ones."""
	unknown = answers.get("unknown") if isinstance(answers.get("unknown"), list) else []
	return t("Not decided yet") if key in unknown and key not in skipped else None


def _item_name(item):
	return (frappe.db.get_value("Item", item, "item_name") or item) if item else None


def _answer(answers, group, key, t):
	value = answers.get(key)
	if value in (None, "", [], {}) and isinstance(answers.get(group), dict):
		value = answers[group].get(key)
	if isinstance(value, str) and value in CHOICE_LABELS.get(key, {}):
		return t(CHOICE_LABELS[key][value])
	return _plain(value, t)


def _plain(value, t):
	"""A free answer (text, yes/no, list or object) as one line of text."""
	if value in (None, "", [], {}):
		return None
	if isinstance(value, bool):
		return t("Yes") if value else t("No")
	if isinstance(value, (list, tuple)):
		return _text(", ".join(filter(None, (_plain(v, t) for v in value))))
	if isinstance(value, dict):
		return _text("; ".join(f"{k}: {v}" for k, v in ((k, _plain(v, t)) for k, v in value.items()) if v))
	return _text(value)


def _text(value):
	text = str(value or "").strip()
	return text[:MAX_TEXT] + "…" if len(text) > MAX_TEXT else text
