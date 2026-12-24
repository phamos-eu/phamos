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


def bucket_index(hours):
	"""Index of the bucket that holds this many hours. The last bucket is open ended."""
	return max(0, bisect_right(BUCKET_EDGES, hours) - 1)


def bucket_hours(hours_list):
	"""Sort hours into the seven fixed buckets. Returns (labels, counts)."""
	counts = [0] * len(BUCKET_LABELS)
	for hours in hours_list:
		counts[bucket_index(hours)] += 1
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


def gitlab_issue_url(issue_url, project_web_url, issue_id):
	"""Page for this ticket on GitLab. The stored address wins."""
	if issue_url:
		return issue_url
	if project_web_url and issue_id:
		return f"{str(project_web_url).rstrip('/')}/-/issues/{issue_id}"
	return ""


def _fill_gitlab_urls(tickets):
	needs_url = sorted({
		ticket["gitlab_project"]
		for ticket in tickets
		if not ticket["issue_url"] and ticket["gitlab_project"] and ticket["issue_id"]
	})
	web_urls = {}
	if needs_url:
		for row in frappe.get_all(
			"GitLab Project",
			filters={"name": ["in", needs_url]},
			fields=["name", "web_url"],
			limit_page_length=0,
		):
			web_urls[row.name] = row.web_url
	for ticket in tickets:
		ticket["issue_url"] = gitlab_issue_url(
			ticket["issue_url"],
			web_urls.get(ticket["gitlab_project"]),
			ticket["issue_id"],
		)


def _normalize_projects(projects):
	if isinstance(projects, str):
		projects = frappe.parse_json(projects) if projects.strip() else []
	if isinstance(projects, str):
		projects = [projects]
	return [p for p in (projects or []) if p]


def _fetch_tickets(projects, issue_scope, from_date, to_date):
	"""One row per closed ticket that has logged hours. Hours stay unrounded."""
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
		SELECT gi.issue_id AS issue_id,
			gi.title AS title,
			gi.issue_url AS issue_url,
			gi.gitlab_project AS gitlab_project,
			tt.touch_seconds AS touch_seconds
		FROM `tabGitLab Issue` gi
		INNER JOIN ({touch_sql}) tt ON tt.gitlab_issue = gi.name
		WHERE {" AND ".join(conditions)}
		""",
		values,
		as_dict=True,
	)
	tickets = []
	for row in rows:
		hours = flt(row.touch_seconds) / 3600
		tickets.append({
			"issue_id": row.issue_id or "",
			"title": row.title or "",
			"issue_url": row.issue_url or "",
			"gitlab_project": row.gitlab_project or "",
			"hours": hours,
			"bucket": bucket_index(hours),
		})
	tickets.sort(key=lambda ticket: (-ticket["hours"], str(ticket["issue_id"])))
	return tickets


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

	tickets = _fetch_tickets(_normalize_projects(projects), issue_scope, from_date, to_date)
	hours_list = [ticket["hours"] for ticket in tickets]
	labels, counts = bucket_hours(hours_list)
	summary = summarize_hours(hours_list)
	# The chart buckets the raw hours. The table shows the same hours to 2 decimals.
	for ticket in tickets:
		ticket["hours"] = round(ticket["hours"], 2)
	_fill_gitlab_urls(tickets)
	return {
		"labels": labels,
		"counts": counts,
		"median": summary["median"],
		"average": summary["average"],
		"count": summary["count"],
		"tickets": tickets,
	}
