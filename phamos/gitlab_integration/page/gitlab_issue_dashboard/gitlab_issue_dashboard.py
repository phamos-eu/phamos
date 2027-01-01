from calendar import month_name, monthrange
from datetime import date
import json
import frappe
from frappe.utils import cint, getdate, nowdate

from phamos.access import only_for_desk_users


@frappe.whitelist()
def get_gitlab_issue_dashboard_data(projects=None, year=None, from_date=None, to_date=None, issue_scope=None, compare_to_company=None, lifetime_labels=None, lifetime_label_mode=None):
    only_for_desk_users()
    selected_projects = _normalize_projects(projects)
    issue_scope = _normalize_issue_scope(issue_scope)
    compare_to_company = _to_bool(compare_to_company)
    compare_to_company = compare_to_company and len(selected_projects) == 1
    # Lead/Touch/Cycle Time cards use the exact picked dates; charts use full months.
    kpi_from_date, kpi_to_date = _resolve_exact_date_range(from_date, to_date, year)
    from_date, to_date = _resolve_date_range(from_date, to_date, year)

    flow_rows, aging_map, project_names = _build_flow_rows_and_aging(from_date, to_date, selected_projects, issue_scope)
    project_titles = _get_project_titles(project_names)
    lead_time = _format_lead_time_response(kpi_from_date, kpi_to_date, selected_projects, issue_scope, compare_to_company)
    touch_time = _format_touch_time_response(kpi_from_date, kpi_to_date, selected_projects, issue_scope, compare_to_company)
    cycle_time = _format_cycle_time_response(kpi_from_date, kpi_to_date, selected_projects, issue_scope, compare_to_company)
    lifetime_tickets = _build_lifetime_ticket_rows(
        from_date, to_date, selected_projects, issue_scope, lifetime_labels, lifetime_label_mode
    )
    company_monthly_flow = []
    company_aging = {}

    if compare_to_company:
        company_flow_rows, company_aging_map, _ = _build_flow_rows_and_aging(from_date, to_date, [], issue_scope)
        company_monthly_flow = _aggregate_monthly_totals(company_flow_rows)
        company_aging = _aggregate_aging_totals(company_aging_map)

    return {
        "from_date": str(from_date),
        "to_date": str(to_date),
        "kpi_from_date": str(kpi_from_date),
        "kpi_to_date": str(kpi_to_date),
        "projects": selected_projects,
        "issue_scope": issue_scope,
        "compare_to_company": compare_to_company,
        "project_titles": project_titles,
        "aging": _format_aging_response(aging_map, selected_projects, project_names),
        "monthly_flow": flow_rows,
        "company_monthly_flow": company_monthly_flow,
        "company_aging": company_aging,
        "lead_time": lead_time,
        "touch_time": touch_time,
        "cycle_time": cycle_time,
        "lifetime_tickets": lifetime_tickets,
    }


DRILLDOWN_ROW_LIMIT = 200

# Issues deleted in GitLab stay in the table (timesheets link to them) but are
# left out of every dashboard number
NOT_DELETED_SQL = "gi.deleted_in_gitlab = 0"

# Shared with _build_touch_time_kpis: a Timesheet Record counts as long as its
# parent Timesheet is Draft or Submitted (not Cancelled).
TOUCH_TIME_SUBQUERY_SQL = """
    SELECT tr.gitlab_issue, SUM(tr.actual_time) AS touch_seconds
    FROM `tabTimesheet Record` tr
    JOIN `tabTimesheet` t ON t.name = tr.timesheet
    WHERE t.docstatus IN (0, 1) AND tr.gitlab_issue IS NOT NULL
    GROUP BY tr.gitlab_issue
"""

# Shared with _build_cycle_time_kpis and its drilldown: Cycle Time ends at
# to_time (when logged work finished, not when it started — a single Timesheet
# Record can span several days) of the last qualifying Timesheet Record logged
# on the issue on/before it closed (same Draft/Submitted, not Cancelled rule as
# Touch Time and Cycle Time Started At), not at closed_at itself.
#
# A Timesheet Record logged after closed_at (e.g. bad/retroactive data) is
# excluded here by design, which can leave cycle_time_started_at (unbounded)
# later than this end point. _cycle_time_days_expr() below turns that negative
# result into NULL rather than reporting a nonsensical negative duration.
CYCLE_TIME_END_SUBQUERY_SQL = """
    SELECT tr.gitlab_issue, MAX(tr.to_time) AS cycle_time_ended_at
    FROM `tabTimesheet Record` tr
    JOIN `tabTimesheet` t ON t.name = tr.timesheet
    JOIN `tabGitLab Issue` ce_gi ON ce_gi.name = tr.gitlab_issue
    WHERE t.docstatus IN (0, 1) AND tr.gitlab_issue IS NOT NULL
      AND tr.to_time <= ce_gi.closed_at
    GROUP BY tr.gitlab_issue
"""


def _cycle_time_days_expr(cycle_end_col="cycle_end.cycle_time_ended_at"):
	"""Cycle Time in days, or NULL when the raw calculation would be negative
	(a qualifying Timesheet Record was logged after closed_at, so it was
	excluded from CYCLE_TIME_END_SUBQUERY_SQL but still resolved
	cycle_time_started_at — see the comment above)."""
	raw_days = f"TIMESTAMPDIFF(SECOND, gi.cycle_time_started_at, COALESCE({cycle_end_col}, gi.closed_at)) / 86400"
	return f"CASE WHEN {raw_days} >= 0 THEN {raw_days} ELSE NULL END"


def _build_drilldown_where(
	projects=None,
	issue_scope=None,
	date_field=None,
	from_date=None,
	to_date=None,
	rolling_months=None,
	state=None,
	aging_bucket=None,
):
	"""Shared WHERE-clause builder for the drilldown table and its CSV export.

	`aging_bucket` (0-30 / 31-90 / >90 days) filters on gi.aging_days, a stored
	field kept in sync with DATEDIFF(DATE(closed_at), DATE(created_at)).
	"""
	selected_projects = _normalize_projects(projects)
	issue_scope = _normalize_issue_scope(issue_scope)
	date_field = date_field if date_field in ("created_at", "closed_at") else "created_at"

	if aging_bucket and not state:
		state = "closed"

	conditions = [NOT_DELETED_SQL]
	params = {}

	if selected_projects:
		conditions.append("gi.gitlab_project IN %(projects)s")
		params["projects"] = tuple(selected_projects)

	if issue_scope == "parent":
		conditions.append("gi.parent_issue IS NULL")
	elif issue_scope == "child":
		conditions.append("gi.parent_issue IS NOT NULL")

	if state:
		conditions.append("gi.state = %(state)s")
		params["state"] = state

	if rolling_months:
		conditions.append(f"gi.{date_field} >= DATE_SUB(CURDATE(), INTERVAL {int(rolling_months)} MONTH)")
	elif from_date and to_date:
		conditions.append(f"DATE(gi.{date_field}) BETWEEN %(from_date)s AND %(to_date)s")
		params["from_date"] = getdate(from_date)
		params["to_date"] = getdate(to_date)

	if aging_bucket in {"0_30", "31_90", "gt_90"}:
		# aging_days is 0 (not NULL) for open issues, so gate on closed_at instead
		conditions.append("gi.closed_at IS NOT NULL")
		if aging_bucket == "0_30":
			conditions.append("gi.aging_days <= 30")
		elif aging_bucket == "31_90":
			conditions.append("gi.aging_days > 30 AND gi.aging_days <= 90")
		else:
			conditions.append("gi.aging_days > 90")

	return " AND ".join(conditions), params, date_field


@frappe.whitelist()
def get_gitlab_issue_drilldown(
	projects=None,
	issue_scope=None,
	date_field=None,
	from_date=None,
	to_date=None,
	rolling_months=None,
	state=None,
	aging_bucket=None,
	require_touch_time=None,
	require_cycle_time=None,
	start=0,
):
	"""Returns a page of the individual GitLab Issue rows behind a dashboard card/chart
	segment, so the UI can show a first-stage popup before linking out to the full list view.

	`require_touch_time` / `require_cycle_time` restrict to issues with a counted
	Timesheet Record / a resolved cycle_time_started_at, matching the population
	the respective KPI average is built from."""
	only_for_desk_users()
	where_sql, params, date_field = _build_drilldown_where(
		projects, issue_scope, date_field, from_date, to_date, rolling_months, state, aging_bucket
	)
	start = max(cint(start), 0)
	touch_join_sql = f"{'JOIN' if _to_bool(require_touch_time) else 'LEFT JOIN'} ({TOUCH_TIME_SUBQUERY_SQL}) touch ON touch.gitlab_issue = gi.name"
	cycle_end_join_sql = f"LEFT JOIN ({CYCLE_TIME_END_SUBQUERY_SQL}) cycle_end ON cycle_end.gitlab_issue = gi.name"
	if _to_bool(require_cycle_time):
		where_sql = f"{where_sql} AND gi.cycle_time_started_at IS NOT NULL"

	total = frappe.db.sql(
		f"SELECT COUNT(*) AS total FROM `tabGitLab Issue` gi {touch_join_sql} WHERE {where_sql}",
		params,
		as_dict=True,
	)[0].total

	rows = frappe.db.sql(
		f"""
		SELECT
			gi.name,
			gi.issue_id,
			gi.title,
			gi.state,
			gi.gitlab_project,
			gi.created_at,
			gi.closed_at,
			gi.assignee,
			gi.issue_url,
			DATEDIFF(DATE(gi.closed_at), DATE(gi.created_at)) AS lead_time_days,
			ROUND(touch.touch_seconds / 86400, 2) AS touch_time_days,
			ROUND({_cycle_time_days_expr()}, 2) AS cycle_time_days
		FROM `tabGitLab Issue` gi
		{touch_join_sql}
		{cycle_end_join_sql}
		WHERE {where_sql}
		ORDER BY gi.{date_field} DESC
		LIMIT {DRILLDOWN_ROW_LIMIT}
		OFFSET {start}
		""",
		params,
		as_dict=True,
	)

	project_titles = _get_project_titles(sorted({row.gitlab_project for row in rows if row.gitlab_project}))

	touch_time_summary = None
	if _to_bool(require_touch_time):
		summary_row = frappe.db.sql(
			f"""
			SELECT SUM(touch.touch_seconds) / 86400 AS total_days, AVG(touch.touch_seconds) / 86400 AS avg_days
			FROM `tabGitLab Issue` gi
			{touch_join_sql}
			WHERE {where_sql}
			""",
			params,
			as_dict=True,
		)[0]
		touch_time_summary = {
			"total_days": _round_avg(summary_row.total_days),
			"avg_days": _round_avg(summary_row.avg_days),
		}

	lead_time_summary = None
	lead_summary_row = frappe.db.sql(
		f"""
		SELECT
			SUM(DATEDIFF(DATE(gi.closed_at), DATE(gi.created_at))) AS total_days,
			AVG(DATEDIFF(DATE(gi.closed_at), DATE(gi.created_at))) AS avg_days
		FROM `tabGitLab Issue` gi
		WHERE {where_sql} AND gi.closed_at IS NOT NULL
		""",
		params,
		as_dict=True,
	)[0]
	if lead_summary_row.total_days is not None:
		lead_time_summary = {
			"total_days": _round_avg(lead_summary_row.total_days),
			"avg_days": _round_avg(lead_summary_row.avg_days),
		}

	cycle_time_summary = None
	if _to_bool(require_cycle_time):
		summary_row = frappe.db.sql(
			f"""
			SELECT
				SUM({_cycle_time_days_expr()}) AS total_days,
				AVG({_cycle_time_days_expr()}) AS avg_days
			FROM `tabGitLab Issue` gi
			{cycle_end_join_sql}
			WHERE {where_sql}
			""",
			params,
			as_dict=True,
		)[0]
		cycle_time_summary = {
			"total_days": _round_avg(summary_row.total_days),
			"avg_days": _round_avg(summary_row.avg_days),
		}

	return {
		"total": int(total or 0),
		"rows": rows,
		"start": start,
		"limit": DRILLDOWN_ROW_LIMIT,
		"project_titles": project_titles,
		"touch_time_summary": touch_time_summary,
		"cycle_time_summary": cycle_time_summary,
		"lead_time_summary": lead_time_summary,
	}


def _to_bool(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return False

    text = str(value).strip().lower()
    return text in {"1", "true", "yes", "on"}


def _normalize_issue_scope(value):
    normalized = (value or "both").strip().lower() if isinstance(value, str) else "both"
    if normalized in {"parent", "child", "both"}:
        return normalized
    return "both"


def _normalize_projects(projects):
    if not projects:
        return []

    if isinstance(projects, list):
        normalized = []
        for item in projects:
            if isinstance(item, dict):
                value = item.get("value") or item.get("name")
                if value:
                    normalized.append(value)
            elif item:
                normalized.append(item)
        return normalized

    if isinstance(projects, str):
        projects = projects.strip()
        if not projects:
            return []

        if projects.startswith("["):
            try:
                parsed = json.loads(projects)
                return _normalize_projects(parsed)
            except Exception:
                pass

        parts = [p.strip() for p in projects.split(",")]
        return [p for p in parts if p]

    return []


def _resolve_date_range(from_date, to_date, year):
    start_date, end_date = _resolve_exact_date_range(from_date, to_date, year)

    # Charts are grouped by month, so any month touched by the range counts in full.
    start_date = start_date.replace(day=1)
    end_date = end_date.replace(day=monthrange(end_date.year, end_date.month)[1])

    return start_date, end_date


def _resolve_exact_date_range(from_date, to_date, year):
    if from_date and to_date:
        start_date = getdate(from_date)
        end_date = getdate(to_date)

    elif year:
        year = int(year)
        start_date = date(year, 1, 1)
        end_date = date(year, 12, 31)

    else:
        end_date = getdate(nowdate())
        start_date = _shift_months(end_date, -6)

    if start_date > end_date:
        start_date, end_date = end_date, start_date

    return start_date, end_date


def _shift_months(input_date, months):
    month_index = input_date.month - 1 + months
    year = input_date.year + month_index // 12
    month = month_index % 12 + 1
    day = min(input_date.day, 28)
    return date(year, month, day)


def _month_sequence(start_date, end_date):
    year, month = start_date.year, start_date.month
    end_year, end_month = end_date.year, end_date.month
    sequence = []

    while (year, month) <= (end_year, end_month):
        sequence.append((year, month))
        month += 1
        if month > 12:
            month = 1
            year += 1

    return sequence


def _build_flow_rows_and_aging(from_date, to_date, selected_projects, issue_scope="both"):
    conditions = [NOT_DELETED_SQL]
    params = {
        "from_date": from_date,
        "to_date": to_date,
    }

    if selected_projects:
        conditions.append("gi.gitlab_project IN %(projects)s")
        params["projects"] = tuple(selected_projects)

    if issue_scope == "parent":
        conditions.append("gi.parent_issue IS NULL")
    elif issue_scope == "child":
        conditions.append("gi.parent_issue IS NOT NULL")

    project_filter_sql = " AND ".join(conditions)

    # Opened is a flow count, same as Closed: every ticket created in the range
    # counts once toward the month it was created, regardless of its current
    # state, so a ticket opened and closed in the same or different months is
    # counted once as opened and once as closed.
    opened_rows = frappe.db.sql(
        f"""
                SELECT
                        gi.gitlab_project,
                        YEAR(gi.created_at) AS year_no,
                        MONTH(gi.created_at) AS month_no,
                        COUNT(*) AS opened
        FROM `tabGitLab Issue` gi
        WHERE gi.created_at IS NOT NULL
                    AND DATE(gi.created_at) BETWEEN %(from_date)s AND %(to_date)s
          AND {project_filter_sql}
                GROUP BY gi.gitlab_project, YEAR(gi.created_at), MONTH(gi.created_at)
        """,
        params,
        as_dict=True,
    )

    closed_rows = frappe.db.sql(
        f"""
                SELECT
                        gi.gitlab_project,
                        YEAR(gi.closed_at) AS year_no,
                        MONTH(gi.closed_at) AS month_no,
                        COUNT(*) AS closed
        FROM `tabGitLab Issue` gi
        WHERE gi.closed_at IS NOT NULL
                    AND DATE(gi.closed_at) BETWEEN %(from_date)s AND %(to_date)s
          AND gi.state = 'closed'
          AND {project_filter_sql}
                GROUP BY gi.gitlab_project, YEAR(gi.closed_at), MONTH(gi.closed_at)
        """,
        params,
        as_dict=True,
    )

    aging_rows = frappe.db.sql(
        f"""
        SELECT
            gi.gitlab_project,
                        SUM(CASE WHEN gi.aging_days <= 30 THEN 1 ELSE 0 END) AS bucket_0_30,
                        SUM(CASE WHEN gi.aging_days > 30 AND gi.aging_days <= 90 THEN 1 ELSE 0 END) AS bucket_31_90,
                        SUM(CASE WHEN gi.aging_days > 90 THEN 1 ELSE 0 END) AS bucket_gt_90,
                        SUM(CASE WHEN gi.aging_days <= 30 THEN gi.aging_days ELSE 0 END) AS sum_0_30,
                        SUM(CASE WHEN gi.aging_days > 30 AND gi.aging_days <= 90 THEN gi.aging_days ELSE 0 END) AS sum_31_90,
                        SUM(CASE WHEN gi.aging_days > 90 THEN gi.aging_days ELSE 0 END) AS sum_gt_90
        FROM `tabGitLab Issue` gi
        WHERE gi.state = 'closed'
                    AND gi.closed_at IS NOT NULL
                    AND DATE(gi.closed_at) BETWEEN %(from_date)s AND %(to_date)s
          AND {project_filter_sql}
        GROUP BY gi.gitlab_project
        """,
        params,
        as_dict=True,
    )

    opened_map = {
        (row.gitlab_project, int(row.year_no), int(row.month_no)): int(row.opened or 0)
        for row in opened_rows
        if row.month_no and row.year_no
    }
    closed_map = {
        (row.gitlab_project, int(row.year_no), int(row.month_no)): int(row.closed or 0)
        for row in closed_rows
        if row.month_no and row.year_no
    }

    project_names = _collect_project_names(opened_rows, closed_rows, aging_rows, selected_projects)
    months = _month_sequence(from_date, to_date)

    flow_rows = []
    for project in project_names:
        for index, (year_no, month_no) in enumerate(months, start=1):
            opened = opened_map.get((project, year_no, month_no), 0)
            closed = closed_map.get((project, year_no, month_no), 0)
            flow_balance = round((closed / opened) * 100, 2) if opened else 0

            flow_rows.append(
                {
                    "gitlab_project": project,
                    "month_key": f"{year_no}-{month_no:02d}",
                    "year_no": year_no,
                    "month_no": month_no,
                    "month_order": index,
                    "month": f"{month_name[month_no]} {year_no}",
                    "opened": opened,
                    "closed": closed,
                    "flow_balance": flow_balance,
                }
            )

    aging_map = {
        row.gitlab_project: {
            "bucket_0_30": int(row.bucket_0_30 or 0),
            "bucket_31_90": int(row.bucket_31_90 or 0),
            "bucket_gt_90": int(row.bucket_gt_90 or 0),
            "sum_0_30": float(row.sum_0_30 or 0),
            "sum_31_90": float(row.sum_31_90 or 0),
            "sum_gt_90": float(row.sum_gt_90 or 0),
        }
        for row in aging_rows
    }

    return flow_rows, aging_map, project_names


@frappe.whitelist()
def get_lifetime_tickets(projects=None, from_date=None, to_date=None, issue_scope=None, labels=None, label_mode=None):
	"""Lifetime Tickets on its own, so changing its label filter doesn't reload the whole dashboard."""
	only_for_desk_users()
	from_date, to_date = _resolve_date_range(from_date, to_date, None)
	return _build_lifetime_ticket_rows(
		from_date, to_date, _normalize_projects(projects), _normalize_issue_scope(issue_scope), labels, label_mode
	)


@frappe.whitelist()
def get_lifetime_label_options(txt=None):
	"""Labels for the Lifetime Tickets filter: every label the ledger has seen
	plus the synced GitLab Labels, since neither list is complete on its own."""
	only_for_desk_users()
	txt = f"%{txt or ''}%"
	labels = set(
		frappe.get_all("GitLab Issue Label Ledger", filters={"label": ["like", txt]}, pluck="label", distinct=True)
	) | set(frappe.get_all("GitLab Labels", filters={"name": ["like", txt]}, pluck="name"))
	return [{"value": label, "description": ""} for label in sorted(labels, key=str.lower)]


def _normalize_label_filter(labels, label_mode):
	"""-> (labels, mode) with mode "only" or "exclude", or ([], None) when no filter applies."""
	labels = _normalize_projects(labels)
	label_mode = (label_mode or "").strip().lower() if isinstance(label_mode, str) else ""
	if not labels or label_mode not in ("only", "exclude"):
		return [], None
	return labels, label_mode


def _label_at_month_end_sql(label_mode):
	"""Only Show / Exclude condition for a ticket that carried one of %(labels)s
	at the end of %(month_end)s, taken from the GitLab Issue Label Ledger."""
	exists_sql = """EXISTS (
		SELECT 1 FROM `tabGitLab Issue Label Ledger` lil
		WHERE lil.gitlab_issue = gi.name
		  AND lil.label IN %(labels)s
		  AND DATE(lil.added_at) <= %(month_end)s
		  AND (lil.removed_at IS NULL OR DATE(lil.removed_at) > %(month_end)s)
	)"""
	return exists_sql if label_mode == "only" else f"NOT {exists_sql}"


def _build_labelled_lifetime_ticket_rows(from_date, to_date, project_filter_sql, params, labels, label_mode):
	"""Lifetime Tickets with a label filter. Whether a ticket had a label depends
	on the month, so each month's open count is taken on its own instead of
	carried forward like the unfiltered running total."""
	label_sql = _label_at_month_end_sql(label_mode)
	open_map = {}
	closed_map = {}
	project_set = set()
	month_ends = []
	for year_no, month_no in _month_sequence(from_date, to_date):
		# The last month stops at to_date, same as the unfiltered running total
		month_end = min(date(year_no, month_no, monthrange(year_no, month_no)[1]), to_date)
		month_ends.append((year_no, month_no))
		rows = frappe.db.sql(
			f"""
			SELECT
				gi.gitlab_project,
				SUM(NOT {LIFETIME_CLOSED_BY_MONTH_END_SQL}) AS open_total,
				SUM({LIFETIME_CLOSED_BY_MONTH_END_SQL}) AS closed_total
			FROM `tabGitLab Issue` gi
			WHERE gi.created_at IS NOT NULL
			  AND DATE(gi.created_at) <= %(month_end)s
			  AND {project_filter_sql}
			  AND {label_sql}
			GROUP BY gi.gitlab_project
			""",
			dict(params, month_end=month_end, labels=tuple(labels)),
			as_dict=True,
		)
		for row in rows:
			project_set.add(row.gitlab_project)
			open_map[(row.gitlab_project, year_no, month_no)] = int(row.open_total or 0)
			closed_map[(row.gitlab_project, year_no, month_no)] = int(row.closed_total or 0)

	project_names = params.get("projects") or sorted(p for p in project_set if p)
	lifetime_rows = []
	for project in project_names:
		for month_order, (year_no, month_no) in enumerate(month_ends, start=1):
			lifetime_rows.append(
				{
					"gitlab_project": project,
					"month_key": f"{year_no}-{month_no:02d}",
					"year_no": year_no,
					"month_no": month_no,
					"month_order": month_order,
					"month": f"{month_name[month_no]} {year_no}",
					"open_total": open_map.get((project, year_no, month_no), 0),
					"closed_total": closed_map.get((project, year_no, month_no), 0),
				}
			)
	return lifetime_rows


# Same rule as the unfiltered running total: closed only once state is closed
LIFETIME_CLOSED_BY_MONTH_END_SQL = (
	"(gi.state = 'closed' AND gi.closed_at IS NOT NULL AND DATE(gi.closed_at) <= %(month_end)s)"
)


def _build_lifetime_ticket_rows(from_date, to_date, selected_projects, issue_scope="both", labels=None, label_mode=None):
	"""Lifetime Tickets = a running total, not a per-month cohort: open_total for
	a given month is how many tickets (created anytime up to that month, project-
	and scope-filtered) were still open as of that month's end, carried forward
	the same way the "Status as of the end of {month}" drilldown note already
	promises. So it counts every ticket created on/before that month, minus every
	ticket closed on/before that month — not just tickets created in that month."""
	conditions = [NOT_DELETED_SQL]
	params = {"to_date": to_date}

	if selected_projects:
		conditions.append("gi.gitlab_project IN %(projects)s")
		params["projects"] = tuple(selected_projects)

	if issue_scope == "parent":
		conditions.append("gi.parent_issue IS NULL")
	elif issue_scope == "child":
		conditions.append("gi.parent_issue IS NOT NULL")

	project_filter_sql = " AND ".join(conditions)

	opened_rows = frappe.db.sql(
		f"""
		SELECT
			gi.gitlab_project,
			YEAR(gi.created_at) AS year_no,
			MONTH(gi.created_at) AS month_no,
			COUNT(*) AS opened
		FROM `tabGitLab Issue` gi
		WHERE gi.created_at IS NOT NULL
		  AND DATE(gi.created_at) <= %(to_date)s
		  AND {project_filter_sql}
		GROUP BY gi.gitlab_project, YEAR(gi.created_at), MONTH(gi.created_at)
		""",
		params,
		as_dict=True,
	)

	closed_rows = frappe.db.sql(
		f"""
		SELECT
			gi.gitlab_project,
			YEAR(gi.closed_at) AS year_no,
			MONTH(gi.closed_at) AS month_no,
			COUNT(*) AS closed
		FROM `tabGitLab Issue` gi
		WHERE gi.closed_at IS NOT NULL
		  AND DATE(gi.closed_at) <= %(to_date)s
		  AND gi.state = 'closed'
		  AND {project_filter_sql}
		GROUP BY gi.gitlab_project, YEAR(gi.closed_at), MONTH(gi.closed_at)
		""",
		params,
		as_dict=True,
	)

	opened_map = {
		(row.gitlab_project, int(row.year_no), int(row.month_no)): int(row.opened or 0)
		for row in opened_rows
		if row.year_no and row.month_no
	}
	closed_map = {
		(row.gitlab_project, int(row.year_no), int(row.month_no)): int(row.closed or 0)
		for row in closed_rows
		if row.year_no and row.month_no
	}

	project_names = selected_projects or sorted(
		{row.gitlab_project for row in opened_rows if row.gitlab_project}
		| {row.gitlab_project for row in closed_rows if row.gitlab_project}
	)

	all_year_months = {key[1:] for key in opened_map} | {key[1:] for key in closed_map}
	earliest_year_month = min(all_year_months) if all_year_months else (from_date.year, from_date.month)
	full_months = _month_sequence(date(earliest_year_month[0], earliest_year_month[1], 1), to_date)
	visible_keys = {f"{year_no}-{month_no:02d}" for year_no, month_no in _month_sequence(from_date, to_date)}

	lifetime_rows = []
	for project in project_names:
		running_open = 0
		running_closed = 0
		month_order = 0
		for year_no, month_no in full_months:
			running_open += opened_map.get((project, year_no, month_no), 0)
			running_open -= closed_map.get((project, year_no, month_no), 0)
			running_closed += closed_map.get((project, year_no, month_no), 0)
			month_key = f"{year_no}-{month_no:02d}"
			if month_key not in visible_keys:
				continue
			month_order += 1
			lifetime_rows.append(
				{
					"gitlab_project": project,
					"month_key": month_key,
					"year_no": year_no,
					"month_no": month_no,
					"month_order": month_order,
					"month": f"{month_name[month_no]} {year_no}",
					"open_total": running_open,
					"closed_total": running_closed,
				}
			)

	# With a label filter each row also carries filtered_open_total, drawn as a
	# second bar next to the unfiltered Open bar
	labels, label_mode = _normalize_label_filter(labels, label_mode)
	if label_mode:
		filtered_open = {
			(row["gitlab_project"], row["month_key"]): row["open_total"]
			for row in _build_labelled_lifetime_ticket_rows(
				from_date, to_date, project_filter_sql, params, labels, label_mode
			)
		}
		for row in lifetime_rows:
			row["filtered_open_total"] = filtered_open.get((row["gitlab_project"], row["month_key"]), 0)

	return lifetime_rows


@frappe.whitelist()
def get_lifetime_ticket_drilldown(projects=None, issue_scope=None, year=None, month=None, lifetime_state=None, start=0, labels=None, label_mode=None):
	only_for_desk_users()
	selected_projects = _normalize_projects(projects)
	issue_scope = _normalize_issue_scope(issue_scope)
	lifetime_state = (lifetime_state or "open").strip().lower() if isinstance(lifetime_state, str) else "open"
	if lifetime_state not in ("open", "closed"):
		lifetime_state = "open"
	start = max(cint(start), 0)

	month_end = date(cint(year), cint(month), monthrange(cint(year), cint(month))[1])

	# Matches _build_lifetime_ticket_rows' running-total definition: every ticket
	# created on/before this month's end, filtered by whether it was still open
	# (or already closed) as of that same month end — not just tickets created
	# in this particular month.
	conditions = [
		NOT_DELETED_SQL,
		"gi.created_at IS NOT NULL",
		"DATE(gi.created_at) <= %(month_end)s",
	]
	params = {"month_end": month_end}

	if selected_projects:
		conditions.append("gi.gitlab_project IN %(projects)s")
		params["projects"] = tuple(selected_projects)

	if issue_scope == "parent":
		conditions.append("gi.parent_issue IS NULL")
	elif issue_scope == "child":
		conditions.append("gi.parent_issue IS NOT NULL")

	if lifetime_state == "open":
		conditions.append("(gi.closed_at IS NULL OR DATE(gi.closed_at) > %(month_end)s)")
	else:
		conditions.append("gi.closed_at IS NOT NULL AND DATE(gi.closed_at) <= %(month_end)s")

	labels, label_mode = _normalize_label_filter(labels, label_mode)
	if label_mode:
		conditions.append(_label_at_month_end_sql(label_mode))
		params["labels"] = tuple(labels)

	where_sql = " AND ".join(conditions)

	total = frappe.db.sql(
		f"SELECT COUNT(*) AS total FROM `tabGitLab Issue` gi WHERE {where_sql}",
		params,
		as_dict=True,
	)[0].total

	rows = frappe.db.sql(
		f"""
		SELECT
			gi.name,
			gi.issue_id,
			gi.title,
			gi.state,
			gi.gitlab_project,
			gi.created_at,
			gi.closed_at,
			gi.assignee,
			gi.issue_url,
			DATEDIFF(DATE(gi.closed_at), DATE(gi.created_at)) AS lead_time_days
		FROM `tabGitLab Issue` gi
		WHERE {where_sql}
		ORDER BY gi.created_at DESC
		LIMIT {DRILLDOWN_ROW_LIMIT}
		OFFSET {start}
		""",
		params,
		as_dict=True,
	)

	project_titles = _get_project_titles(sorted({row.gitlab_project for row in rows if row.gitlab_project}))

	return {
		"total": int(total or 0),
		"rows": rows,
		"start": start,
		"limit": DRILLDOWN_ROW_LIMIT,
		"project_titles": project_titles,
	}


LEAD_TIME_ROLLING_PERIODS = {
    "last_month": 1,
    "last_3_months": 3,
    "last_6_months": 6,
    "last_12_months": 12,
}


def _build_lead_time_kpis(from_date, to_date, selected_projects, issue_scope="both"):
    conditions = [NOT_DELETED_SQL]
    params = {}

    if selected_projects:
        conditions.append("gi.gitlab_project IN %(projects)s")
        params["projects"] = tuple(selected_projects)

    if issue_scope == "parent":
        conditions.append("gi.parent_issue IS NULL")
    elif issue_scope == "child":
        conditions.append("gi.parent_issue IS NOT NULL")

    project_filter_sql = " AND ".join(conditions)

    filtered_params = dict(params)
    filtered_params["from_date"] = from_date
    filtered_params["to_date"] = to_date

    filtered_row = frappe.db.sql(
        f"""
        SELECT AVG(DATEDIFF(DATE(gi.closed_at), DATE(gi.created_at))) AS avg_lead_time
        FROM `tabGitLab Issue` gi
        WHERE gi.state = 'closed'
          AND gi.created_at IS NOT NULL
          AND gi.closed_at IS NOT NULL
          AND DATE(gi.closed_at) BETWEEN %(from_date)s AND %(to_date)s
          AND {project_filter_sql}
        """,
        filtered_params,
        as_dict=True,
    )

    rolling = {}
    for key, months in LEAD_TIME_ROLLING_PERIODS.items():
        rolling_row = frappe.db.sql(
            f"""
            SELECT AVG(DATEDIFF(DATE(gi.closed_at), DATE(gi.created_at))) AS avg_lead_time
            FROM `tabGitLab Issue` gi
            WHERE gi.state = 'closed'
              AND gi.created_at IS NOT NULL
              AND gi.closed_at IS NOT NULL
              AND DATE(gi.closed_at) >= DATE_SUB(CURDATE(), INTERVAL {months} MONTH)
              AND {project_filter_sql}
            """,
            params,
            as_dict=True,
        )
        rolling[key] = _round_avg(rolling_row[0].avg_lead_time if rolling_row else None)

    return {
        "filtered": _round_avg(filtered_row[0].avg_lead_time if filtered_row else None),
        "rolling": rolling,
    }


def _format_lead_time_response(from_date, to_date, selected_projects, issue_scope, compare_to_company):
    combined = _build_lead_time_kpis(from_date, to_date, selected_projects, issue_scope)

    if len(selected_projects) > 1:
        project_lead_times = [
            {
                "project": project,
                **_build_lead_time_kpis(from_date, to_date, [project], issue_scope),
            }
            for project in selected_projects
        ]
        return {
            "mode": "project_compare",
            "project": None,
            "filtered": combined["filtered"],
            "rolling": combined["rolling"],
            "project_lead_times": project_lead_times,
        }

    if len(selected_projects) == 1:
        result = {
            "mode": "single",
            "project": selected_projects[0],
            "filtered": combined["filtered"],
            "rolling": combined["rolling"],
            "project_lead_times": [],
        }
        if compare_to_company:
            result["company"] = _build_lead_time_kpis(from_date, to_date, [], issue_scope)
        return result

    return {
        "mode": "combined",
        "project": None,
        "filtered": combined["filtered"],
        "rolling": combined["rolling"],
        "project_lead_times": [],
    }


def _build_touch_time_kpis(from_date, to_date, selected_projects, issue_scope="both"):
    """Touch Time = total Timesheet Record time logged against a ticket, counted
    as long as the Timesheet Record's parent Timesheet is Draft or Submitted (not
    Cancelled) (in calendar days, i.e. hours / 24, to stay comparable with Lead
    Time's days), averaged over the same closed-ticket population used for Lead
    Time. Tickets with no counted timesheet are excluded from the average, same
    as Lead Time already excludes tickets without a closed_at."""
    conditions = [NOT_DELETED_SQL]
    params = {}

    if selected_projects:
        conditions.append("gi.gitlab_project IN %(projects)s")
        params["projects"] = tuple(selected_projects)

    if issue_scope == "parent":
        conditions.append("gi.parent_issue IS NULL")
    elif issue_scope == "child":
        conditions.append("gi.parent_issue IS NOT NULL")

    project_filter_sql = " AND ".join(conditions)

    touch_join = f"JOIN ({TOUCH_TIME_SUBQUERY_SQL}) tr ON tr.gitlab_issue = gi.name"

    filtered_params = dict(params)
    filtered_params["from_date"] = from_date
    filtered_params["to_date"] = to_date

    filtered_row = frappe.db.sql(
        f"""
        SELECT AVG(tr.touch_seconds) / 86400 AS avg_touch_time
        FROM `tabGitLab Issue` gi
        {touch_join}
        WHERE gi.state = 'closed'
          AND gi.created_at IS NOT NULL
          AND gi.closed_at IS NOT NULL
          AND DATE(gi.closed_at) BETWEEN %(from_date)s AND %(to_date)s
          AND {project_filter_sql}
        """,
        filtered_params,
        as_dict=True,
    )

    rolling = {}
    for key, months in LEAD_TIME_ROLLING_PERIODS.items():
        rolling_row = frappe.db.sql(
            f"""
            SELECT AVG(tr.touch_seconds) / 86400 AS avg_touch_time
            FROM `tabGitLab Issue` gi
            {touch_join}
            WHERE gi.state = 'closed'
              AND gi.created_at IS NOT NULL
              AND gi.closed_at IS NOT NULL
              AND DATE(gi.closed_at) >= DATE_SUB(CURDATE(), INTERVAL {months} MONTH)
              AND {project_filter_sql}
            """,
            params,
            as_dict=True,
        )
        rolling[key] = _round_avg(rolling_row[0].avg_touch_time if rolling_row else None)

    return {
        "filtered": _round_avg(filtered_row[0].avg_touch_time if filtered_row else None),
        "rolling": rolling,
    }


def _format_touch_time_response(from_date, to_date, selected_projects, issue_scope, compare_to_company):
    """Mirrors _format_lead_time_response's mode/shape exactly, so the frontend can
    pair up matching rows by project/mode when computing Touch Time as a percentage
    of Lead Time."""
    combined = _build_touch_time_kpis(from_date, to_date, selected_projects, issue_scope)

    if len(selected_projects) > 1:
        project_touch_times = [
            {
                "project": project,
                **_build_touch_time_kpis(from_date, to_date, [project], issue_scope),
            }
            for project in selected_projects
        ]
        return {
            "mode": "project_compare",
            "project": None,
            "filtered": combined["filtered"],
            "rolling": combined["rolling"],
            "project_touch_times": project_touch_times,
        }

    if len(selected_projects) == 1:
        result = {
            "mode": "single",
            "project": selected_projects[0],
            "filtered": combined["filtered"],
            "rolling": combined["rolling"],
            "project_touch_times": [],
        }
        if compare_to_company:
            result["company"] = _build_touch_time_kpis(from_date, to_date, [], issue_scope)
        return result

    return {
        "mode": "combined",
        "project": None,
        "filtered": combined["filtered"],
        "rolling": combined["rolling"],
        "project_touch_times": [],
    }


def _build_cycle_time_kpis(from_date, to_date, selected_projects, issue_scope="both"):
    """Cycle Time = days from gi.cycle_time_started_at (the first Timesheet Record
    logged on/after the Cycle Time Trigger Label was set — see
    gitlab_utils.sync_cycle_time_start) to the last qualifying Timesheet Record
    logged on the issue on/before it closed. Negative results (a Timesheet
    Record logged after closed_at resolved cycle_time_started_at) are treated
    as NULL — see _cycle_time_days_expr."""
    conditions = [NOT_DELETED_SQL]
    params = {}

    if selected_projects:
        conditions.append("gi.gitlab_project IN %(projects)s")
        params["projects"] = tuple(selected_projects)

    if issue_scope == "parent":
        conditions.append("gi.parent_issue IS NULL")
    elif issue_scope == "child":
        conditions.append("gi.parent_issue IS NOT NULL")

    project_filter_sql = " AND ".join(conditions)
    cycle_end_join = f"LEFT JOIN ({CYCLE_TIME_END_SUBQUERY_SQL}) cycle_end ON cycle_end.gitlab_issue = gi.name"
    cycle_end_expr = _cycle_time_days_expr()

    filtered_params = dict(params)
    filtered_params["from_date"] = from_date
    filtered_params["to_date"] = to_date

    filtered_row = frappe.db.sql(
        f"""
        SELECT AVG({cycle_end_expr}) AS avg_cycle_time
        FROM `tabGitLab Issue` gi
        {cycle_end_join}
        WHERE gi.state = 'closed'
          AND gi.cycle_time_started_at IS NOT NULL
          AND gi.closed_at IS NOT NULL
          AND DATE(gi.closed_at) BETWEEN %(from_date)s AND %(to_date)s
          AND {project_filter_sql}
        """,
        filtered_params,
        as_dict=True,
    )

    rolling = {}
    for key, months in LEAD_TIME_ROLLING_PERIODS.items():
        rolling_row = frappe.db.sql(
            f"""
            SELECT AVG({cycle_end_expr}) AS avg_cycle_time
            FROM `tabGitLab Issue` gi
            {cycle_end_join}
            WHERE gi.state = 'closed'
              AND gi.cycle_time_started_at IS NOT NULL
              AND gi.closed_at IS NOT NULL
              AND DATE(gi.closed_at) >= DATE_SUB(CURDATE(), INTERVAL {months} MONTH)
              AND {project_filter_sql}
            """,
            params,
            as_dict=True,
        )
        rolling[key] = _round_avg(rolling_row[0].avg_cycle_time if rolling_row else None)

    return {
        "filtered": _round_avg(filtered_row[0].avg_cycle_time if filtered_row else None),
        "rolling": rolling,
    }


def _format_cycle_time_response(from_date, to_date, selected_projects, issue_scope, compare_to_company):
    """Mirrors _format_touch_time_response's mode/shape."""
    combined = _build_cycle_time_kpis(from_date, to_date, selected_projects, issue_scope)

    if len(selected_projects) > 1:
        project_cycle_times = [
            {
                "project": project,
                **_build_cycle_time_kpis(from_date, to_date, [project], issue_scope),
            }
            for project in selected_projects
        ]
        return {
            "mode": "project_compare",
            "project": None,
            "filtered": combined["filtered"],
            "rolling": combined["rolling"],
            "project_cycle_times": project_cycle_times,
        }

    if len(selected_projects) == 1:
        result = {
            "mode": "single",
            "project": selected_projects[0],
            "filtered": combined["filtered"],
            "rolling": combined["rolling"],
            "project_cycle_times": [],
        }
        if compare_to_company:
            result["company"] = _build_cycle_time_kpis(from_date, to_date, [], issue_scope)
        return result

    return {
        "mode": "combined",
        "project": None,
        "filtered": combined["filtered"],
        "rolling": combined["rolling"],
        "project_cycle_times": [],
    }


def _round_avg(value):
    if value is None:
        return None
    return round(float(value), 2)


def _bucket_avg(total_days, count):
    if not count:
        return None
    return round(total_days / count, 1)


def _collect_project_names(opened_rows, closed_rows, aging_rows, selected_projects):
    if selected_projects:
        return selected_projects

    names = set()
    for row in opened_rows:
        names.add(row.gitlab_project)
    for row in closed_rows:
        names.add(row.gitlab_project)
    for row in aging_rows:
        names.add(row.gitlab_project)

    return sorted(names)


def _aggregate_monthly_totals(flow_rows):
    by_month = {}

    for row in flow_rows:
        month_key = row.get("month_key")
        if not month_key:
            continue

        if month_key not in by_month:
            by_month[month_key] = {
                "month_key": month_key,
                "year_no": row.get("year_no"),
                "month_no": row.get("month_no"),
                "month_order": row.get("month_order") or 0,
                "month": row.get("month") or month_key,
                "opened": 0,
                "closed": 0,
            }

        by_month[month_key]["opened"] += int(row.get("opened") or 0)
        by_month[month_key]["closed"] += int(row.get("closed") or 0)

    totals = []
    for month_key, month_data in by_month.items():
        opened = month_data["opened"]
        closed = month_data["closed"]
        flow_balance = round((closed / opened) * 100, 2) if opened else 0

        totals.append(
            {
                "gitlab_project": "__company__",
                "month_key": month_key,
                "year_no": month_data.get("year_no"),
                "month_no": month_data.get("month_no"),
                "month_order": month_data.get("month_order") or 0,
                "month": month_data.get("month") or month_key,
                "opened": opened,
                "closed": closed,
                "flow_balance": flow_balance,
            }
        )

    totals.sort(key=lambda item: ((item.get("month_order") or 0), item.get("month_key") or ""))
    return totals


def _aggregate_aging_totals(aging_map):
    total_0_30 = sum((row or {}).get("bucket_0_30", 0) for row in aging_map.values())
    total_31_90 = sum((row or {}).get("bucket_31_90", 0) for row in aging_map.values())
    total_gt_90 = sum((row or {}).get("bucket_gt_90", 0) for row in aging_map.values())
    sum_0_30 = sum((row or {}).get("sum_0_30", 0) for row in aging_map.values())
    sum_31_90 = sum((row or {}).get("sum_31_90", 0) for row in aging_map.values())
    sum_gt_90 = sum((row or {}).get("sum_gt_90", 0) for row in aging_map.values())

    return {
        "bucket_0_30": int(total_0_30),
        "bucket_31_90": int(total_31_90),
        "bucket_gt_90": int(total_gt_90),
        "avg_0_30": _bucket_avg(sum_0_30, total_0_30),
        "avg_31_90": _bucket_avg(sum_31_90, total_31_90),
        "avg_gt_90": _bucket_avg(sum_gt_90, total_gt_90),
    }


def _get_project_titles(project_names):
    if not project_names:
        return {}

    rows = frappe.get_all(
        "GitLab Project",
        filters={"name": ["in", project_names]},
        fields=["name", "title"],
        limit_page_length=0,
    )

    title_map = {}
    for row in rows:
        title_map[row.name] = row.title or row.name

    for name in project_names:
        if name not in title_map:
            title_map[name] = name

    return title_map


def _format_aging_response(aging_map, selected_projects, project_names):
    compare_projects = selected_projects or project_names
    project_buckets = []

    empty_values = {
        "bucket_0_30": 0,
        "bucket_31_90": 0,
        "bucket_gt_90": 0,
        "sum_0_30": 0,
        "sum_31_90": 0,
        "sum_gt_90": 0,
    }

    for project in compare_projects:
        values = aging_map.get(project, empty_values)
        project_buckets.append(
            {
                "project": project,
                "bucket_0_30": values["bucket_0_30"],
                "bucket_31_90": values["bucket_31_90"],
                "bucket_gt_90": values["bucket_gt_90"],
                "avg_0_30": _bucket_avg(values.get("sum_0_30", 0), values["bucket_0_30"]),
                "avg_31_90": _bucket_avg(values.get("sum_31_90", 0), values["bucket_31_90"]),
                "avg_gt_90": _bucket_avg(values.get("sum_gt_90", 0), values["bucket_gt_90"]),
            }
        )

    if len(selected_projects) == 1 and selected_projects[0] in aging_map:
        project = selected_projects[0]
        values = aging_map[project]
        return {
            "mode": "single",
            "project": project,
            "bucket_0_30": values["bucket_0_30"],
            "bucket_31_90": values["bucket_31_90"],
            "bucket_gt_90": values["bucket_gt_90"],
            "avg_0_30": _bucket_avg(values.get("sum_0_30", 0), values["bucket_0_30"]),
            "avg_31_90": _bucket_avg(values.get("sum_31_90", 0), values["bucket_31_90"]),
            "avg_gt_90": _bucket_avg(values.get("sum_gt_90", 0), values["bucket_gt_90"]),
            "project_buckets": project_buckets,
        }

    if len(selected_projects) > 1:
        total_0_30 = sum(v["bucket_0_30"] for v in aging_map.values())
        total_31_90 = sum(v["bucket_31_90"] for v in aging_map.values())
        total_gt_90 = sum(v["bucket_gt_90"] for v in aging_map.values())
        sum_0_30 = sum(v.get("sum_0_30", 0) for v in aging_map.values())
        sum_31_90 = sum(v.get("sum_31_90", 0) for v in aging_map.values())
        sum_gt_90 = sum(v.get("sum_gt_90", 0) for v in aging_map.values())

        return {
            "mode": "project_compare",
            "project": None,
            "bucket_0_30": total_0_30,
            "bucket_31_90": total_31_90,
            "bucket_gt_90": total_gt_90,
            "avg_0_30": _bucket_avg(sum_0_30, total_0_30),
            "avg_31_90": _bucket_avg(sum_31_90, total_31_90),
            "avg_gt_90": _bucket_avg(sum_gt_90, total_gt_90),
            "project_buckets": project_buckets,
        }

    total_0_30 = sum(v["bucket_0_30"] for v in aging_map.values())
    total_31_90 = sum(v["bucket_31_90"] for v in aging_map.values())
    total_gt_90 = sum(v["bucket_gt_90"] for v in aging_map.values())
    sum_0_30 = sum(v.get("sum_0_30", 0) for v in aging_map.values())
    sum_31_90 = sum(v.get("sum_31_90", 0) for v in aging_map.values())
    sum_gt_90 = sum(v.get("sum_gt_90", 0) for v in aging_map.values())

    return {
        "mode": "combined",
        "project": None,
        "bucket_0_30": total_0_30,
        "bucket_31_90": total_31_90,
        "bucket_gt_90": total_gt_90,
        "avg_0_30": _bucket_avg(sum_0_30, total_0_30),
        "avg_31_90": _bucket_avg(sum_31_90, total_31_90),
        "avg_gt_90": _bucket_avg(sum_gt_90, total_gt_90),
        "project_buckets": project_buckets,
    }
