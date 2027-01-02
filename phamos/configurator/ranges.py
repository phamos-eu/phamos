# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Ranges of hours for a configuration (#2569, #2570).

A configuration is a list of lines: one per chosen module, project management, data take-over, integrations and
training. People estimate the lines; the range of a line is worked out from their estimates each time it is shown and
never stored. Nothing in here returns a person: only ranges and how many people are behind them.

The size class is worked out from Implementation Configuration.number_of_users, so its borders can move. An estimate
keeps the class it was made for.
"""

from collections import defaultdict
from statistics import mean, median

import frappe
from frappe.query_builder import Case
from frappe.query_builder.functions import Sum
from frappe.utils import cint

from phamos.configurator.catalog import dependencies
from phamos.configurator.doctype.implementation_configuration.implementation_configuration import _parse_json
from phamos.configurator.summary import CHOICE_LABELS

# Largest number of users of each class, smallest class first; more than the last one is LARGE.
SIZE_CLASSES = ((10, "up to 10"), (50, "11 to 50"))
LARGE = "over 50"

# Estimate Line.line_type
MODULE, PROJECT_MANAGEMENT, DATA, INTEGRATIONS, TRAINING = (
	"Module", "Project Management", "Data Take-over", "Integrations", "Training")
# Lines that depend on a chosen answer, with its key in Implementation Configuration.answers
ANSWER_LINES = {DATA: "migration", TRAINING: "training"}

MIN_PEOPLE = 3  # with fewer, a range would show what a single person thinks
WIDE = 2  # "to" above this many times "from" is a wide range

# The figures of a line and of the total, in the order on screen. They come from the "ERPNext Estimation Tool" (Excel),
# which says Best Case and Worst Case for Optimistic and Conservative:
#   hours_from, hours_to      Optimistic, Conservative: the middle of everyone's (the tool has a pair per person here)
#   average_from, average_to  the arithmetic average of each
#   lowest, highest           Lowest Optimistic, Highest Conservative: the lowest and the highest that anyone estimated
#   average                   Overall Average: the average of everyone's own middle
#   average_low_high          Average Low/High: halfway between lowest and highest
# One far-off estimate moves the averages, so they are not the range.
FIGURES = ("hours_from", "average_from", "lowest", "hours_to", "average_to", "highest", "average", "average_low_high")
NO_RANGE = dict.fromkeys(FIGURES)


def size_class(number):
	"""The size class of `number` users, or None when the number is not known (empty or 0)."""
	number = cint(number)
	if number < 1:
		return None
	return next((name for largest, name in SIZE_CLASSES if number <= largest), LARGE)


# --- the lines of a configuration -----------------------------------------------------------------------------


def lines_of(doc):
	"""What is estimated for a configuration: [{line_type, module, target_level, size_class, option, quantity}]."""
	answers = _parse_json(doc.answers, "answers") or {}
	size = size_class(doc.number_of_users)
	lines = [_line(MODULE, module=row.module, target_level=cint(row.target_level), size_class=size) for row in doc.modules]
	if lines:  # a share of the module hours, so nothing without modules
		lines.append(_line(PROJECT_MANAGEMENT))
	migration, training = (_choice(answers, ANSWER_LINES[line_type]) for line_type in (DATA, TRAINING))
	integrations = _stored(answers, "integrations")
	if migration != "none":
		lines.append(_line(DATA, option=migration, size_class=size))
	if isinstance(integrations, list) and integrations:
		lines.append(_line(INTEGRATIONS, quantity=len(integrations)))
	if training != "none":
		lines.append(_line(TRAINING, option=training, size_class=size))
	return lines


def _line(line_type, module=None, target_level=None, size_class=None, option=None, quantity=None):
	return frappe._dict(line_type=line_type, module=module, target_level=target_level, size_class=size_class,
		option=option, quantity=quantity)


def _stored(answers, key):
	# both shapes of the answers, see summary.py
	group = answers.get("operation")
	return answers.get(key) or (group.get(key) if isinstance(group, dict) else None)


def _choice(answers, key):
	"""The chosen answer, or None when the question was not answered (or with an older free text)."""
	value = _stored(answers, key)
	return value if isinstance(value, str) and value in CHOICE_LABELS[key] else None


# --- the range of each line -----------------------------------------------------------------------------------


def calculate(lines):
	"""Ranges for `lines` (see lines_of) from all estimates: {lines, the FIGURES in total, incomplete, unclear}.

	Each line comes back with the FIGURES (None without a range), people, wide, unknown (what was not
	answered and widens it) and missing: the modules it usually needs that were not chosen. Project management also
	says that it waits while a module has no range.
	"""
	chosen = {line.module for line in lines if line.line_type == MODULE}
	estimated = _latest_per_person(_estimate_lines(chosen))
	result = [frappe._dict(line, **_range(line, estimated), missing=_missing(line, chosen)) for line in lines]

	modules = [line for line in result if line.line_type == MODULE]
	for line in result:
		if line.line_type == PROJECT_MANAGEMENT:
			line.update(_project_management(modules, _project_management_shares()))
		if line.hours_from is not None:
			line.update(_averages(line))
		line.wide = line.hours_from is not None and line.hours_to > WIDE * line.hours_from
	known = [line for line in result if line.hours_from is not None]
	return frappe._dict(
		lines=result,
		**{figure: sum(line[figure] for line in known) if known else None for figure in FIGURES},
		incomplete=len(known) < len(result),
		unclear=any(dep.strength == "High" for line in result for dep in line.missing),
	)


def _missing(line, chosen):
	if line.line_type != MODULE:
		return []
	return [dep for dep in dependencies(line.module, frappe.local.lang) if dep.module not in chosen]


# --- all estimates, for the report ----------------------------------------------------------------------------


def overview(kind=None, leave_out=()):
	"""One row per thing that was estimated: {line_type, module, target_level, size_class, option, people, latest, the
	FIGURES}. With fewer than MIN_PEOPLE people the FIGURES and latest are None.

	Integrations are hours per integration, project management is in percent of the module hours. ``kind`` is an
	Estimate Round.kind, ``leave_out`` are rounds whose estimates don't count."""
	lines = _estimate_lines(kind=kind, leave_out=leave_out)
	latest = {_group(line): line.creation for line in lines}  # sorted by creation, so the last one wins
	rows = []
	for (line_type, module, level), groups in _latest_per_person(lines).items():
		for (size, option), people in groups.items():
			if line_type == PROJECT_MANAGEMENT:
				continue  # a share of the other lines, below
			figures = _figures([people]) if len(people) >= MIN_PEOPLE else NO_RANGE
			rows.append(frappe._dict(line_type=line_type, module=module, target_level=level or None, size_class=size,
				option=option, people=len(people), **figures))
	shares = _project_management_shares(kind, leave_out)
	if shares:
		hundred = frappe._dict(dict.fromkeys(FIGURES, 100))
		rows.append(frappe._dict({"line_type": PROJECT_MANAGEMENT, **_project_management([hundred], shares),
			"people": len(shares)}))
	for row in rows:
		known = row.hours_from is not None
		if known:
			row.update(_averages(row))
		row.latest = latest.get(_group(row)) if known else None
	return rows


def _group(line):
	return (_key(line), line.size_class or None, line.option or None)


def _averages(line):
	"""One number each: the average of everyone's own middle, and halfway between lowest and highest."""
	return {"average": mean((line.average_from, line.average_to)), "average_low_high": mean((line.lowest, line.highest))}


# --- what people estimated --------------------------------------------------------------------------------------


def _estimate_lines(modules=None, kind=None, leave_out=()):
	"""The lines of all estimates, oldest first; ``modules`` limits the module lines to these."""
	line, estimate = frappe.qb.DocType("Estimate Line"), frappe.qb.DocType("Estimate")
	query = (
		frappe.qb.from_(line).join(estimate).on(estimate.name == line.parent)
		.select(estimate.user, estimate.creation, line.line_type, line.module, line.target_level, line.size_class,
			line.option, line.quantity, line.hours_from, line.hours_to)
		.where(line.parenttype == "Estimate")
		.orderby(estimate.creation).orderby(estimate.name)
	)
	if modules is not None:
		query = query.where((line.line_type != MODULE) | line.module.isin(list(modules) or [""]))
	return _of_rounds(query, estimate, kind, leave_out).run(as_dict=True)


def _of_rounds(query, estimate, kind, leave_out):
	if kind:
		round_ = frappe.qb.DocType("Estimate Round")
		query = query.join(round_).on(round_.name == estimate.round).where(round_.kind == kind)
	if leave_out:
		query = query.where(estimate.round.notin(list(leave_out)))
	return query


def _latest_per_person(lines):
	"""{(line type, module, level): {(size class, option): {user: (from, to)}}}: everyone's latest estimate."""
	estimated = defaultdict(lambda: defaultdict(dict))
	for row in lines:
		# hours per integration, whatever the size of the company
		quantity = max(cint(row.quantity), 1) if row.line_type == INTEGRATIONS else 1
		estimated[_key(row)][(row.size_class or None, row.option or None)][row.user] = (
			row.hours_from / quantity, row.hours_to / quantity)
	return estimated


def _key(line):
	return (line.line_type, line.module or None, cint(line.target_level))


def _range(line, estimated):
	"""The middle "from" to the middle "to" of the estimates made for the same thing.

	What is not known about the configuration widens the range: lowest to highest over all sizes or answers. Every
	group counts only with enough people of its own, or the lowest value could be one person's.
	"""
	unknown = []
	if line.line_type in (MODULE, DATA, TRAINING) and not line.size_class:
		unknown.append("size")
	if line.line_type in ANSWER_LINES and not line.option:
		unknown.append("answer")
	groups = [people for (size, option), people in estimated.get(_key(line), {}).items()
		if ("size" in unknown or size == line.size_class) and ("answer" in unknown or option == line.option)
		and len(people) >= MIN_PEOPLE]
	if not groups:
		return {**NO_RANGE, "people": 0, "unknown": unknown}
	quantity = line.quantity or 1
	# not answered may also mean "nothing to do"
	start = 0 if "answer" in unknown else quantity
	return {**_figures(groups, start, quantity), "people": len(set().union(*groups)), "unknown": unknown}


def _figures(groups, start=1, quantity=1):
	"""The FIGURES but those of _averages, of one or more groups {user: (from, to)}; "from" counts ``start`` times."""
	return {
		"lowest": start * min(low for g in groups for low, _high in g.values()),
		"hours_from": start * min(median(low for low, _high in g.values()) for g in groups),
		"hours_to": quantity * max(median(high for _low, high in g.values()) for g in groups),
		"highest": quantity * max(high for g in groups for _low, high in g.values()),
		"average_from": start * min(mean(low for low, _high in g.values()) for g in groups),
		"average_to": quantity * max(mean(high for _low, high in g.values()) for g in groups),
	}


def _project_management(modules, shares):
	"""Project management as a share of the module hours, as people estimated both together."""
	waits = any(line.hours_from is None for line in modules)
	if waits or len(shares) < MIN_PEOPLE:
		return {**NO_RANGE, "people": 0, "waits": waits}
	lows, highs = zip(*shares.values(), strict=True)
	hours = {figure: sum(line[figure] for line in modules)
		for figure in ("hours_from", "hours_to", "average_from", "average_to")}
	# the two shares are estimated apart, so the lower one can belong to the higher hours
	low, high = sorted((median(lows) * hours["hours_from"], median(highs) * hours["hours_to"]))
	average_low, average_high = sorted((mean(lows) * hours["average_from"], mean(highs) * hours["average_to"]))
	return {
		"lowest": min(low, average_low, min(lows) * hours["hours_from"]),
		"hours_from": low,
		"hours_to": high,
		"highest": max(high, average_high, max(highs) * hours["hours_to"]),
		"average_from": average_low,
		"average_to": average_high,
		"people": len(shares),
	}


def _project_management_shares(kind=None, leave_out=()):
	"""{user: (share of the lower hours, share of the higher hours)}, everyone's latest estimate of all modules."""
	line, estimate = frappe.qb.DocType("Estimate Line"), frappe.qb.DocType("Estimate")

	def total(line_type, field):
		return Sum(Case().when(line.line_type == line_type, field).else_(0))

	query = (
		frappe.qb.from_(line).join(estimate).on(estimate.name == line.parent)
		.select(estimate.user, total(MODULE, line.hours_from).as_("modules_from"), total(MODULE, line.hours_to).as_("modules_to"),
			total(PROJECT_MANAGEMENT, line.hours_from).as_("low"), total(PROJECT_MANAGEMENT, line.hours_to).as_("high"))
		.where(line.parenttype == "Estimate").where(estimate.all_modules == 1)
		.groupby(estimate.name, estimate.user, estimate.creation)
		.orderby(estimate.creation).orderby(estimate.name)
	)
	shares = {}
	for row in _of_rounds(query, estimate, kind, leave_out).run(as_dict=True):
		if row.high and row.modules_to:
			high = row.high / row.modules_to
			shares[row.user] = (row.low / row.modules_from if row.modules_from else high, high)
	return shares
