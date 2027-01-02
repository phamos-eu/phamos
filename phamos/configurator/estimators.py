# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Who estimated what on a configuration (#2586), for the Implementation team, to ask why somebody is far off.

The only place that gives out names of estimators. The records stay private (estimates.py), so everything is checked
here: the role, the switch in Configurator Settings, and that the reader has estimated in an open round first. Who was
not told beforehand that the team sees the name (Estimate.name_shown) stays without one.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from phamos.configurator.ranges import INTEGRATIONS, calculate, lines_of

TEAM = "phamos Implementation"
# An estimate is far off when its middle is more than this many times the middle of the range, or less than one such
# part of it. An assumption, to be checked with real estimates.
FAR_OFF = 2


def names_shown():
	return bool(cint(frappe.db.get_single_value("Configurator Settings", "show_estimator_names")))


def may_see_names():
	return names_shown() and TEAM in frappe.get_roles()


@frappe.whitelist(methods=["GET"])
def who_estimated(configuration):
	"""Everyone's latest estimate of a configuration, side by side: {people: [name or None], lines, totals, left_out}.

	Each line has the middle of the range and ``estimates``, one entry per person: {hours_from, hours_to, far_off} or
	None. ``left_out``: some estimates were made before the configuration changed and don't fit its lines."""
	from phamos.configurator.estimates import _describe, _has_estimated, check_enabled, open_round

	check_enabled()
	if not may_see_names():
		frappe.throw(_("Only the Implementation team can see who estimated what."), frappe.PermissionError)
	doc = frappe.get_doc("Implementation Configuration", configuration)
	doc.check_permission("read")
	round_ = open_round(doc.name)
	if round_ and not _has_estimated(round_):
		frappe.throw(_("You see the range once you have estimated, or when the round is over."), frappe.PermissionError)

	estimates = _latest_estimates(doc.name)
	lines = calculate(lines_of(doc)).lines
	felt = {row.module: cint(row.felt_depth) for row in doc.modules}
	given = {(row.parent, _same(row)): row for row in _estimate_lines(estimates)}
	table = [{**_describe(line, felt), "hours_from": _round(line.hours_from), "hours_to": _round(line.hours_to),
		"estimates": [_cell(line, given.pop((estimate.name, _same(line)), None)) for estimate in estimates]}
		for line in lines]
	# a column for everybody with at least one line that still fits
	shown = [index for index in range(len(estimates)) if any(line["estimates"][index] for line in table)]
	for line in table:
		line["estimates"] = [line["estimates"][index] for index in shown]
	return {
		"people": [_name(estimates[index]) for index in shown],
		"lines": table,
		"totals": [{key: _round(sum(cell[key] for line in table if (cell := line["estimates"][column])))
			for key in ("hours_from", "hours_to")} for column in range(len(shown))],
		"left_out": bool(given),
	}


def _latest_estimates(configuration):
	"""The latest estimate of every person, those with a name first."""
	rounds = frappe.get_all("Estimate Round", filters={"configuration": configuration}, pluck="name")
	if not rounds:
		return []
	# get_all skips the permissions of Estimate on purpose: who_estimated has checked who asks.
	latest = {row.user: row for row in frappe.get_all("Estimate", filters={"round": ["in", rounds]},
		fields=["name", "user", "name_shown"], order_by="creation asc, name asc")}
	# without a name: in the order of the random record names, so the order doesn't tell who it is
	return sorted(latest.values(), key=lambda row: (not row.name_shown, _name(row) or "", row.name))


def _estimate_lines(estimates):
	if not estimates:
		return []
	return frappe.get_all("Estimate Line", filters={"parenttype": "Estimate", "parent": ["in", [e.name for e in estimates]]},
		fields=["parent", "line_type", "module", "target_level", "size_class", "option", "quantity", "hours_from", "hours_to"])


def _name(estimate):
	return (frappe.utils.get_fullname(estimate.user) or estimate.user) if estimate.name_shown else None


def _same(line):
	"""What a line is estimated for. Only estimates of the same thing are compared, as in the range."""
	return (line.line_type, line.module or None, cint(line.target_level), line.size_class or None, line.option or None)


def _cell(line, row):
	if not row:
		return None
	# as in the range: hours per integration, times the integrations there are now
	factor = cint(line.quantity) / max(cint(row.quantity), 1) if line.line_type == INTEGRATIONS else 1
	low, high = row.hours_from * factor, row.hours_to * factor
	return {"hours_from": _round(low), "hours_to": _round(high), "far_off": _far_off(low + high, line)}


def _far_off(both, line):
	"""``both``: optimistic and conservative hours added up. Without a range (fewer than three people) nobody is far off."""
	if line.hours_from is None:
		return False
	middle = line.hours_from + line.hours_to
	return both > FAR_OFF * middle or both * FAR_OFF < middle


def _round(hours):
	return None if hours is None else flt(hours, 1)
