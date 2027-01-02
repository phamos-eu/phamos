# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The page "Estimating" in the Personal Cockpit (#2571).

Every function works for the session user's own active Employee. The page must not tell which project it is: no
company, contact, comment, free text or name of an integration leaves this file, nor the configuration's name.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime

from phamos.cockpits.workdays import _employee
from phamos.configurator import estimate_rounds
from phamos.configurator.doctype.estimate_round.estimate_round import PAST
from phamos.configurator.estimates import (
	CONFIGURATION,
	ESTIMATE,
	ROUND,
	check_enabled,
	describe,
	estimates_enabled,
	insert_estimate,
)
from phamos.configurator.estimators import names_shown
from phamos.configurator.ranges import MODULE, lines_of


@frappe.whitelist()  # the cockpit calls everything as POST
def get_page():
	"""{enabled, has_employee, names_shown, round, results}: the round to answer, and the user's own past ones."""
	page = {"enabled": estimates_enabled(), "has_employee": bool(_employee(frappe.session.user))}
	if not (page["enabled"] and page["has_employee"]):
		return page
	results = _results()
	return {**page, "names_shown": names_shown(), "round": _round_to_answer([row["round"] for row in results]),
		"results": results}


@frappe.whitelist(methods=["POST"])
def save(round, lines, told_name_is_shown=False):
	"""Save the user's estimate and return how it compares: a row of ``results``.

	``lines``: [{line_type, module, hours_from, hours_to}]; a line without hours is skipped."""
	check_enabled()
	if not _employee(frappe.session.user):
		frappe.throw(_("Only employees can estimate."), frappe.PermissionError)
	if frappe.db.get_value(ROUND, round, "kind") != PAST:
		frappe.throw(_("This round is closed."))
	# The employee was checked above; the estimate itself checks the round and who worked on the project.
	estimate = insert_estimate(round, lines, told_name_is_shown, ignore_permissions=True)
	return next(row for row in _results() if row["round"] == estimate.round)


def _round_to_answer(answered):
	"""The open round of a past project that ends first: {round, closes_on, worked_on_it, size, lines}, or None."""
	rows = frappe.get_all(ROUND, filters={"kind": PAST, "status": "Open", "closes_on": [">", now_datetime()],
		"configuration": ["is", "set"], "name": ["not in", answered or [""]]},
		fields=["name", "configuration", "closes_on"], order_by="closes_on asc, name asc")
	rows = [(estimate_rounds.worked_on(row.configuration, frappe.session.user), row) for row in rows]
	if not rows:
		return None
	# one the user can answer, if there is any
	worked_on, row = min(rows, key=lambda entry: entry[0])
	result = {"round": row.name, "closes_on": str(row.closes_on), "worked_on_it": worked_on}
	if worked_on:
		return result
	lines = lines_of(frappe.get_doc(CONFIGURATION, row.configuration))
	size = next((line.size_class for line in lines if line.size_class), None)
	return {**result, "size": _(size) if size else None,
		"lines": [{"line_type": line.line_type, "module": line.module, **describe(line)} for line in lines]}


def _results():
	"""The user's own estimates of past projects with the real hours, newest first."""
	estimates = frappe.get_all(ESTIMATE, filters={"user": frappe.session.user}, order_by="creation desc",
		fields=["name", "round", "all_lines", "creation"])
	rounds = {row.name: row.configuration for row in frappe.get_all(ROUND, filters={"kind": PAST,
		"name": ["in", [row.round for row in estimates] or [""]]}, fields=["name", "configuration"])}
	results = []
	for estimate in estimates:
		if estimate.round not in rounds:
			continue
		lines = frappe.get_all("Estimate Line", filters={"parent": estimate.name, "parenttype": ESTIMATE},
			fields=["line_type", "module", "target_level", "hours_from", "hours_to"], order_by="idx asc")
		configuration = rounds[estimate.round]
		real = estimate_rounds.real_hours(frappe.get_doc(CONFIGURATION, configuration)) if configuration else None
		results.append({
			"round": estimate.round,
			"estimated_on": str(getdate(estimate.creation)),
			"modules": [describe(line)["title"] for line in lines if line.line_type == MODULE],
			"hours_from": flt(sum(line.hours_from for line in lines), 1),
			"hours_to": flt(sum(line.hours_to for line in lines), 1),
			# with a skipped line, the own total is not for the whole project
			"complete": bool(cint(estimate.all_lines)),
			"real_hours": None if real is None else flt(real, 1),
		})
	return results
