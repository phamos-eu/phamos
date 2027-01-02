# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""What the colleagues' estimates say about every module (#2588), for every employee.

The figures come from the same function as the range on a configuration. No names, and no hours below three people:
such a row only shows how many people estimated, so everybody sees where estimates are missing.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from phamos.configurator.estimates import estimates_enabled, rounds_to_answer
from phamos.configurator.ranges import (
	ANSWER_LINES,
	DATA,
	FIGURES,
	INTEGRATIONS,
	LARGE,
	MODULE,
	PROJECT_MANAGEMENT,
	SIZE_CLASSES,
	TRAINING,
	overview,
)
from phamos.configurator.summary import CHOICE_LABELS

LINE_TYPES = (MODULE, PROJECT_MANAGEMENT, DATA, INTEGRATIONS, TRAINING)
SIZES = (*(name for _largest, name in SIZE_CLASSES), LARGE)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not estimates_enabled():
		return get_columns(), [], _("Estimates are switched off in the Configurator Settings.")
	left_out = rounds_to_answer()
	return get_columns(), get_data(filters, left_out), get_message(left_out)


def get_columns():
	# Plain text instead of links: most employees may not open an Implementation Module.
	def column(fieldname, label, fieldtype, width, **extra):
		# The table would guess the side from the first row, which is often empty.
		align = "left" if fieldtype == "Data" else "right"
		return {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "width": width, "align": align, **extra}

	return [
		column("part", _("Part of the Work"), "Data", 190),
		column("target_level", _("Target Level"), "Int", 125),
		column("size", _("Users of the System"), "Data", 185),
		column("answer", _("Answer"), "Data", 150),
		column("people", _("People"), "Int", 90),
		# the order of FIGURES
		column("hours_from", _("Optimistic"), "Float", 125, precision=1),
		column("average_from", _("Average Optimistic"), "Float", 215, precision=1),
		column("lowest", _("Lowest Optimistic"), "Float", 215, precision=1),
		column("hours_to", _("Conservative"), "Float", 135, precision=1),
		column("average_to", _("Average Conservative"), "Float", 210, precision=1),
		column("highest", _("Highest Conservative"), "Float", 210, precision=1),
		column("average", _("Overall Average"), "Float", 180, precision=1),
		column("average_low_high", _("Average Low/High"), "Float", 220, precision=1),
		column("unit", _("Unit"), "Data", 170),
		column("latest", _("Latest Estimate"), "Date", 150),
	]


def get_data(filters, left_out):
	modules = frappe.get_all("Implementation Module", fields=["name", "module_name", "offered_in_configurator"])
	titles = {module.name: _(module.module_name or module.name) for module in modules}
	rows = overview(filters.kind, left_out)
	estimated = {row.module for row in rows}
	rows += [frappe._dict(line_type=MODULE, module=module.name, people=0) for module in modules
		if module.offered_in_configurator and module.name not in estimated]

	rows = [row for row in rows
		if (not cint(filters.target_level) or row.target_level == cint(filters.target_level))
		and (not filters.size_class or row.size_class == filters.size_class)]
	data = [_describe(row, titles) for row in sorted(rows, key=lambda row: _order(row, titles))]
	part = (filters.part or "").strip().lower()
	return [row for row in data if part in row["part"].lower()]


def _order(row, titles):
	return (LINE_TYPES.index(row.line_type), titles.get(row.module, "").lower(), row.target_level or 0,
		SIZES.index(row.size_class) if row.size_class in SIZES else len(SIZES), row.option or "")


def _describe(row, titles):
	sized = row.people and row.line_type in (MODULE, DATA, TRAINING)
	answer = None
	if row.line_type in ANSWER_LINES:
		answer = _(CHOICE_LABELS[ANSWER_LINES[row.line_type]][row.option]) if row.option else _("Not answered")
	return {
		"part": titles.get(row.module, row.module) if row.line_type == MODULE else _(row.line_type),
		"target_level": row.target_level,
		"size": (_(row.size_class) if row.size_class else _("Not known")) if sized else None,
		"answer": answer,
		"people": row.people,
		**{figure: None if row[figure] is None else flt(row[figure], 1) for figure in FIGURES if row.people},
		"unit": {INTEGRATIONS: _("Hours per integration"), PROJECT_MANAGEMENT: _("% of the module hours")}.get(
			row.line_type, _("Hours")),
		"in_hours": row.line_type not in (INTEGRATIONS, PROJECT_MANAGEMENT),  # only these share a scale in the chart
		"latest": row.latest and row.latest.date(),
	}


def get_message(left_out):
	lines = [_("Booked hours, from the estimates of at least three people. Optimistic and Conservative are the middle of all estimates, so a single far-off one hardly moves them; it does move their averages. Overall Average is the average of everybody's own middle. Average Low/High lies halfway between Lowest Optimistic and Highest Conservative, so a single far-off estimate moves it most.")]
	if left_out:
		lines.insert(0, "<b>" + _("Open rounds you haven't estimated in yet: {0}. Their estimates are left out here, so that they don't influence yours.").format(len(left_out)) + "</b>")
	return "<br>".join(lines)
