import frappe
from calendar import monthrange
from datetime import date
from frappe import _
from frappe.model import get_permitted_fields
from frappe.query_builder.functions import DateFormat, Sum
from frappe.utils import flt, get_last_day
from pypika.terms import Case
from phamos.phamos.team_capacity_utils import get_team_employees, calculate_live_team_capacity


def _month_range(from_month, to_month):
    """Return 'YYYY-MM' strings from from_month to to_month inclusive."""
    if not from_month or not to_month:
        return []
    start_year, start_mon = (int(p) for p in from_month.split('-'))
    end_year, end_mon = (int(p) for p in to_month.split('-'))
    months = []
    year, mon = start_year, start_mon
    while (year, mon) <= (end_year, end_mon):
        months.append(f"{year:04d}-{mon:02d}")
        mon += 1
        if mon > 12:
            mon = 1
            year += 1
    return months


def get_team_capacity_avg(from_month=None, to_month=None, teams=None):
    conditions = []
    values = []

    if teams:
        placeholders = ", ".join(["%s"] * len(teams))
        conditions.append(f"team IN ({placeholders})")
        values.extend(teams)

    if from_month:
        conditions.append("date >= %s")
        values.append(from_month + "-01")

    if to_month:
        conditions.append("date <= LAST_DAY(%s)")
        values.append(to_month + "-01")

    where_clause = " AND ".join(conditions)
    if where_clause:
        where_clause = "WHERE " + where_clause

    ledger_result = frappe.db.sql(f"""
        SELECT
            DATE_FORMAT(date, '%%Y-%%m') AS month_and_year,
            COALESCE(SUM(total_team_capacity_daily), 0) AS avg_capacity
        FROM `tabTeam Capacity Ledger`
        {where_clause}
        GROUP BY DATE_FORMAT(date, '%%Y-%%m')
        ORDER BY month_and_year
    """, values, as_dict=True)

    capacity_by_month = {row.month_and_year: row.avg_capacity for row in ledger_result}

    # The Team Capacity Ledger only has entries for dates the nightly job has
    # already run for (today and earlier), so future months are missing here.
    # Compute those live instead of leaving them out, so approved Leave
    # Applications still reduce future capacity, matching Team Capacity Overview.
    missing_months = [m for m in _month_range(from_month, to_month) if m not in capacity_by_month]
    if missing_months:
        team_employees = get_team_employees(teams)
        employees = [emp for emps in team_employees.values() for emp in emps]
        for month in missing_months:
            year, mon = (int(p) for p in month.split('-'))
            month_start = date(year, mon, 1)
            month_end = date(year, mon, monthrange(year, mon)[1])
            capacity_by_month[month] = calculate_live_team_capacity(employees, month_start, month_end)

    return [
        {"month_and_year": month, "avg_capacity": capacity_by_month[month]}
        for month in sorted(capacity_by_month)
    ]



def _timesheet_filter_rows(filters):
    """[doctype, field, condition, value] rows of the page's Filter button (#2291), on Timesheet and
    its time logs only. Fields the user may not read are refused: a filter on a costing field would
    tell its value by which hours stay in the chart (#2411)."""
    rows = frappe.parse_json(filters) if isinstance(filters, str) else filters
    if not rows:
        return []
    if not isinstance(rows, list) or not all(isinstance(row, (list, tuple)) and len(row) >= 4 for row in rows):
        frappe.throw(_("Filters must be a list of [doctype, field, condition, value] rows."))

    allowed = {
        "Timesheet": get_permitted_fields("Timesheet"),
        "Timesheet Detail": get_permitted_fields("Timesheet Detail", parenttype="Timesheet"),
    }
    for row in rows:
        if row[1] not in allowed.get(row[0], ()):
            frappe.throw(_("You cannot filter Timesheets by {0}.").format(row[1]), frappe.PermissionError)
    return [list(row[:4]) for row in rows]


def _matching_timesheets(rows, from_month, to_month):
    """Names of the Timesheets that match the filter and that the user may read, in the months shown."""
    if from_month:
        rows = [*rows, ["Timesheet", "start_date", ">=", from_month + "-01"]]
    if to_month:
        rows = [*rows, ["Timesheet", "start_date", "<=", get_last_day(to_month + "-01")]]
    # get_list, not get_all: role and user permissions decide which Timesheets count.
    # distinct: a filter on a time log joins the logs and would repeat the Timesheet.
    return frappe.get_list("Timesheet", filters=rows, pluck="name", distinct=True, order_by=None)


def _hours_from_timesheets(implementations, timesheets):
    """Hours per Implementation and month, added up from these Timesheets by the same rules as
    Implementation.add_resource_planning (month of the start date, cancelled ones left out)."""
    if not implementations or not timesheets:
        return []

    Timesheet = frappe.qb.DocType("Timesheet")
    Log = frappe.qb.DocType("Timesheet Detail")
    Project = frappe.qb.DocType("Project")
    month = DateFormat(Timesheet.start_date, "%Y-%m")
    billable = Case().when(Log.is_billable == 1, Log.billing_hours).else_(0)
    rows = (
        frappe.qb.from_(Timesheet)
        .join(Log)
        .on(Log.parent == Timesheet.name)
        .join(Project)
        .on(Project.name == Log.project)
        .select(
            Project.custom_implementation.as_("implementation_name"),
            month.as_("month_and_year"),
            Sum(Log.hours).as_("total_time"),
            Sum(billable).as_("billable_time_spent"),
        )
        .where(Timesheet.docstatus != 2)
        .where(Timesheet.name.isin(timesheets))
        .where(Project.custom_implementation.isin(implementations))
        .groupby(Project.custom_implementation, month)
        .orderby(month)
    ).run(as_dict=True)
    for row in rows:
        row.non_billable_time_spent = flt(row.total_time) - flt(row.billable_time_spent)
    return rows


@frappe.whitelist()
def get_chart_data(
    from_date=None, to_date=None, team=None, implementation=None, department=None, timesheet_filters=None
):
    """Hours per Implementation and month with prediction and capacity, for the dashboard's chart.

    With `timesheet_filters` (#2291) the hours are added up from the matching Timesheets the user may
    read. Prediction and capacity are not kept per Timesheet, so they are left out then.
    """
    # Hours of Timesheets, stored on Implementations: who may read one of the two may see the chart.
    # Without this check any logged-in user, portal users included, could read them here.
    if not frappe.has_permission("Implementation", "read"):
        frappe.has_permission("Timesheet", "read", throw=True)
    timesheet_filters = _timesheet_filter_rows(timesheet_filters)

    from_month = from_date[:7] if from_date else None
    to_month = to_date[:7] if to_date else None
    team_list = [t.strip() for t in team.split(',') if t.strip()] if team else []
    department_list = [d.strip() for d in department.split(',') if d.strip()] if department else []

    def is_within_range(month_year):
        return (not from_month or month_year >= from_month) and (not to_month or month_year <= to_month)

    planning = []
    prediction = []
    implementation_teams = {}  # Map implementation name to team

    if implementation:
        impl_list = [i.strip() for i in implementation.split(',') if i.strip()]
        for impl_name in impl_list:
            full_doc = frappe.get_cached_doc("Implementation", impl_name)
            implementation_teams[impl_name] = full_doc.team or "Unassigned"
            
            for row in (full_doc.resource_planning or []):
                row_dict = row.as_dict()
                row_dict["implementation_name"] = impl_name
                planning.append(row_dict)

            for row in (full_doc.resource_planning_prediction or []):
                row_dict = row.as_dict()
                row_dict["implementation_name"] = impl_name
                prediction.append(row_dict)
    else:
        filters = {}
        if team_list:
            filters["team"] = ["in", team_list]
        if department_list:
            filters["department"] = ["in", department_list]

        # Get implementations that should NOT be excluded (i.e., not purely internal)
        all_impls = frappe.get_all("Implementation", filters=filters, fields=["name", "team"])
        impl_names = [impl.name for impl in all_impls]

        # Identify implementations that only have internal projects (to exclude them)
        internal_only_implementations = set()
        if impl_names:
            all_projects = frappe.get_all(
                "Project",
                filters={"custom_implementation": ["in", impl_names]},
                fields=["custom_implementation", "custom_is_internal_project"]
            )

            projects_by_implementation = {}
            for project in all_projects:
                impl_name = project.get("custom_implementation")
                if not impl_name:
                    continue
                projects_by_implementation.setdefault(impl_name, []).append(project)

            for impl_name, projects in projects_by_implementation.items():
                # Keep existing behavior: only mark internal-only when projects exist and all are internal.
                if projects and all((project.get("custom_is_internal_project") or 0) == 1 for project in projects):
                    internal_only_implementations.add(impl_name)
        
        for impl in all_impls:
            # Skip implementations that are purely internal (they'll be aggregated separately)
            if impl.name in internal_only_implementations:
                continue
                
            implementation_teams[impl.name] = impl.team or "Unassigned"
            full_doc = frappe.get_cached_doc("Implementation", impl.name)
            
            for row in (full_doc.resource_planning or []):
                row_dict = row.as_dict()
                row_dict["implementation_name"] = impl.name
                planning.append(row_dict)

            for row in (full_doc.resource_planning_prediction or []):
                row_dict = row.as_dict()
                row_dict["implementation_name"] = impl.name
                prediction.append(row_dict)

    timesheets = None
    if timesheet_filters:
        timesheets = _matching_timesheets(timesheet_filters, from_month, to_month)
        planning = _hours_from_timesheets(list(implementation_teams), timesheets)
        prediction = []

    # 🔹 Internal Projects - Get billable/non-billable breakdown
    internal_projects = frappe.get_all(
        "Project",
        filters={"custom_is_internal_project": 1},
        pluck="name"
    )

    internal_project_data = []
    if internal_projects and (timesheets is None or timesheets):
        placeholders = ', '.join(['%s'] * len(internal_projects))
        only_matching = ""
        values = list(internal_projects)
        if timesheets:
            only_matching = f"AND t.name IN ({', '.join(['%s'] * len(timesheets))})"
            values += timesheets
        internal_project_data = frappe.db.sql(f"""
            SELECT 
                DATE_FORMAT(tl.from_time, '%%Y-%%m') as month_and_year,
                SUM(CASE WHEN tl.is_billable = 1 THEN tl.hours ELSE 0 END) as billable_time_spent,
                SUM(CASE WHEN COALESCE(tl.is_billable, 0) = 0 THEN tl.hours ELSE 0 END) as non_billable_time_spent,
                'Internal Projects' as implementation_name
            FROM `tabTimesheet` t
            JOIN `tabTimesheet Detail` tl ON tl.parent = t.name
            WHERE t.parent_project IN ({placeholders})
              AND t.docstatus IN (1,0)
              {only_matching}
            GROUP BY DATE_FORMAT(tl.from_time, '%%Y-%%m')
            ORDER BY month_and_year
        """, values, as_dict=True)
    
    # Add Internal Projects to implementation_teams mapping
    if internal_project_data:
        implementation_teams['Internal Projects'] = 'Internal Projects'

    # Filter by date
    planning_filtered = [row for row in planning if row.month_and_year and is_within_range(row.month_and_year)]
    prediction_filtered = [row for row in prediction if row.month_and_year and is_within_range(row.month_and_year)]
    internal_project_filtered = [row for row in internal_project_data if row.month_and_year and is_within_range(row.month_and_year)]

    team_capacity_avg = []
    if not timesheet_filters:
        team_capacity_avg = get_team_capacity_avg(
            from_month=from_month,
            to_month=to_month,
            teams=team_list
        )
    return {
        "filtered_by_timesheets": bool(timesheet_filters),
        "planning": planning_filtered,
        "prediction": prediction_filtered,
        "internal_projects": internal_project_filtered,
        "implementation_teams": implementation_teams,
        "team_capacity_avg": team_capacity_avg 
    }
