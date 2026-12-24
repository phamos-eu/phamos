# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""My ToDo pile in my personal space on the Ophice map (#2498, part of #2497).

The pile holds at most PILE of my open ToDos, the most pressing first; the rest waits in boxes.
Some people have 2,000 open ToDos, so only dates are read for all of them. Texts are read for
the pile and for the one box that is open.

Taking and putting back is planning for today: phamos.api.ophice_today.plan_today / unplan_today.

Everything here is about the session user only; no function takes a user.
"""

import html

import frappe
from frappe.utils import cint, getdate, today

from phamos.api import ophice, personal_day_plan, personal_todos

PILE = 99
# At most this many ToDos are read for one box; bigger boxes open into smaller ones.
BOX = 100
# How long the boxes keep the order they had when I arrived (seconds). Taking a ToDo must not move
# the others from one box to the next while I look through them.
VISIT = 60 * 60


@frappe.whitelist()
def get_pile():
	"""What lies on my pile now, and how many ToDos are open in all. Starts a new visit."""
	ophice._require_user()
	plan = _plan()
	taken = _taken(plan)
	ordered = _ordered(_open_todos(), _left_over(), getdate(today()))
	waiting = [name for name, _group in ordered if name not in taken]
	# Out of the pile's reach: what the boxes hold, in the same order.
	frappe.cache.set_value(_visit_key(), waiting[PILE:], expires_in_sec=VISIT)
	on_pile = set(waiting[:PILE]) | taken
	return {
		"rows": _with_texts([(name, group) for name, group in ordered if name in on_pile], taken),
		"total": len(waiting),
		"closed": bool(plan and plan.status == "Closed"),
	}


@frappe.whitelist()
def get_box(start, count=BOX):
	"""The ToDos of one box: `count` of them, at most BOX, from position `start` on (the pile is 0 to
	PILE - 1)."""
	ophice._require_user()
	names = frappe.cache.get_value(_visit_key(), expires=True)
	if names is None:
		taken = _taken(_plan())
		ordered = _ordered(_open_todos(), _left_over(), getdate(today()))
		names = [name for name, _group in ordered if name not in taken][PILE:]
	first = max(cint(start) - PILE, 0)
	last = first + min(max(cint(count), 0), BOX)
	return {"rows": _with_texts([(name, None) for name in names[first:last]], set())}


def _visit_key():
	return f"ophice_pile:{frappe.session.user}"


def _mine():
	return {"allocated_to": frappe.session.user, "status": ("in", personal_todos.OPEN_STATUSES)}


def _open_todos():
	"""All my open ToDos, without their texts."""
	fields = ["name", "date", "creation"]
	if frappe.get_meta("ToDo").has_field("cockpit_important"):
		fields.append("cockpit_important")
	return frappe.get_list("ToDo", filters=_mine(), fields=fields, limit_page_length=0)


def _plan():
	name = personal_day_plan._plan_name(today())
	return frappe.get_doc(personal_day_plan.DOCTYPE, name) if name else None


def _taken(plan):
	"""The ToDos on today's plan."""
	return {row.todo for row in plan.items if (row.outcome or "Open") == "Open"} if plan else set()


def _left_over():
	"""The ToDos of my last plan before today that were not finished, in its order."""
	previous = personal_day_plan._previous_plan(today())
	return [row.todo for row in previous.items if (row.outcome or "Open") == "Open"] if previous else []


def _ordered(rows, left_over, day):
	"""[(name, group)], most pressing first: left over, due today, this week, important, then
	overdue (latest date first) and the rest (newest first). Old overdue ToDos come late on purpose:
	hundreds of them would hide what is due today."""
	week_end = frappe.utils.add_days(day, 6 - day.weekday())
	position = {name: index for index, name in enumerate(left_over)}

	def place(row):
		date = getdate(row.date) if row.date else None
		newest = -frappe.utils.get_datetime(row.creation).timestamp()
		important = 0 if cint(row.get("cockpit_important")) else 1
		if row.name in position:
			return (0, position[row.name], 0), "late"
		if date == day:
			return (1, important, newest), "today"
		if date and day < date <= week_end:
			return (2, date.toordinal(), newest), "week"
		if not important:
			return (3, newest, 0), "late" if date and date < day else "other"
		if date and date < day:
			return (4, -date.toordinal(), newest), "late"
		return (5, newest, 0), "other"

	placed = sorted(((*place(row), row.name) for row in rows), key=lambda entry: (entry[0], entry[2]))
	return [(name, group) for _place, group, name in placed]


def _with_texts(entries, taken):
	"""The rows for the map, in the order of `entries`. What is no longer open or mine is left out."""
	if not entries:
		return []
	found = frappe.get_list(
		"ToDo",
		filters={**_mine(), "name": ("in", [name for name, _group in entries])},
		fields=["name", "description", "date"],
		limit_page_length=0,
	)
	by_name = {row.name: row for row in found}
	day = getdate(today())
	return [
		{
			"todo": name,
			"summary": html.unescape(personal_todos._summary(by_name[name].description)),
			"date": by_name[name].date,
			"overdue": bool(by_name[name].date and getdate(by_name[name].date) < day),
			"group": group,
			"taken": name in taken,
		}
		for name, group in entries
		if name in by_name
	]
