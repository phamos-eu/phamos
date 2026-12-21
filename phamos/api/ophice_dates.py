# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Start and end dates of Ophice areas and spaces (phamos/phamos#2439, #2422 Decision 4).

Both dates are optional and inclusive: before its start date a row is *planned* (not on the live
map), after its end date it has *ended* (kept, listed in the history, can be reused). Dates are
compared as ISO strings ("YYYY-MM-DD"), which sort like dates."""

import frappe
from frappe import _


def day(value):
	"""A date (or ISO string, or empty) as "YYYY-MM-DD", or "" for none."""
	if not value:
		return ""
	return str(frappe.utils.getdate(value))


def today():
	return frappe.utils.nowdate()


def _get(row, key):
	return row.get(key) if hasattr(row, "get") else getattr(row, key, None)


def is_ended(row, on=None):
	end = day(_get(row, "end_date"))
	return bool(end) and end < (on or today())


def is_planned(row, on=None):
	start = day(_get(row, "start_date"))
	return bool(start) and start > (on or today())


def is_live(row, on=None):
	return not is_ended(row, on) and not is_planned(row, on)


def status(row, on=None):
	if is_ended(row, on):
		return "Ended"
	if is_planned(row, on):
		return "Planned"
	return "Live"


def meet(a, b):
	"""Whether the date ranges of two rows share a day (no date = open on that side)."""
	a0, a1 = day(_get(a, "start_date")), day(_get(a, "end_date"))
	b0, b1 = day(_get(b, "start_date")), day(_get(b, "end_date"))
	return (not a0 or not b1 or a0 <= b1) and (not b0 or not a1 or b0 <= a1)


def narrowed(row, space):
	"""The row's dates within its space's (#2439): an area is on only while its space is too."""
	if not space:
		return {"start_date": day(_get(row, "start_date")), "end_date": day(_get(row, "end_date"))}
	starts = [d for d in (day(_get(row, "start_date")), day(_get(space, "start_date"))) if d]
	ends = [d for d in (day(_get(row, "end_date")), day(_get(space, "end_date"))) if d]
	return {"start_date": max(starts) if starts else "", "end_date": min(ends) if ends else ""}


def clean(start_date, end_date):
	"""(start, end) as ISO strings or None; the end not before the start."""
	start, end = day(start_date), day(end_date)
	if start and end and end < start:
		frappe.throw(_("The end date lies before the start date."))
	return start or None, end or None
