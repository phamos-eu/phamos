# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Estimating a configuration, and its range on the form (#2570).

Everyone's estimate is for themselves only, System Managers included: what others see are ranges and counts from three
people on (ranges.py). The one exception is estimators.py: names for the Implementation team, behind a switch of its own. Off until someone ticks "Estimates Enabled" in Configurator Settings.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from phamos.configurator.estimators import may_see_names, names_shown
from phamos.configurator.ranges import (
	ANSWER_LINES,
	FIGURES,
	INTEGRATIONS,
	MODULE,
	calculate,
	lines_of,
)
from phamos.configurator.summary import CHOICE_LABELS

CONFIGURATION = "Implementation Configuration"
ROUND = "Estimate Round"
ESTIMATE = "Estimate"


def estimates_enabled():
	return bool(cint(frappe.db.get_single_value("Configurator Settings", "estimates_enabled")))


def check_enabled():
	if not estimates_enabled():
		frappe.throw(_("Estimates are switched off in the Configurator Settings."))


# --- who may read an estimate (hooks.py) ----------------------------------------------------------------------


def estimate_query(user=None):
	user = user or frappe.session.user
	return "" if user == "Administrator" else f"`tabEstimate`.`user` = {frappe.db.escape(user)}"


def estimate_line_query(user=None):
	user = user or frappe.session.user
	if user == "Administrator":
		return ""
	return f"`tabEstimate Line`.`parent` in (select `name` from `tabEstimate` where `user` = {frappe.db.escape(user)})"


def estimate_has_permission(doc, ptype=None, user=None):
	# A new estimate has no user yet; Estimate.before_insert sets the one who is logged in.
	return ptype == "create" or (user or frappe.session.user) in ("Administrator", doc.user)


# --- rounds -----------------------------------------------------------------------------------------------------


def open_round(configuration):
	"""The open round of a configuration as {name, closes_on}, or None. A round past its end counts as closed."""
	return frappe.db.get_value(ROUND, {"configuration": configuration, "status": "Open",
		"closes_on": [">", now_datetime()]}, ["name", "closes_on"], as_dict=True)


def is_open(name):
	return bool(frappe.db.exists(ROUND, {"name": name, "status": "Open", "closes_on": [">", now_datetime()],
		"configuration": ["is", "set"]}))


def rounds_to_answer():
	"""The open rounds the user hasn't estimated in yet: [name]. Their estimates must not lead the user."""
	open_rounds = frappe.get_all(ROUND, filters={"status": "Open", "closes_on": [">", now_datetime()],
		"configuration": ["is", "set"]}, pluck="name")
	if not open_rounds:
		return []
	answered = frappe.get_all(ESTIMATE, filters={"round": ["in", open_rounds], "user": frappe.session.user},
		pluck="round")
	return [name for name in open_rounds if name not in answered]


def _has_estimated(round_):
	return bool(round_ and frappe.db.exists(ESTIMATE, {"round": round_.name, "user": frappe.session.user}))


def _worked_on(configuration):
	from phamos.configurator.estimate_rounds import worked_on

	return worked_on(configuration, frappe.session.user)


def _may_estimate(round_, configuration):
	# The button on the form is for those who may open a round; everyone else has the page in the Personal Cockpit.
	return (not _has_estimated(round_) and not _worked_on(configuration)
		and all(frappe.has_permission(d, "create") for d in (ROUND, ESTIMATE)))


# --- the configuration form -----------------------------------------------------------------------------------


@frappe.whitelist(methods=["GET"])
def get_range(configuration):
	"""The range of a configuration, line by line in the reader's language, for the form."""
	doc = frappe.get_doc(CONFIGURATION, configuration)
	doc.check_permission("read")
	if not estimates_enabled():
		return {"enabled": False}
	round_ = open_round(doc.name)
	result = {"enabled": True, "can_estimate": _may_estimate(round_, doc.name),
		"open_until": str(round_.closes_on) if round_ else None}
	# Who still has to estimate must not be led by the others.
	if round_ and not _has_estimated(round_):
		return {**result, "hidden": True}

	felt = {row.module: cint(row.felt_depth) for row in doc.modules}
	calculated = calculate(lines_of(doc))
	return {
		**result,
		"lines": [{**describe(line, felt), **_hours(line), "source": _source(line), "notes": _notes(line)}
			for line in calculated.lines],
		"total": _hours(calculated),
		"incomplete": calculated.incomplete,
		"unclear": calculated.unclear,
		"can_see_names": may_see_names(),
	}


@frappe.whitelist(methods=["GET"])
def get_lines(configuration):
	"""The lines to estimate, without any figure of others."""
	check_enabled()
	doc = frappe.get_doc(CONFIGURATION, configuration)
	doc.check_permission("read")
	lines = lines_of(doc)
	felt = {row.module: cint(row.felt_depth) for row in doc.modules}
	size = next((line.size_class for line in lines if line.size_class), None)
	return {"size": _(size) if size else None, "names_shown": names_shown(),
		"lines": [{"line_type": line.line_type, "module": line.module, **describe(line, felt)} for line in lines]}


@frappe.whitelist(methods=["POST"])
def save_estimate(configuration, lines, told_name_is_shown=False):
	"""Save the estimate of the logged-in user; opens a round when none is open.

	``lines``: [{line_type, module, hours_from, hours_to}]; a line without hours is skipped.
	``told_name_is_shown``: the dialog said that the Implementation team sees the name."""
	doc = frappe.get_doc(CONFIGURATION, configuration)
	doc.check_permission("read")
	lines = _parse_lines(lines)
	# Both inserts check the user's own rights.
	round_ = open_round(doc.name) or frappe.get_doc({"doctype": ROUND, "configuration": doc.name}).insert()
	insert_estimate(round_.name, lines, told_name_is_shown)


def _parse_lines(lines):
	lines = frappe.parse_json(lines)
	if not isinstance(lines, list) or not all(isinstance(line, dict) for line in lines):
		frappe.throw(_("Please check the hours."))
	for line in lines:
		if (line.get("hours_from") in (None, "")) != (line.get("hours_to") in (None, "")):
			frappe.throw(_("Enter both numbers of a line, or leave both empty."))
	return lines


def insert_estimate(round_, lines, told_name_is_shown=False, ignore_permissions=False):
	"""The estimate of the logged-in user. Everything but the hours comes from the configuration (estimate.py)."""
	estimate = frappe.get_doc({"doctype": ESTIMATE, "round": round_, "lines": [
		{key: line.get(key) for key in ("line_type", "module", "hours_from", "hours_to")} for line in _parse_lines(lines)]})
	estimate.flags.told_name_is_shown = cint(told_name_is_shown)
	return estimate.insert(ignore_permissions=ignore_permissions)


def describe(line, felt=None):
	"""What a line is called, and what it is estimated for; ``felt``: {module: felt depth}, to show that too."""
	if line.line_type == MODULE:
		title = frappe.db.get_value("Implementation Module", line.module, "module_name") or line.module
		detail = [_("Level {0}").format(line.target_level)]
		if felt and felt.get(line.module):
			detail.append(_("Felt depth {0}/10").format(felt[line.module]))
		return {"title": _(title), "detail": ", ".join(detail)}
	detail = None
	if line.line_type in ANSWER_LINES:
		detail = _(CHOICE_LABELS[ANSWER_LINES[line.line_type]][line.option]) if line.option else _("Not answered")
	elif line.line_type == INTEGRATIONS:
		detail = str(line.quantity)
	return {"title": _(line.line_type), "detail": detail}


def _hours(row):
	return {key: None if row[key] is None else flt(row[key], 1) for key in FIGURES}


def _source(line):
	if line.hours_from is not None:
		return _("Estimated, {0} people").format(line.people)
	return _("No estimate yet")


def _notes(line):
	notes = [_("Usually needs {0}, not chosen").format(
		_(frappe.db.get_value("Implementation Module", dep.module, "module_name") or dep.module)) for dep in line.missing]
	if "size" in line.unknown:
		notes.append(_("Number of users not known"))
	if line.waits:
		notes.append(_("Needs a range for every module"))
	if line.wide:
		notes.append(_("Wide range"))
	return notes
