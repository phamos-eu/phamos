import statistics
from bisect import bisect_right

import frappe
from frappe import _
from frappe.utils import add_days, getdate

from phamos.gitlab_integration.page.gitlab_issue_dashboard.gitlab_issue_dashboard import (
	TOUCH_TIME_SUBQUERY_SQL,
)

# Upper edges in hours. The lower edge of a bucket is included, the upper edge is not.
BUCKET_EDGES = [1, 2, 4, 8, 16, 32]
BUCKET_LABELS = ["0–1", "1–2", "2–4", "4–8", "8–16", "16–32", "32+"]
ISSUE_SCOPES = ("parent", "child", "both")


def bucket_hours(hours_list):
	"""Sort hours into the fixed buckets. Returns the labels and the count per bucket."""
	counts = [0] * len(BUCKET_LABELS)
	for hours in hours_list:
		counts[bisect_right(BUCKET_EDGES, hours)] += 1
	return {"labels": list(BUCKET_LABELS), "counts": counts}


def summarize_hours(hours_list):
	"""Median, average and count. Median and average are None for an empty list."""
	if not hours_list:
		return {"median": None, "average": None, "count": 0}
	return {
		"median": round(statistics.median(hours_list), 2),
		"average": round(statistics.mean(hours_list), 2),
		"count": len(hours_list),
	}


def _parse_projects(projects):
	if isinstance(projects, str):
		projects = frappe.parse_json(projects) if projects.strip() else []
	if not projects:
		return []
	if isinstance(projects, str):
		return [projects]
	return list(projects)


@frappe.whitelist()
def get_time_per_ticket(projects, issue_scope, from_date, to_date):
	for doctype in ("GitLab Issue", "Timesheet"):
		if not frappe.has_permission(doctype, "read"):
			frappe.throw(
				_("You do not have permission to read {0}.").format(_(doctype)),
				frappe.PermissionError,
			)

	issue_scope = issue_scope or "both"
	if issue_scope not in ISSUE_SCOPES:
		frappe.throw(_("Issue scope must be parent, child or both."))

	projects = _parse_projects(projects)

	conditions = [
		"gi.state = 'closed'",
		"gi.closed_at >= %(start)s",
		"gi.closed_at < %(end)s",
	]
	values = {
		"start": f"{getdate(from_date)} 00:00:00",
		"end": f"{add_days(getdate(to_date), 1)} 00:00:00",
	}
	if projects:
		conditions.append("gi.gitlab_project IN %(projects)s")
		values["projects"] = tuple(projects)
	if issue_scope == "parent":
		conditions.append("gi.parent_issue IS NULL")
	elif issue_scope == "child":
		conditions.append("gi.parent_issue IS NOT NULL")

	touch_time_sql = TOUCH_TIME_SUBQUERY_SQL.strip().rstrip(";")
	rows = frappe.db.sql(
		f"""
		SELECT gi.name AS name, tt.touch_seconds AS touch_seconds
		FROM `tabGitLab Issue` gi
		JOIN ({touch_time_sql}) tt ON tt.gitlab_issue = gi.name
		WHERE {" AND ".join(conditions)}
		""",
		values,
		as_dict=True,
	)

	hours_list = []
	for row in rows:
		seconds = float(row.get("touch_seconds") or 0)
		if seconds > 0:
			hours_list.append(seconds / 3600)

	result = bucket_hours(hours_list)
	result.update(summarize_hours(hours_list))
	return result
