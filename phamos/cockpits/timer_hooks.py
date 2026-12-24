# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""What follows a change of a Timesheet Record: live updates for the Personal Cockpit timer
(phamos/phamos#1572) and the time on its ToDo (#2495).

Publishes to the record employee's user whenever a Timesheet Record changes or is deleted, so
the top bar follows timers started, paused or stopped in another tab or in the Action Panels.
"""

import frappe
from frappe.utils import cint, flt

REALTIME_EVENT = "cockpit_timer_changed"


def _publish(doc):
	user = frappe.db.get_value("Employee", doc.employee, "user_id") if doc.get("employee") else None
	if user:
		frappe.publish_realtime(REALTIME_EVENT, {"name": doc.name}, user=user, after_commit=True)
	# the person's team mates see the new status (#1978)
	from phamos.cockpits.team_status import publish_quietly

	publish_quietly(doc.get("employee"))


def on_change(doc, method=None):
	_publish(doc)


def on_trash(doc, method=None):
	_publish(doc)


def count_on_todo(doc, method=None):
	"""Submitted time counts for the ToDo's "Actual (Minutes)", next to its estimate; cancelling the
	record takes it off again. Minutes that focus mode counts for the same ToDo are not added twice."""
	if not doc.get("todo") or not frappe.get_meta("ToDo").has_field("cockpit_actual_minutes"):
		return
	from phamos.api.personal_focus import minutes_in_focus

	minutes = cint(flt(doc.actual_time) / 60) - minutes_in_focus(doc.todo, doc.from_time, doc.to_time)
	if minutes <= 0:
		return
	before = cint(frappe.db.get_value("ToDo", doc.todo, "cockpit_actual_minutes"))
	after = max(0, before - minutes) if method == "on_cancel" else before + minutes
	frappe.db.set_value("ToDo", doc.todo, "cockpit_actual_minutes", after, update_modified=False)
