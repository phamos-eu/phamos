# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""How far visitors get in the configurator, per stage (#2544), from the step log (#2543).

Counts only, no percentages: in the first weeks a percentage of two or three visitors would mislead.
A visitor who comes back later is a new session; it starts the stages it opens, not those of the first visit.
"""

from statistics import median

import frappe
from frappe import _
from frappe.utils import cint, getdate

from phamos.configurator.steps import DOCTYPE, STAGES, step_log_enabled


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if filters.from_date and filters.to_date and getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date must be before To Date"))
	return get_columns(), get_data(filters), get_message()


def get_columns():
	return [
		{"fieldname": "stage", "label": _("Configurator Stage"), "fieldtype": "Data", "width": 200},
		{"fieldname": "started", "label": _("Sessions Started"), "fieldtype": "Int", "width": 168},
		{"fieldname": "finished", "label": _("Sessions Finished"), "fieldtype": "Int", "width": 168},
		{"fieldname": "fastest_time", "label": _("Fastest Time"), "fieldtype": "Duration", "width": 135},
		{"fieldname": "median_time", "label": _("Median Time"), "fieldtype": "Duration", "width": 135},
		{"fieldname": "slowest_time", "label": _("Slowest Time"), "fieldtype": "Duration", "width": 135},
	]


def get_message():
	lines = [
		_("Finished: the visitor went on to a later stage, or sent the answers in the summary. Times: only of sessions that finished the stage, all visits to it added up; the median is the one in the middle."),
	]
	if not step_log_enabled():
		lines.insert(0, "<b>" + _("The step log is switched off in Configurator Settings: new visits are not counted.") + "</b>")
	return "<br>".join(lines)


def get_data(filters):
	return get_rows(get_sessions(filters))


def get_rows(sessions):
	"""One row per stage, then the sessions that sent their answers."""
	rows = []
	for index, stage in enumerate(STAGES.values()):
		started = [s for s in sessions if index in s.seconds or index == s.unlogged]
		finished = [s for s in started if index in s.finished]
		times = [s.seconds[index] for s in finished]
		rows.append({
			"stage": _(stage),
			"started": len(started),
			"finished": len(finished),
			"fastest_time": min(times, default=None),
			"median_time": round(median(times)) if times else None,
			"slowest_time": max(times, default=None),
		})
	rows.append({
		"stage": _("Sent to phamos"),
		"started": None,
		"finished": sum(s.sent for s in sessions),
		"sent_row": 1,
	})
	return rows


def get_sessions(filters):
	"""Per session: seconds by stage, the stages it finished, whether it sent, and the stage it was last seen
	entering without leaving a row there."""
	conditions = {"day": ["between", [filters.from_date, filters.to_date]]} if filters.from_date and filters.to_date else {}
	if filters.language:
		conditions["language"] = filters.language
	if not cint(filters.include_staff):
		conditions["staff"] = 0
	order = {stage: index for index, stage in enumerate(STAGES.values())}
	sessions = {}
	for row in frappe.get_all(DOCTYPE, filters=conditions, fields=["session_code", "stage", "outcome", "seconds"]):
		index = order.get(row.stage)
		if index is None:
			continue
		session = sessions.setdefault(row.session_code, frappe._dict(seconds={}, finished=set(), sent=False, unlogged=None))
		session.seconds[index] = session.seconds.get(index, 0) + row.seconds
		if row.outcome in ("Continued", "Sent"):
			session.finished.add(index)
		if row.outcome == "Sent":
			session.sent = True
	for session in sessions.values():
		# "Continued" from the last logged stage: the visitor did open a later one. Its row is missing when a phone
		# closes the page in the background, or the page is still open.
		last = max(session.seconds)
		if last in session.finished and last + 1 < len(order):
			session.unlogged = last + 1
	return list(sessions.values())
