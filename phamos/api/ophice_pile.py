# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The ToDo piles in the personal spaces on the Ophice map (#2498, part of #2497): how much work
still lies in front of whom, to look at only, and without overwhelming anyone: the first PILE ToDos
lie there as sheets, by urgency, all others are in boxes.

Numbers only, and only those the map shows: no text, name or date of a ToDo leaves the server here,
nor how many there are of each kind beyond the pile. Everyone gets their own numbers. Colleagues'
numbers are sent only while "Ophice Settings" allows it, and under the fog (#2090) only those of
people I have met; guests and customers never get any.
"""

import frappe
from frappe.query_builder import Case
from frappe.query_builder.functions import Count
from frappe.utils import add_days, getdate, today

from phamos.api import ophice, ophice_fog, personal_todos

SPACE = "Ophice Space"
OWNER = "Ophice Space Owner"
# At most this many ToDos lie on the pile, the rest is in the boxes.
PILE = 20
# What is due now lies there first: hundreds of old ToDos must not push it into the boxes.
FIRST = ("today", "week", "late", "other")


@frappe.whitelist()
def get_piles():
	"""{user: {"late", "today", "week", "other", "boxed"}}: what lies on the piles of the owners of
	personal spaces, by urgency, and how many ToDos are in their boxes. Who has none, or may not be
	shown, is left out."""
	ophice._require_user()
	owners = _owners()
	if not frappe.db.get_single_value("Ophice Settings", "show_todo_counts"):
		owners &= {frappe.session.user}
	known = ophice_fog.known_people()
	if known is not None:
		owners &= known
	if not owners:
		return {}
	counts = {}
	for user, group, count in _counts(owners, getdate(today())):
		counts.setdefault(user, {})[group] = count
	return {user: _pile(groups) for user, groups in counts.items()}


def _pile(groups):
	"""The first PILE of these ToDos ({group: number}), and how many are in the boxes."""
	room = PILE
	pile = {}
	for group in FIRST:
		pile[group] = min(room, groups.get(group, 0))
		room -= pile[group]
	pile["boxed"] = sum(groups.values()) - (PILE - room)
	return pile


def _owners():
	"""The users with a personal space on the map."""
	spaces = frappe.get_all(SPACE, filters={"space_type": "Personal"}, pluck="name")
	if not spaces:
		return set()
	return set(frappe.get_all(OWNER, filters={"parenttype": SPACE, "parent": ("in", spaces)}, pluck="user"))


def _counts(users, day):
	"""[(user, group, number)]. Past the permissions of ToDo on purpose: a colleague may not read
	the ToDos, only see how many there are. get_piles() decides whose numbers may be counted."""
	todo = frappe.qb.DocType("ToDo")
	# The week ends on Sunday, as in "My Day". A ToDo without a date is none of the first three.
	group = (
		Case()
		.when(todo.date < day, "late")
		.when(todo.date == day, "today")
		.when(todo.date <= add_days(day, 6 - day.weekday()), "week")
		.else_("other")
	).as_("urgency")
	return (
		frappe.qb.from_(todo)
		.select(todo.allocated_to, group, Count("*"))
		.where(todo.allocated_to.isin(list(users)) & todo.status.isin(list(personal_todos.OPEN_STATUSES)))
		.groupby(todo.allocated_to, group)
	).run()
