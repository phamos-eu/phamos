"""Board spaces on the ophice map (spike): records of a doctype shown as piles, one per status.

The spike shows Issues. Each pile is a status of the doctype's `status` Select field, in the order
of its options; a pile holds the count and the newest few records. Only records the user may read
are counted (frappe.get_list applies the user's permissions).
"""

import frappe
from frappe import _

from phamos.api.ophice import AREA_DOCTYPE, _require_user

BOARD_DOCTYPE = "Issue"
# The newest records listed per pile when it is opened.
TOP = 12


@frappe.whitelist()
def get_board(area):
	"""The piles of a board space: [{status, count, items: [{name, title, modified}]}]."""
	_require_user()
	if frappe.db.get_value(AREA_DOCTYPE, area, "kind") != "Board":
		frappe.throw(_("This space is not a board."))
	meta = frappe.get_meta(BOARD_DOCTYPE)
	field = meta.get_field("status")
	statuses = [s for s in (field.options or "").split("\n") if s] if field else []
	title_field = meta.title_field or "name"
	counts = {
		row.status: row.count
		for row in frappe.get_list(
			BOARD_DOCTYPE, fields=["status", "count(name) as count"], group_by="status", order_by="status asc"
		)
	}
	piles = []
	for status in statuses:
		count = counts.get(status, 0)
		items = []
		if count:
			items = frappe.get_list(
				BOARD_DOCTYPE,
				filters={"status": status},
				fields=["name", f"{title_field} as title", "modified"],
				order_by="modified desc",
				limit=TOP,
			)
		piles.append({"status": status, "count": count, "items": items})
	return {"doctype": BOARD_DOCTYPE, "route": frappe.scrub(BOARD_DOCTYPE).replace("_", "-"), "piles": piles}


# --- Gantt spaces (spike): open Tasks as bars from expected start to expected end.

GANTT_DOCTYPE = "Task"
# The window the chart shows, around today.
GANTT_BEFORE_DAYS = 28
GANTT_AFTER_DAYS = 84
GANTT_MAX = 40
GANTT_DONE = ("Completed", "Cancelled", "Template")


@frappe.whitelist()
def get_gantt(area):
	"""The Tasks of a Gantt space: open Tasks with both dates that overlap the window around today,
	those starting in the window first. Dates as ISO strings; only Tasks the user may read."""
	_require_user()
	if frappe.db.get_value(AREA_DOCTYPE, area, "kind") != "Gantt":
		frappe.throw(_("This space is not a Gantt chart."))
	today = frappe.utils.getdate()
	start = frappe.utils.add_days(today, -GANTT_BEFORE_DAYS)
	end = frappe.utils.add_days(today, GANTT_AFTER_DAYS)
	filters = {
		"status": ["not in", GANTT_DONE],
		"exp_start_date": ["<=", end],
		"exp_end_date": [">=", start],
	}
	tasks = frappe.get_list(
		GANTT_DOCTYPE,
		filters=filters,
		fields=["name", "subject", "status", "project", "progress", "exp_start_date", "exp_end_date"],
		order_by="exp_start_date asc",
		limit=0,
	)

	# What happens in the window first: Tasks that start in it (by start), then those that started
	# before and end in it (by end), then the long-running ones that cover the whole window (by start).
	def rank(t):
		if t.exp_start_date >= start:
			return (0, t.exp_start_date)
		if t.exp_end_date <= end:
			return (1, t.exp_end_date)
		return (2, t.exp_start_date)

	tasks.sort(key=rank)
	more = max(0, len(tasks) - GANTT_MAX)
	tasks = tasks[:GANTT_MAX]
	for t in tasks:
		t.exp_start_date = str(t.exp_start_date)
		t.exp_end_date = str(t.exp_end_date)
	return {
		"start": str(start),
		"end": str(end),
		"today": str(today),
		"tasks": tasks,
		"more": more,
	}
