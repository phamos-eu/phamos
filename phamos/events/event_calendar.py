# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The Desk calendar of Event shows the chosen start of a weekly repeat (phamos/phamos#1992).

Rule from #1991: the chosen start is always the first appointment; after it the repeat runs on the
ticked weekdays. Frappe's get_events shows a weekly Event on its ticked weekdays only, so a start on
another weekday is missing. hooks.py points the calendar's request here; Python callers in Frappe
(the daily digest, the count of today's events) still use Frappe's function.
"""

import json
from datetime import date, timedelta
from typing import Any

import frappe
from frappe.desk.doctype.event.event import get_events as frappe_get_events
from frappe.desk.doctype.event.event import weekdays
from frappe.utils import getdate


# The fields Frappe's get_events returns, so the added rows have the same shape.
EVENT_FIELDS = [
	"name",
	"subject",
	"description",
	"color",
	"starts_on",
	"ends_on",
	"owner",
	"all_day",
	"event_type",
	"repeat_this_event",
	"repeat_on",
	"repeat_till",
]


@frappe.whitelist()
def get_events(
	start: str | date,
	end: str | date,
	user: str | None = None,
	for_reminder: bool = False,
	filters: str | list | dict[str, Any] | None = None,
) -> list[frappe._dict]:
	"""Frappe's get_events plus the start of each weekly Event whose start is not on a ticked weekday."""
	if isinstance(filters, str):
		filters = json.loads(filters)

	# Frappe checks here that only a System Manager asks for another user's events.
	# The filters are applied here: Frappe 16 puts them into its SQL text and stops at the % of a "like".
	events = frappe_get_events(start, end, user=user, for_reminder=for_reminder)
	if filters and events:
		found = frappe.get_all(
			"Event", filters=[["Event", "name", "in", list({e.name for e in events})], *_as_list(filters)], pluck="name"
		)
		events = [event for event in events if event.name in set(found)]
	return events + _starts_off_the_ticked_weekdays(
		getdate(start), getdate(end), user or frappe.session.user, for_reminder, filters
	)


def _starts_off_the_ticked_weekdays(start, end, user, for_reminder, filters):
	conditions = [
		["Event", "status", "=", "Open"],
		["Event", "repeat_this_event", "=", 1],
		["Event", "repeat_on", "=", "Weekly"],
		["Event", "starts_on", ">=", start],
		["Event", "starts_on", "<", end + timedelta(days=1)],
	]
	if for_reminder:
		conditions.append(["Event", "send_reminder", "=", 1])

	# Same visibility as Frappe's get_events: public, own, or shared with the user.
	shared = frappe.get_all(
		"DocShare", filters={"share_doctype": "Event", "user": user}, pluck="share_name"
	)
	visible = [["Event", "event_type", "=", "Public"], ["Event", "owner", "=", user]]
	if shared:
		visible.append(["Event", "name", "in", shared])

	candidates = frappe.get_all(
		"Event",
		filters=conditions + _as_list(filters),
		or_filters=visible,
		fields=EVENT_FIELDS + weekdays,
		order_by="starts_on",
		distinct=True,  # a filter on a child table joins it and can repeat the Event
	)

	starts = []
	for event in candidates:
		ticked = {day: event.pop(day) for day in weekdays}
		if ticked[weekdays[event.starts_on.weekday()]]:
			continue  # Frappe already shows it
		event.original_starts_on = event.starts_on
		event.original_ends_on = event.ends_on
		starts.append(event)
	return starts


def _as_list(filters):
	"""The calendar sends a list of [doctype, field, operator, value], on Frappe 15 with a fifth part that
	Frappe 16 refuses; Frappe also takes a dict."""
	if isinstance(filters, dict):
		return [
			["Event", field, *(value if isinstance(value, list | tuple) else ("=", value))]
			for field, value in filters.items()
		]
	return [list(row)[:4] for row in filters or []]
