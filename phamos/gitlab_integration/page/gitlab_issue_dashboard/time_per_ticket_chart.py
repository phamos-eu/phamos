import statistics
from bisect import bisect_right

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate

from phamos.gitlab_integration.page.gitlab_issue_dashboard.gitlab_issue_dashboard import (
	NOT_DELETED_SQL,
	TOUCH_TIME_SUBQUERY_SQL,
)

# Lower edge included, upper edge excluded. The last bucket is open ended.
BUCKET_EDGES = (0, 1, 2, 4, 8, 16, 32)
BUCKET_LABELS = ("0–1", "1–2", "2–4", "4–8", "8–16", "16–32", "32+")


def bucket_hours(hours_list):
	"""Sort hours into the seven fixed buckets. Returns (labels, counts)."""
	counts = [0] * len(BUCKET_LABELS)
	for hours in hours_list:
		index = max(0, bisect_right(BUCKET_EDGES, hours) - 1)
		counts[index] += 1
	return list(BUCKET_LABELS), counts


def summarize_hours(hours_list):
	"""Median, average and count. Median and average are None for an empty list."""
	if not hours_list:
		return {"median": None, "average": None, "count": 0}
	return {
		"median": round(statistics.median(hours_list), 2),
		"average": round(statistics.mean(hours_list), 2),
		"count": len(hours_list),
	}


def _normalize_projects(projects):
	if isinstance(projects, str):
		projects = frappe.parse_json(projects) if projects.strip() else []
	if isinstance(projects, str):
		projects = [projects]
	return [p for p in (projects or []) if p]


def _fetch_hours(projects, issue_scope, from_date, to_date):
	touch_sql = TOUCH_TIME_SUBQUERY_SQL.strip().rstrip(";")
	conditions = [
		NOT_DELETED_SQL,
		"gi.state = 'closed'",
		"gi.closed_at >= %(from_dt)s",
		"gi.closed_at < %(to_dt)s",
		"tt.touch_seconds > 0",
	]
	values = {
		"from_dt": f"{getdate(from_date)} 00:00:00",
		"to_dt": f"{add_days(getdate(to_date), 1)} 00:00:00",
	}
	if projects:
		conditions.append("gi.gitlab_project IN %(projects)s")
		values["projects"] = tuple(projects)
	if issue_scope == "parent":
		conditions.append("gi.parent_issue IS NULL")
	elif issue_scope == "child":
		conditions.append("gi.parent_issue IS NOT NULL")

	rows = frappe.db.sql(
		f"""
		SELECT tt.touch_seconds AS touch_seconds
		FROM `tabGitLab Issue` gi
		INNER JOIN ({touch_sql}) tt ON tt.gitlab_issue = gi.name
		WHERE {" AND ".join(conditions)}
		""",
		values,
		as_dict=True,
	)
	return [flt(row.touch_seconds) / 3600 for row in rows]


@frappe.whitelist()
def get_time_per_ticket(projects=None, issue_scope="both", from_date=None, to_date=None):
	for doctype in ("GitLab Issue", "Timesheet"):
		if not frappe.has_permission(doctype, "read"):
			frappe.throw(
				_("You are not permitted to read {0}.").format(_(doctype)),
				frappe.PermissionError,
			)

	if not from_date or not to_date:
		frappe.throw(_("From Date and To Date are required."))

	hours_list = _fetch_hours(_normalize_projects(projects), issue_scope, from_date, to_date)
	labels, counts = bucket_hours(hours_list)
	summary = summarize_hours(hours_list)
	return {
		"labels": labels,
		"counts": counts,
		"median": summary["median"],
		"average": summary["average"],
		"count": summary["count"],
	}
