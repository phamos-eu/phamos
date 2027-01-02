# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Backend of the Implementation Cockpit (phamos/phamos#1670, scaffold #1671).

The cockpit serves two kinds of users:

- customer users (website users): they see the Implementations where one of their Contacts is
  a stakeholder of organisation "Customer" and `show_on_customer_portal` is set;
- internal users (System Users): they see the Implementations they may read in Desk.

Every endpoint resolves that scope first and returns allow-listed fields only. Internal fields
(`forecast`, `notes`, the internal statuses) never leave the server, not even for internal
users, so they see what the customer sees.
"""

import json
from datetime import timezone
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.query_builder import Order
from frappe.query_builder.functions import Coalesce, Count, NullIf, Sum
from frappe.utils import (
	add_days,
	add_months,
	cint,
	flt,
	formatdate,
	get_datetime,
	get_system_timezone,
	getdate,
	now_datetime,
	today,
)
from frappe.utils.html_utils import sanitize_html

from phamos.api.issue_common import update_status
from phamos.gitlab_integration.gitlab_utils import _system_to_utc
from phamos.gitlab_integration.milestone_ledger import LEDGER_DOCTYPE as MILESTONE_LEDGER
from phamos.phamos.doctype.implementation_chapter.burn_up import burn_up_points, chapter_stays, pace, scope_since
from phamos.phamos.doctype.implementation_chapter.critical_path import critical_path, dependency_conflict
from phamos.phamos.doctype.implementation_change.implementation_change import (
	AWAITING as AWAITING_CUSTOMER,
	OPEN as OPEN_CHANGE_STATUSES,
	TITLE_FIELDS,
	proposer_side,
	side_of,
)
from phamos.phamos.doctype.implementation_change.ranking import (
	RANKED_CHAPTER_STATUSES,
	OrderRows,
	in_order,
	is_order,
	latest_orders,
	order_label,
)
from phamos.phriend.setup import MERGED_STATUS
from phamos.setup.implementation_cockpit import IMPLEMENTATION_ROLE

# Fields of Implementation the cockpit may send. Anything else stays on the server.
OVERVIEW_FIELDS = (
	"name",
	"customer",
	"status",
	"maturity_level",
	"trend",
	"status_statement",
	"start_date",
	"review_cadence",
	"next_review_due",
	"account_manager",
)

# Customer-facing wording of Implementation.status; "Escalated" is internal (#1675).
STATUS_LABELS = {
	"Open": "Active",
	"Reactivated": "Active",
	"Escalated": "Active",
	"Hold": "Paused",
	"Completed": "Completed",
	"Cancelled": "Cancelled",
}


def check_app_permission():
	"""Show the cockpit on the Apps screen for users who can see at least one Implementation."""
	if frappe.session.user == "Guest":
		return False
	return bool(_allowed_implementations())


def can_open_chat(user, implementation):
	"""Whether `user` may be in the Implementation's chat (#2475): phamos staff who may see it.
	Customers stay out for now."""
	if not user or user == "Guest" or not implementation:
		return False
	if not is_internal_user(user) or not has_internal_access(user):
		return False
	# Respects User Permissions like Desk does (as _allowed_implementations).
	return bool(frappe.has_permission("Implementation", "read", doc=implementation, user=user))


def is_internal_user(user=None):
	return frappe.get_cached_value("User", user or frappe.session.user, "user_type") == "System User"


def has_internal_access(user=None):
	"""phamos staff get in with the cockpit role or as System Manager (#1671, pattern of #1946).

	All internal users with access see everything for now; finer internal roles may follow
	(GDPR), so the check stays in this one place.
	"""
	roles = frappe.get_roles(user or frappe.session.user)
	return IMPLEMENTATION_ROLE in roles or "System Manager" in roles


def _allowed_implementations():
	"""Names of the Implementations the session user may open in the cockpit."""
	user = frappe.session.user
	if user == "Guest":
		return []
	if is_internal_user(user):
		if not has_internal_access(user):
			return []
		# Respects User Permissions like Desk does.
		return frappe.get_list("Implementation", pluck="name", order_by="name asc")
	return _customer_implementations(user)


def _customer_implementations(user):
	"""Implementations where a Contact of `user` is a Customer stakeholder."""
	contacts = frappe.get_all("Contact", filters={"user": user}, pluck="name")
	email = frappe.db.get_value("User", user, "email")
	stakeholder = frappe.qb.DocType("Implementation Stakeholder")
	conditions = stakeholder.email == email if email else None
	if contacts:
		by_contact = stakeholder.contact.isin(contacts)
		conditions = by_contact if conditions is None else (conditions | by_contact)
	if conditions is None:
		return []
	parents = (
		frappe.qb.from_(stakeholder)
		.select(stakeholder.parent)
		.distinct()
		.where(stakeholder.parenttype == "Implementation")
		.where(stakeholder.stakeholder_organisation == "Customer")
		.where(conditions)
		.run(pluck=True)
	)
	if not parents:
		return []
	return frappe.get_all(
		"Implementation",
		filters={"name": ["in", parents], "show_on_customer_portal": 1},
		pluck="name",
		order_by="name asc",
	)


def _require_implementation(implementation):
	if not implementation or implementation not in _allowed_implementations():
		frappe.throw(_("You do not have access to this implementation."), frappe.PermissionError)


@frappe.whitelist()
def get_scope():
	"""Customers and their Implementations the session user may choose from.

	The picker (#1672) sets a level automatically when it has one option and shows it read-only
	when the user has no choice there.
	"""
	names = _allowed_implementations()
	rows = (
		frappe.get_all(
			"Implementation",
			filters={"name": ["in", names]},
			fields=["name", "customer", "maturity_level", "status"],
			order_by="name asc",
		)
		if names
		else []
	)
	customers = {}
	for row in rows:
		key = row.customer or ""
		if key not in customers:
			info = (
				frappe.db.get_value("Customer", key, ["customer_name", "image"], as_dict=True)
				if key
				else None
			) or {}
			customers[key] = {
				"name": key,
				"customer_name": info.get("customer_name") or key or _("No customer"),
				"image": info.get("image"),
				"implementations": [],
			}
		customers[key]["implementations"].append(
			{
				"name": row.name,
				"phase": _phase_label(row.maturity_level),
				"status": STATUS_LABELS.get(row.status, row.status),
			}
		)
	return {
		"is_internal": is_internal_user(),
		"customers": sorted(customers.values(), key=lambda c: c["customer_name"].lower()),
	}


@frappe.whitelist()
def get_overview(implementation):
	"""Allow-listed basics of one Implementation for the Overview page."""
	_require_implementation(implementation)
	doc = frappe.db.get_value("Implementation", implementation, OVERVIEW_FIELDS, as_dict=True)
	# Until implementation_manager exists (#1674) the account manager is the contact.
	manager = _contact_person(doc.account_manager)
	return {
		"name": doc.name,
		"customer": doc.customer,
		"customer_name": frappe.db.get_value("Customer", doc.customer, "customer_name")
		if doc.customer
		else None,
		"status": STATUS_LABELS.get(doc.status, doc.status),
		"phase": _phase_label(doc.maturity_level),
		"phase_number": _phase_number(doc.maturity_level),
		"trend": doc.trend,
		"status_statement": doc.status_statement,
		"start_date": doc.start_date,
		"review_cadence": doc.review_cadence,
		"next_review_due": doc.next_review_due,
		"manager": manager,
		# plan changes waiting for the viewer's side (#2219): the Overview links to Decisions
		"decisions_waiting": _decisions_waiting(implementation),
	}


def _contact_person(user):
	"""Name, image and company phone/email of a phamos user, from the linked Employee."""
	if not user:
		return None
	info = frappe.db.get_value("User", user, ["full_name", "user_image"], as_dict=True) or {}
	employee = (
		frappe.db.get_value(
			"Employee",
			{"user_id": user, "status": "Active"},
			["company_email", "cell_number"],
			as_dict=True,
		)
		or {}
	)
	return {
		"full_name": info.get("full_name") or user,
		"image": info.get("user_image"),
		"email": employee.get("company_email") or user,
		"phone": employee.get("cell_number"),
	}


def _phase_number(maturity_level):
	"""Maturity levels are stored as "4 - Go Live Phase. ..."; return 4."""
	head = (maturity_level or "").split(" ", 1)[0]
	return int(head) if head.isdigit() else None


def _phase_label(maturity_level):
	"""Short phase name, e.g. "Go Live" from "4 - Go Live Phase. Go Live, first modules ..."."""
	if not maturity_level or " - " not in maturity_level:
		return None
	label = maturity_level.split(" - ", 1)[1].split(".", 1)[0]
	return label.removesuffix(" Phase").strip()


# Timesheets (#1685): what the /timesheet portal shows, scoped to one Implementation.

TIMESHEET_SORT_FIELDS = {
	"name": "name",
	"start_date": "start_date",
	"employee_name": "employee_name",
	"billing_status": "custom_billing_status",
	"total_hours": "total_hours",
	"billable_hours": "total_billable_hours",
	"rating": "custom_rating",
}
MAX_PAGE_LENGTH = 500
MAX_EXPORT_ROWS = 10000
# Bars in the timesheet chart: five years of weeks, or about 20 years of months.
MAX_PERIODS = 260


def _implementation_projects(implementation):
	"""Projects of the Implementation, the same way Monthly Implementation Summary finds them."""
	return frappe.get_all("Project", filters={"custom_implementation": implementation}, pluck="name")


def _timesheet_query(implementation, from_date=None, to_date=None, project=None):
	"""Base query on Timesheet for one Implementation, or None when it has no projects.

	Timesheet.custom_implementation is copied in on save and goes stale, so the scope comes from
	the projects; the customer is a second guard.
	"""
	_require_implementation(implementation)
	projects = _implementation_projects(implementation)
	if project:
		projects = [p for p in projects if p == project]
	if not projects:
		return None
	customer = frappe.db.get_value("Implementation", implementation, "customer")
	ts = frappe.qb.DocType("Timesheet")
	query = (
		frappe.qb.from_(ts)
		.where(ts.docstatus.isin([0, 1]))
		.where(ts.parent_project.isin(projects))
		.where(ts.customer == customer)
	)
	if from_date:
		query = query.where(ts.start_date >= getdate(from_date))
	if to_date:
		query = query.where(ts.start_date <= getdate(to_date))
	return query, ts


def _timesheet_rows(query, ts, sort_by=None, sort_order=None, start=0, page_length=20):
	field = TIMESHEET_SORT_FIELDS.get(sort_by, "start_date")
	order = Order.asc if sort_order == "asc" else Order.desc
	rows = (
		query.select(
			ts.name,
			ts.start_date,
			ts.employee_name,
			ts.custom_billing_status,
			ts.total_hours,
			ts.total_billable_hours,
			ts.project_name,
			ts.parent_project,
			ts.custom_rating,
			ts.customer_comment,
		)
		.orderby(ts[field], order=order)
		.orderby(ts.name, order=order)
		.limit(page_length)
		.offset(start)
		.run(as_dict=True)
	)
	_add_first_time_log(rows)
	return rows


def _add_first_time_log(rows):
	"""Activity type and description of each Timesheet's first time log, as the portal shows."""
	if not rows:
		return
	td = frappe.qb.DocType("Timesheet Detail")
	logs = (
		frappe.qb.from_(td)
		.select(td.parent, td.activity_type, td.description, td.idx)
		.where(td.parenttype == "Timesheet")
		.where(td.parent.isin([r.name for r in rows]))
		.orderby(td.idx)
		.run(as_dict=True)
	)
	first = {}
	for log in logs:
		first.setdefault(log.parent, log)
	for row in rows:
		log = first.get(row.name) or {}
		row["activity_type"] = log.get("activity_type")
		row["related_issue"] = log.get("description")


@frappe.whitelist()
def get_timesheet_filters(implementation):
	"""Projects to filter by, and the default range (the last 6 months, as on /timesheet)."""
	_require_implementation(implementation)
	projects = frappe.get_all(
		"Project",
		filters={"custom_implementation": implementation},
		fields=["name", "project_name"],
		order_by="project_name asc",
	)
	return {
		"projects": projects,
		"default_from": add_months(today(), -6),
		"default_to": today(),
	}


@frappe.whitelist()
def get_timesheets(
	implementation, from_date=None, to_date=None, project=None, start=0, page_length=20, sort_by=None, sort_order=None
):
	base = _timesheet_query(implementation, from_date, to_date, project)
	if not base:
		return {"timesheets": [], "total": 0}
	query, ts = base
	total = query.select(Count(ts.name)).run()[0][0]
	page_length = min(max(cint(page_length), 1), MAX_PAGE_LENGTH)
	rows = _timesheet_rows(query, ts, sort_by, sort_order, max(cint(start), 0), page_length)
	return {"timesheets": rows, "total": total}


@frappe.whitelist()
def export_timesheets(implementation, from_date=None, to_date=None, project=None, sort_by=None, sort_order=None):
	"""Every row of the filter for the CSV download (the client writes the file)."""
	base = _timesheet_query(implementation, from_date, to_date, project)
	if not base:
		return []
	query, ts = base
	return _timesheet_rows(query, ts, sort_by, sort_order, 0, MAX_EXPORT_ROWS)


@frappe.whitelist()
def get_timesheet_summary(implementation, from_date=None, to_date=None, project=None, group_by="month"):
	"""Totals and hours per week or month; every period of the range is present, empty ones too."""
	group_by = "week" if group_by == "week" else "month"
	base = _timesheet_query(implementation, from_date, to_date, project)
	rows = []
	if base:
		query, ts = base
		rows = query.select(ts.start_date, ts.total_hours, ts.total_billable_hours).run(as_dict=True)

	hours = sum(flt(r.total_hours) for r in rows)
	billable = sum(flt(r.total_billable_hours) for r in rows)
	buckets = {}
	for r in rows:
		key = _period_start(r.start_date, group_by)
		bucket = buckets.setdefault(key, [0.0, 0.0])
		bucket[0] += flt(r.total_hours)
		bucket[1] += flt(r.total_billable_hours)

	dates = [r.start_date for r in rows]
	first = getdate(from_date) if from_date else (min(dates) if dates else None)
	last = getdate(to_date) if to_date else (max(dates) if dates else None)
	# A very wide range (dates come from the caller) would mean thousands of empty periods:
	# then show the span that has timesheets, and never more than MAX_PERIODS bars.
	if first and last and _period_count(first, last, group_by) > MAX_PERIODS and dates:
		first, last = max(first, min(dates)), min(last, max(dates))
	periods = []
	if first and last:
		key = _period_start(first, group_by)
		end = _period_start(last, group_by)
		while key <= end and len(periods) < MAX_PERIODS:
			total, bill = buckets.get(key, (0.0, 0.0))
			periods.append({"start": key, "hours": round(total, 2), "billable": round(bill, 2)})
			key = add_days(key, 7) if group_by == "week" else add_months(key, 1)

	return {
		"hours": round(hours, 2),
		"billable_hours": round(billable, 2),
		"non_billable_hours": round(hours - billable, 2),
		"count": len(rows),
		"group_by": group_by,
		"periods": periods,
	}


def _period_count(first, last, group_by):
	first, last = getdate(first), getdate(last)
	if group_by == "week":
		return (last - first).days // 7 + 1
	return (last.year - first.year) * 12 + last.month - first.month + 1


def _period_start(value, group_by):
	day = getdate(value)
	if group_by == "week":
		return add_days(day, -day.weekday())  # Monday
	return day.replace(day=1)


@frappe.whitelist(methods=["POST"])
def set_timesheet_feedback(implementation, timesheet, rating, comment=None):
	"""Rating (1-5) and comment on a Timesheet, once, as the portal's "Give Feedback" did.

	Writes the same fields as phamos.api.update_customer_comment, so the daily comment summary
	(send_daily_timesheet_comment_summary) picks it up unchanged.
	"""
	base = _timesheet_query(implementation)
	if not base:
		frappe.throw(_("This timesheet does not belong to the implementation."), frappe.PermissionError)
	query, ts = base
	if not query.select(ts.name).where(ts.name == timesheet).run():
		frappe.throw(_("This timesheet does not belong to the implementation."), frappe.PermissionError)

	rating = cint(rating)
	if rating < 1 or rating > 5:
		frappe.throw(_("Please give a rating from 1 to 5."))
	if cint(frappe.db.get_value("Timesheet", timesheet, "custom_rating")) > 0:
		frappe.throw(_("Feedback for this timesheet was already given and is under review."))

	from phamos.api import _set_gitlab_urls_from_comment

	doc = frappe.get_doc("Timesheet", timesheet)
	comment = (comment or "").strip()
	doc.db_set(
		{
			"customer_comment": comment,
			"custom_rating": rating,
			"custom_customer_comment_timestamp": now_datetime(),
			"custom_daily_comment_report_sent": 0,
		}
	)
	if comment:
		_set_gitlab_urls_from_comment(doc, comment)
	return {"name": timesheet, "custom_rating": rating, "customer_comment": comment}


# Sales Orders and Links: the other two tabs of /timesheet, scoped to one Implementation.


@frappe.whitelist()
def get_sales_orders(implementation):
	"""Submitted Sales Orders of the Implementation with delivered and remaining hours.

	Same figures as the portal's get_customer_sales_order_status, for one Implementation. Hours
	only: amounts wait for the role views (#1673).
	"""
	_require_implementation(implementation)
	so = frappe.qb.DocType("Sales Order")
	orders = (
		frappe.qb.from_(so)
		.select(
			so.name,
			so.customer_name.as_("title"),
			so.status,
			so.total_qty.as_("total_hrs"),
			so.transaction_date,
			so.delivery_date,
			so.per_delivered,
			so.per_billed,
		)
		.where(so.custom_implementation == implementation)
		.where(so.docstatus == 1)
		.where(so.status != "Cancelled")
		.orderby(so.transaction_date, order=Order.desc)
		.run(as_dict=True)
	)

	delivered = {}
	if orders:
		soi = frappe.qb.DocType("Sales Order Item")
		delivered = dict(
			frappe.qb.from_(soi)
			.select(soi.parent, Sum(soi.delivered_qty))
			.where(soi.parent.isin([o.name for o in orders]))
			.groupby(soi.parent)
			.run()
		)

	total_so_hrs = total_delivered = 0.0
	open_count = 0
	for order in orders:
		order.total_hrs = flt(order.total_hrs)
		order.delivered_hrs = flt(delivered.get(order.name))
		order.remaining_hrs = order.total_hrs - order.delivered_hrs
		total_so_hrs += order.total_hrs
		total_delivered += order.delivered_hrs
		if order.status not in ("Completed", "Closed"):
			open_count += 1

	timesheet_hrs = _billable_hours_not_delivered(implementation)
	return {
		"sales_orders": orders,
		"summary": {
			"total_so_hrs": total_so_hrs,
			"delivered_hrs": total_delivered,
			"timesheet_hrs": timesheet_hrs,
			"remaining_hrs": total_so_hrs - (total_delivered + timesheet_hrs),
			"open_so_count": open_count,
			"total_so_count": len(orders),
		},
	}


def _billable_hours_not_delivered(implementation):
	"""Billable draft Timesheet hours not yet on a Delivery Note (as the Implementation computes it)."""
	projects = _implementation_projects(implementation)
	if not projects:
		return 0.0
	ts = frappe.qb.DocType("Timesheet")
	td = frappe.qb.DocType("Timesheet Detail")
	result = (
		frappe.qb.from_(ts)
		.join(td)
		.on(td.parent == ts.name)
		.select(Sum(td.hours))
		.where(td.is_billable == 1)
		.where(ts.docstatus == 0)
		.where(td.project.isin(projects))
		.where(td.custom_implementation == implementation)
		.where(ts.custom_delivery_note.isnull())
		.run()
	)
	return flt(result[0][0]) if result else 0.0


@frappe.whitelist()
def get_links(implementation):
	"""The Implementation's links (today a Text Editor field) as sanitized HTML; a table follows in #1682."""
	_require_implementation(implementation)
	html = frappe.db.get_value("Implementation", implementation, "links") or ""
	return {"html": sanitize_html(html, linkify=True, always_sanitize=True)}


# Issues (#1671, phase A): the reports made through Phriend about an Implementation, with the
# stage their GitLab issues are in. Internal users only for now; customers follow with #1938.

ISSUE_SCOPES = ("record", "page", "mine", "implementation")
ISSUE_LIST_FIELDS = (
	"name",
	"subject",
	"status",
	"priority",
	"phriend_type",
	"phriend_reported_by",
	"phriend_reported_by_name",
	"phriend_route",
	"phriend_ref_doctype",
	"phriend_ref_docname",
	"opening_date",
	"modified",
)
CLOSED_ISSUE_STATUSES = ("Resolved", "Closed", "Merged")
# GitLab labels that move an issue on (phamos label workflow); anything else open counts as "In GitLab".
TESTING_LABELS = ("testing", "ready for production")
WORKING_LABELS = ("working", "in progress", "doing")
STAGES = ("Reported", "In GitLab", "In Progress", "Testing", "Done")


def _require_internal():
	if not is_internal_user() or not has_internal_access():
		frappe.throw(_("Only phamos staff can see the issues of an implementation for now."), frappe.PermissionError)


def _issue_filters(implementation, scope, route=None, ref_doctype=None, ref_docname=None):
	filters = {"custom_implementation": implementation}
	if scope == "record":
		filters.update({"phriend_ref_doctype": ref_doctype or "", "phriend_ref_docname": ref_docname or ""})
	elif scope == "page":
		filters["phriend_route"] = (route or "").lstrip("/")[:140]
	elif scope == "mine":
		filters["phriend_reported_by"] = frappe.session.user
	return filters


def _count_issues(filters):
	"""Issues the user may read in Desk (role and User Permissions), counted.

	The cockpit never shows more reports than Desk would: `frappe.get_list` applies the
	doctype permissions and User Permissions that `frappe.db.count` skips.
	"""
	return len(frappe.get_list("Issue", filters=filters, pluck="name", limit_page_length=0))


def issue_stage(status, gitlab_issues):
	"""Where an Issue stands, from its own status and its GitLab issues' state and labels."""
	if status in CLOSED_ISSUE_STATUSES:
		return "Done"
	if not gitlab_issues:
		return "Reported"
	open_issues = [g for g in gitlab_issues if g["state"] != "closed"]
	if not open_issues:
		return "Done"
	labels = {label.lower() for g in open_issues for label in g["labels"]}
	if any(label.startswith(t) for label in labels for t in TESTING_LABELS):
		return "Testing"
	if labels & set(WORKING_LABELS):
		return "In Progress"
	return "In GitLab"


@frappe.whitelist()
def get_issues(implementation, scope=None, route=None, ref_doctype=None, ref_docname=None, include_closed=0):
	"""Issues of the Implementation for one scope, narrowest first: this record, this page, mine, all.

	Opened from Phriend the cockpit gets the record or page of the report; without one it shows
	the user's own reports. `counts` tells the switcher how many each scope has.
	"""
	_require_implementation(implementation)
	_require_internal()
	from phamos.phriend.gitlab_issues import issue_gitlab_issues

	available = ["mine", "implementation"]
	if route:
		available.insert(0, "page")
	if ref_doctype and ref_docname:
		available.insert(0, "record")
	scope = scope if scope in available else available[0]

	status_filter = {} if cint(include_closed) else {"status": ["not in", CLOSED_ISSUE_STATUSES]}
	counts = {
		s: _count_issues({**_issue_filters(implementation, s, route, ref_doctype, ref_docname), **status_filter})
		for s in available
	}
	rows = frappe.get_list(  # as Desk shows them: role and User Permissions apply
		"Issue",
		filters={**_issue_filters(implementation, scope, route, ref_doctype, ref_docname), **status_filter},
		fields=ISSUE_LIST_FIELDS,
		order_by="modified desc",
		limit_page_length=200,
	)
	for row in rows:
		row["gitlab_issues"] = issue_gitlab_issues(row.name)
		row["stage"] = issue_stage(row.status, row["gitlab_issues"])
	return {"scope": scope, "available": available, "counts": counts, "issues": rows, "stages": STAGES}


@frappe.whitelist()
def get_issue_counts(implementation):
	"""Open reports of the Implementation, all and mine, for the Overview tile (internal only)."""
	_require_implementation(implementation)
	if not is_internal_user() or not has_internal_access():
		return None
	open_filter = {"custom_implementation": implementation, "status": ["not in", CLOSED_ISSUE_STATUSES]}
	return {
		"open": _count_issues(open_filter),
		"mine": _count_issues({**open_filter, "phriend_reported_by": frappe.session.user}),
	}


@frappe.whitelist()
def get_issue(implementation, name):
	"""One Issue of the Implementation with its report details and GitLab issues."""
	_require_implementation(implementation)
	_require_internal()
	if frappe.db.get_value("Issue", name, "custom_implementation") != implementation:
		frappe.throw(_("This issue does not belong to the implementation."), frappe.PermissionError)
	# what Desk would allow, including User Permissions; screenshot and comment are part of it
	if not frappe.has_permission("Issue", "read", doc=name):
		frappe.throw(_("You do not have access to this issue."), frappe.PermissionError)
	from phamos.phriend.gitlab_issues import issue_gitlab_issues

	row = frappe.db.get_value(
		"Issue",
		name,
		[*ISSUE_LIST_FIELDS, "phriend_comment", "phriend_screenshot", "phriend_page_url", "resolution_details"],
		as_dict=True,
	)
	row["gitlab_issues"] = issue_gitlab_issues(name)
	row["stage"] = issue_stage(row.status, row["gitlab_issues"])
	row["stages"] = STAGES
	row["can_set_status"] = _can_set_issue_status(name, row.status)
	return row


def _can_set_issue_status(name, status):
	"""Whoever may edit the Issue in Desk may set its status here; the cockpit role alone only reads
	(#2519). A merged Issue keeps its status: Phriend set it together with Merged Into."""
	return status != MERGED_STATUS and bool(frappe.has_permission("Issue", "write", doc=name))


@frappe.whitelist(methods=["POST"])
def set_issue_status(implementation, name, status):
	"""Set the status of one Issue of the Implementation and return the Issue as `get_issue` does."""
	issue = get_issue(implementation, name)  # the same scope and read checks
	if MERGED_STATUS in (issue.status, status):
		frappe.throw(_("Only merging duplicate reports in Phriend sets or changes the status Merged."))
	update_status(name, status)  # checks the write permission and the status
	return get_issue(implementation, name)


@frappe.whitelist()
def resolve_status(route=None, ref_doctype=None, ref_docname=None, issue=None):
	"""The Implementation to open from Phriend (badge, "See their status", "Follow its status") (#1671).

	For one Issue: the Implementation it was filed under. For a page or record: the same rule
	Phriend uses when it files a report (phamos.phriend.api.report_implementation). Limited to
	Implementations the user may open; None makes the cockpit open the last one used.
	"""
	_require_internal()
	if issue:
		readable = frappe.db.exists("Issue", issue) and frappe.has_permission("Issue", "read", doc=issue)
		implementation = frappe.db.get_value("Issue", issue, "custom_implementation") if readable else None
	else:
		from phamos.phriend.api import report_implementation

		settings = frappe.get_cached_doc("Phriend Settings")
		implementation = report_implementation(settings, route, ref_doctype, ref_docname)
	return implementation if implementation in _allowed_implementations() else None


# Features (#1972): list, Kanban and WBS of the implementation's features. Customers see them
# read-only; staff who may write Implementation Feature move cards on the Kanban.

FEATURE_STATUSES = ("Idea", "Agreed", "Planned", "In Progress", "In Testing", "Live", "Dropped")
FEATURE_LIST_FIELDS = (
	"name",
	"title",
	"status",
	"priority",
	"module",
	"owner_user",
	"target_level",
	"current_level",
	"estimated_hours",
	"planned_start",
	"target_date",
	"gitlab_milestone",
	"dod_agreed_on",
)
GITLAB_ISSUE_FIELDS = (
	"name",
	"issue_id",
	"title",
	"state",
	"issue_url",
	"gitlab_milestone",
	"implementation_feature",
	"created_at",
	"closed_at",
	"aging_days",
	"total_touch_time",
	"time_estimate_hours",
	"time_spent_hours",
)


def _can_move_features():
	"""Staff who may change features in Desk move cards; customers only look."""
	return is_internal_user() and bool(frappe.has_permission("Implementation Feature", "write"))


def _feature_rows(implementation):
	return frappe.get_all(
		"Implementation Feature",
		filters={"implementation": implementation},
		fields=list(FEATURE_LIST_FIELDS),
		order_by="planned_start asc, creation asc",
	)


def _issues_by_feature(features):
	issues = {}
	for issue in frappe.get_all(
		"GitLab Issue",
		filters={"implementation_feature": ["in", features or [""]]},
		fields=list(GITLAB_ISSUE_FIELDS),
		order_by="created_at asc",
	):
		issues.setdefault(issue.implementation_feature, []).append(issue)
	return issues


def _parents_by_feature(child_doctype, parent_doctype, features, label_field):
	"""{feature: [{name, label}]} for chapters or releases that list the feature."""
	rows = frappe.get_all(
		child_doctype,
		filters={"feature": ["in", features or [""]], "parenttype": parent_doctype},
		fields=["feature", "parent"],
	)
	labels = dict(
		frappe.get_all(
			parent_doctype,
			filters={"name": ["in", list({r.parent for r in rows}) or [""]]},
			fields=["name", label_field],
			as_list=True,
		)
	)
	out = {}
	for row in rows:
		out.setdefault(row.feature, []).append({"name": row.parent, "label": labels.get(row.parent) or row.parent})
	return out


def _percent(value):
	"""Half-up, as people read percentages (Python's round() would make 62.5 into 62)."""
	return int(value + 0.5)


def feature_progress(feature, issues):
	"""Progress of one feature in percent: Live is done; otherwise the closed share of its GitLab
	issues; otherwise how far its level has come towards the target. Dropped counts nowhere."""
	if feature.status == "Live":
		return 100
	if issues:
		return _percent(100 * sum(1 for i in issues if i.state == "closed") / len(issues))
	if cint(feature.target_level):
		return min(100, _percent(100 * cint(feature.current_level) / cint(feature.target_level)))
	return 0


def feature_weight(feature, issues):
	"""Hours a feature weighs in the WBS roll-up: its estimate, or its issues' estimates if larger."""
	return max(flt(feature.estimated_hours), sum(flt(i.time_estimate_hours) for i in issues))


def roll_up(items):
	"""Weighted progress of (progress, weight) pairs; plain average when no item has hours."""
	items = list(items)
	if not items:
		return 0
	total = sum(weight for _progress, weight in items)
	if total:
		return _percent(sum(progress * weight for progress, weight in items) / total)
	return _percent(sum(progress for progress, _weight in items) / len(items))


def _wip(implementation, features):
	limit = cint(frappe.db.get_value("Implementation", implementation, "max_parallel_features"))
	running = sum(1 for f in features if f.status == "In Progress")
	return {"running": running, "limit": limit, "over": bool(limit and running > limit)}


@frappe.whitelist()
def get_features(implementation):
	"""The implementation's features with effort, progress, chapters, releases and issue figures."""
	_require_implementation(implementation)
	from phamos.phamos.doctype.implementation_release.implementation_release import feature_efforts

	features = _feature_rows(implementation)
	names = [f.name for f in features]
	issues = _issues_by_feature(names)
	efforts = feature_efforts(features) if features else {}
	chapters = _parents_by_feature("Implementation Chapter Feature", "Implementation Chapter", names, "chapter_title")
	releases = _parents_by_feature("Implementation Release Feature", "Implementation Release", names, "title")
	owners = {u: frappe.utils.get_fullname(u) for u in {f.owner_user for f in features if f.owner_user}}
	today_date = getdate(today())
	rows = []
	for feature in features:
		linked = issues.get(feature.name, [])
		open_issues = [i for i in linked if i.state != "closed"]
		rows.append(
			{
				# the responsible's name only: a staff e-mail address is not needed in the cockpit
				**{key: value for key, value in feature.items() if key != "owner_user"},
				"owner_name": owners.get(feature.owner_user),
				"effort_hours": round(flt(efforts.get(feature.name)), 1),
				"progress": feature_progress(feature, linked),
				"chapters": chapters.get(feature.name, []),
				"releases": releases.get(feature.name, []),
				"issues_open": len(open_issues),
				"issues_total": len(linked),
				# the oldest open issue, in days: what has been waiting longest on this card
				"oldest_open_days": max(
					((today_date - getdate(i.created_at)).days for i in open_issues if i.created_at), default=None
				),
				"touch_hours": round(sum(flt(i.total_touch_time) for i in linked) / 3600, 1),
			}
		)
	return {
		"features": rows,
		"statuses": FEATURE_STATUSES,
		"wip": _wip(implementation, features),
		"can_move": _can_move_features(),
	}


@frappe.whitelist()
def get_feature(implementation, name):
	"""One feature in full: definition of done, history, doctypes and its GitLab issues."""
	_require_implementation(implementation)
	if frappe.db.get_value("Implementation Feature", name, "implementation") != implementation:
		frappe.throw(_("This feature does not belong to the implementation."), frappe.PermissionError)
	doc = frappe.get_doc("Implementation Feature", name)
	issues = _issues_by_feature([name]).get(name, [])
	library = dict(
		frappe.get_all(
			"Implementation Doctype",
			filters={"name": ["in", [d.implementation_doctype for d in doc.doctypes] or [""]]},
			fields=["name", "kind"],
			as_list=True,
		)
	)
	contact = doc.dod_agreed_by and frappe.db.get_value("Contact", doc.dod_agreed_by, "full_name")
	return {
		**{field: doc.get(field) for field in FEATURE_LIST_FIELDS if field != "owner_user"},
		"description": sanitize_html(doc.description or "", always_sanitize=True),
		"definition_of_done": doc.definition_of_done,
		"dod_agreed_by_name": contact or doc.dod_agreed_by,
		"owner_name": doc.owner_user and frappe.utils.get_fullname(doc.owner_user),
		"progress": feature_progress(doc, issues),
		"chapters": _parents_by_feature("Implementation Chapter Feature", "Implementation Chapter", [name], "chapter_title").get(name, []),
		"releases": _parents_by_feature("Implementation Release Feature", "Implementation Release", [name], "title").get(name, []),
		"history": [
			{"date": row.date, "status": row.status, "level": row.level, "note": row.note, "by": frappe.utils.get_fullname(row.by) if row.by else None}
			for row in reversed(doc.progress)
		],
		"doctypes": [
			{"name": row.implementation_doctype, "kind": library.get(row.implementation_doctype), "work_done": row.work_done}
			for row in doc.doctypes
		],
		"touch_hours": round(sum(flt(i.total_touch_time) for i in issues) / 3600, 1),
		# what the cockpit shows of each issue; GitLab-internal figures stay on the server
		"issues": [
			{field: i.get(field) for field in ("name", "issue_id", "title", "state", "issue_url", "time_estimate_hours")}
			for i in issues
		],
		"can_move": _can_move_features(),
		"statuses": FEATURE_STATUSES,
	}


@frappe.whitelist()
def set_feature_status(implementation, name, status):
	"""Move a card on the Kanban. Status is daily work (#1971); a move to Dropped after the
	baseline is recorded as a scope change for the customer by the feature's own hooks."""
	_require_implementation(implementation)
	if not _can_move_features():
		frappe.throw(_("Only phamos staff can move features."), frappe.PermissionError)
	if status not in FEATURE_STATUSES:
		frappe.throw(_("Unknown status {0}.").format(status))
	if frappe.db.get_value("Implementation Feature", name, "implementation") != implementation:
		frappe.throw(_("This feature does not belong to the implementation."), frappe.PermissionError)
	doc = frappe.get_doc("Implementation Feature", name)
	doc.check_permission("write")
	doc.status = status
	doc.save()
	return {"status": doc.status, "wip": _wip(implementation, _feature_rows(implementation))}


@frappe.whitelist()
def get_wbs(implementation):
	"""Implementation → Modules → Features → GitLab issues, with progress rolled up by hours."""
	_require_implementation(implementation)
	features = [f for f in _feature_rows(implementation) if f.status != "Dropped"]
	issues = _issues_by_feature([f.name for f in features])
	milestones = dict(
		frappe.get_all(
			"GitLab Milestones",
			filters={"name": ["in", list({i.gitlab_milestone for rows in issues.values() for i in rows if i.gitlab_milestone}) or [""]]},
			fields=["name", "title"],
			as_list=True,
		)
	)
	modules = {}
	for feature in features:
		linked = issues.get(feature.name, [])
		node = {
			"name": feature.name,
			"title": feature.title,
			"status": feature.status,
			"progress": feature_progress(feature, linked),
			"weight_hours": round(feature_weight(feature, linked), 1),
			"issues": [
				{
					"name": i.name,
					"issue_id": i.issue_id,
					"title": i.title,
					"state": i.state,
					"url": i.issue_url,
					"milestone": milestones.get(i.gitlab_milestone) or i.gitlab_milestone,
				}
				for i in linked
			],
		}
		modules.setdefault(feature.module or "", []).append(node)
	tree = []
	for module, nodes in sorted(modules.items(), key=lambda item: (item[0] == "", item[0])):
		tree.append(
			{
				"module": module,
				"progress": roll_up((n["progress"], n["weight_hours"]) for n in nodes),
				"weight_hours": round(sum(n["weight_hours"] for n in nodes), 1),
				"features": nodes,
			}
		)
	all_nodes = [n for m in tree for n in m["features"]]
	return {
		"progress": roll_up((n["progress"], n["weight_hours"]) for n in all_nodes),
		"weight_hours": round(sum(n["weight_hours"] for n in all_nodes), 1),
		"weighted": any(n["weight_hours"] for n in all_nodes),
		"modules": tree,
	}


# Roadmap (#1694, data #2033): modules in their depth levels over time.
# What customers don't see. Nothing at this stage (PM, 2027-01-02); to hide something again, name the
# statuses here, such as ("Cancelled",), or set the second one to True.
CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS = ()
CONFIDENTIAL_ISSUES_HIDDEN_FROM_CUSTOMERS = False
# Draft chapters are not agreed yet and Cancelled ones won't happen: neither decides the end date.
CHAPTER_STATUSES_ON_CRITICAL_PATH = ("Planned", "In Progress", "Blocked")
ROADMAP_CHAPTER_FIELDS = (
	"name",
	"chapter_title",
	"status",
	"module",
	"planned_start",
	"target_date",
	"current_level",
	"target_level",
	"estimate_from",
	"estimate_to",
)


def _chapter_dependencies(chapter_names):
	"""{chapter: [the chapters it waits for]}, each once, for the given chapters."""
	depends_on = {}
	for row in frappe.get_all(
		"Implementation Chapter Dependency",
		filters={"parent": ["in", list(chapter_names) or [""]], "parenttype": "Implementation Chapter"},
		fields=["parent", "chapter"],
	):
		if row.chapter not in depends_on.setdefault(row.parent, []):
			depends_on[row.parent].append(row.chapter)
	return depends_on


def _path_rows(chapters, depends_on, dates=None):
	"""The chapters that decide the end date, as critical_path() takes them: agreed (Planned, In
	Progress, Blocked) and not done. `dates`: {chapter: (planned_start, target_date)} to try other
	dates for some of them (the proposal preview)."""
	dates = dates or {}
	rows = []
	for c in chapters:
		if c.status not in CHAPTER_STATUSES_ON_CRITICAL_PATH or _target_reached(c):
			continue
		start, end = dates.get(c.name, (c.planned_start, c.target_date))
		rows.append({"name": c.name, "planned_start": start, "target_date": end, "depends_on": depends_on.get(c.name, [])})
	return rows


def _baseline_rows(implementation):
	"""The current baseline and its chapter dates and levels by chapter, and the features it holds.

	Read here rather than through `get_baseline_variance`: that one checks Desk read permission on
	Implementation, which customers (website users) don't have, and reads every chapter again.
	"""
	baseline = frappe.db.get_value(
		"Implementation Baseline",
		{"implementation": implementation, "is_current": 1},
		["name", "baseline_date", "creation"],
		as_dict=True,
	)
	if not baseline:
		return None, {}, set()
	chapters = {
		row.chapter: row
		for row in frappe.get_all(
			"Implementation Baseline Chapter",
			filters={"parent": baseline.name, "parenttype": "Implementation Baseline"},
			fields=["chapter", "planned_start", "target_date", "current_level"],
		)
	}
	features = set(
		frappe.get_all(
			"Implementation Baseline Feature",
			filters={"parent": baseline.name, "parenttype": "Implementation Baseline"},
			pluck="feature",
		)
	)
	return baseline, chapters, features


def _target_reached(row):
	"""A chapter (or module row) is done when it has reached its target level.

	Chapters have no Done status; their level says how far they are (#2033 decision 7). Done
	work has no slack and doesn't decide the end date any more.
	"""
	target = cint(row.target_level)
	return bool(target) and cint(row.current_level) >= target


def _days_between(then, now):
	if not then or not now:
		return None
	return (getdate(now) - getdate(then)).days


def _finished_dates(features):
	"""{feature: date of its latest progress row with status Live}."""
	finished = {}
	for row in frappe.get_all(
		"Implementation Feature Progress",
		filters={"parent": ["in", features or [""]], "parenttype": "Implementation Feature", "status": "Live"},
		fields=["parent", "date"],
	):
		if row.date and (row.parent not in finished or getdate(row.date) > getdate(finished[row.parent])):
			finished[row.parent] = row.date
	return finished


def _roadmap_markers(implementation, features_by_name, visible_chapters):
	"""GitLab milestones with a due date and the releases still planned, as dated markers.

	A release tied to a chapter the viewer doesn't see stays hidden with it.
	"""
	projects = frappe.get_all("GitLab Project", filters={"implementation": implementation}, pluck="name")
	milestones = (
		frappe.get_all(
			"GitLab Milestones",
			filters={"gitlab_project": ["in", projects], "due_date": ["is", "set"]},
			fields=["name", "title", "due_date", "state", "web_url"],
			order_by="due_date asc",
		)
		if projects
		else []
	)
	releases = frappe.get_all(
		"Implementation Release",
		filters={"implementation": implementation, "status": ["!=", "Cancelled"], "target_date": ["is", "set"]},
		fields=["name", "title", "target_date", "chapter"],
		order_by="target_date asc",
	)
	releases = [r for r in releases if not r.chapter or r.chapter in visible_chapters]
	release_features = {}
	for row in frappe.get_all(
		"Implementation Release Feature",
		filters={"parent": ["in", [r.name for r in releases] or [""]], "parenttype": "Implementation Release"},
		fields=["parent", "feature"],
	):
		release_features.setdefault(row.parent, []).append(row.feature)

	markers = [
		{
			"type": "milestone",
			"name": m.name,
			"title": m.title,
			"date": m.due_date,
			"state": m.state,
			"web_url": m.web_url,
		}
		for m in milestones
	]
	for release in releases:
		late = [
			{"name": f.name, "title": f.title}
			for f in (features_by_name.get(name) for name in release_features.get(release.name, []))
			# a Live feature is done, however late: only open work can still miss the release
			if f and f.status != "Live" and f.target_date and getdate(f.target_date) > getdate(release.target_date)
		]
		markers.append(
			{
				"type": "release",
				"name": release.name,
				"title": release.title,
				"date": release.target_date,
				"late_features": late,
			}
		)
	return markers


def _roadmap_dates(rows, markers):
	"""Every date the Roadmap draws (bars, baseline bars, events, markers), for its initial range."""
	dates = []
	for row in rows:
		for bar in row["bars"]:
			dates += [bar["planned_start"], bar["target_date"]]
			if bar["baseline"]:
				dates += [bar["baseline"]["planned_start"], bar["baseline"]["target_date"]]
		dates += [event["date"] for event in row["events"]]
	dates += [marker["date"] for marker in markers]
	return [getdate(value) for value in dates if value]


@frappe.whitelist()
def get_roadmap(implementation):
	"""Everything the Roadmap draws: one row per module with its chapters as level-step bars,
	features as events, chapter dependencies, the critical path, markers and the baseline.

	Customers get the same picture, without the chapters in CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS.
	The critical path runs through the agreed chapters only, for staff and customers alike, so
	both see the same slack.
	"""
	_require_implementation(implementation)

	internal = is_internal_user()
	chapters = frappe.get_all(
		"Implementation Chapter",
		filters={"implementation": implementation},
		fields=list(ROADMAP_CHAPTER_FIELDS),
		order_by="planned_start asc, creation asc",
	)
	if not internal:
		chapters = [c for c in chapters if c.status not in CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS]
	chapter_names = {c.name for c in chapters}
	depends_on = _chapter_dependencies(chapter_names)
	path = critical_path(_path_rows(chapters, depends_on))["items"]
	listed = _chapter_milestones(chapter_names)
	hours = _hours_by_milestone(implementation)[1]

	baseline, baseline_chapters, baseline_features = _baseline_rows(implementation)
	side = side_of(implementation)
	# open date and target level proposals per chapter (#2219), drawn as an outline on its bar
	proposals = {}
	for row in _change_rows(
		implementation,
		side,
		{"target_doctype": "Implementation Chapter", "status": ["in", OPEN_CHANGE_STATUSES]},
	):
		if row["target"]["name"] in chapter_names:
			proposals.setdefault(row["target"]["name"], []).append(row)

	def chapter_bar(chapter):
		then = baseline_chapters.get(chapter.name)
		on_path = path.get(chapter.name, {})
		done = _target_reached(chapter)
		return {
			"name": chapter.name,
			"chapter": chapter.name,
			"title": chapter.chapter_title or chapter.name,
			"status": chapter.status,
			"planned_start": chapter.planned_start,
			"target_date": chapter.target_date,
			# the level when the plan was agreed: where the level step starts (None without baseline)
			"start_level": (cint(then.current_level) or None) if then else None,
			"current_level": cint(chapter.current_level) or None,
			"target_level": cint(chapter.target_level) or None,
			**_estimate(chapter),
			"hours_spent": _chapter_hours(listed.get(chapter.name, []), hours),
			"done": done,
			"critical": False if done else on_path.get("critical"),
			"slack_days": None if done else on_path.get("slack_days"),
			"cycle": bool(on_path.get("cycle")),
			"baseline": {
				"planned_start": then.planned_start,
				"target_date": then.target_date,
				"shift_days": _days_between(then.target_date, chapter.target_date),
			}
			if then
			else None,
			"is_new": bool(baseline) and not then,
			"proposals": proposals.get(chapter.name, []),
		}

	features = [f for f in _feature_rows(implementation) if f.status != "Dropped"]
	features_by_name = {f.name: f for f in features}
	finished = _finished_dates([f.name for f in features if f.status == "Live"])

	def feature_events(feature):
		common = {
			"name": feature.name,
			"title": feature.title,
			"status": feature.status,
			"is_new": bool(baseline) and feature.name not in baseline_features,
		}
		events = []
		if feature.planned_start:
			events.append({**common, "kind": "planned", "date": feature.planned_start})
		if feature.status == "Live" and finished.get(feature.name):
			events.append({**common, "kind": "finished", "date": finished[feature.name]})
		return events

	# Rows in the order of the Implementation's Modules table (Implementation Item). Saving a
	# chapter adds a row for it there, often without a module; a chapter's module is its own
	# `module`, else the module set on its row. Chapters of a module missing from the table get a
	# row after the others; chapters and features without any module go to "No module".
	items = frappe.get_all(
		"Implementation Item",
		filters={"parent": implementation, "parenttype": "Implementation", "parentfield": "modules"},
		fields=["name", "module", "implementation_chapter", "planned_start", "target_date", "current_level", "target_level"],
		order_by="idx asc",
	)
	# two rows pointing at the same chapter with different modules: the later row wins
	module_of_chapter = {i.implementation_chapter: i.module for i in items if i.implementation_chapter and i.module}
	rows = {}
	for item in items:
		# a row whose chapter the viewer doesn't see would show up empty
		# and give the chapter away
		if item.module and (not item.implementation_chapter or item.implementation_chapter in chapter_names):
			rows.setdefault(item.module, {"module": item.module, "label": item.module, "bars": [], "events": []})
	no_module = {"bars": [], "events": []}
	for chapter in chapters:
		module = chapter.module or module_of_chapter.get(chapter.name)
		if not module:
			no_module["bars"].append(chapter_bar(chapter))
			continue
		rows.setdefault(module, {"module": module, "label": module, "bars": [], "events": []})
		rows[module]["bars"].append(chapter_bar(chapter))
	for item in items:
		if item.module and not item.implementation_chapter:
			# A module row without a chapter is planned on the Modules table only: a bar from its
			# own dates and levels, outside the critical path. (A row with a chapter never shows its
			# own dates: the chapter is the plan, and a hidden chapter must stay hidden.)
			rows[item.module]["bars"].append(
				{
					"name": f"item:{item.name}",
					"chapter": None,
					"title": item.module,
					"status": None,
					"planned_start": item.planned_start,
					"target_date": item.target_date,
					"start_level": None,
					"current_level": cint(item.current_level) or None,
					"target_level": cint(item.target_level) or None,
					"done": _target_reached(item),
					"critical": None,
					"slack_days": None,
					"cycle": False,
					"baseline": None,
					"is_new": False,
					"proposals": [],
				}
			)
	for feature in features:
		if feature.module:
			target = rows.setdefault(feature.module, {"module": feature.module, "label": feature.module, "bars": [], "events": []})
		else:
			target = no_module
		target["events"].extend(feature_events(feature))
	modules = list(rows.values())

	# All links between the chapters shown, Draft ones included; critical_path() only
	# saw the agreed chapters, so its own list is not enough here.
	by_name = {c.name: c for c in chapters}
	dependencies = [
		{"from": predecessor, "to": successor, "conflict": dependency_conflict(by_name[predecessor], by_name[successor])}
		for successor, predecessors in depends_on.items()
		for predecessor in predecessors
		if predecessor in by_name and successor in by_name
	]

	markers = _roadmap_markers(implementation, features_by_name, chapter_names)
	dates = _roadmap_dates([*modules, no_module], markers)
	return {
		"modules": modules,
		"no_module": no_module,
		"dependencies": dependencies,
		"markers": markers,
		"baseline": {"name": baseline.name, "baseline_date": baseline.baseline_date} if baseline else None,
		"range": {"start": min(dates), "end": max(dates)} if dates else None,
		"can_propose": bool(side),
	}


# Milestones (#2551, part of #2549): each chapter's GitLab milestones with their issue counts.
MILESTONE_FIELDS = ("name", "title", "state", "start_date", "due_date", "web_url", "gitlab_project")


def _chapter_milestones(chapters):
	"""{chapter: [its GitLab milestone rows with their estimates]}, in the order of the chapter's list."""
	listed = {}
	for row in frappe.get_all(
		"Implementation Chapter Milestone",
		filters={"parent": ["in", list(chapters) or [""]], "parenttype": "Implementation Chapter"},
		fields=["parent", "gitlab_milestone", "estimate_from", "estimate_to"],
		order_by="idx asc",
	):
		listed.setdefault(row.parent, []).append(row)
	return listed


def _estimate(row):
	"""The from-to estimate in hours of a chapter or of a milestone on it (#2553); None without one."""
	return {"estimate_from": flt(row.estimate_from) or None, "estimate_to": flt(row.estimate_to) or None}


def _hours_by_milestone(implementation):
	"""(all hours, {milestone: hours}) from the Implementation's timesheets (#2553), billable or not
	and drafts included, as the Timesheets page counts them.

	A timesheet counts for the milestone of the GitLab issue on its Timesheet Record; an issue
	without a milestone counts for its parent's. The record keeps an issue without a parent in
	gitlab_parent_issue (issue_refs.py).
	"""
	base = _timesheet_query(implementation)
	if not base:
		return 0.0, {}
	query, ts = base
	total = flt(query.select(Sum(ts.total_hours)).run()[0][0])

	query, ts = _timesheet_query(implementation)
	record = frappe.qb.DocType("Timesheet Record")
	issue = frappe.qb.DocType("GitLab Issue")
	parent = frappe.qb.DocType("GitLab Issue").as_("parent_issue")
	rows = (
		query.join(record)
		.on((record.timesheet == ts.name) & (record.docstatus == 1))
		.join(issue)
		.on(issue.name == Coalesce(NullIf(record.gitlab_issue, ""), record.gitlab_parent_issue))
		.left_join(parent)
		.on(parent.name == issue.parent_issue)
		.select(
			ts.name,
			ts.total_hours,
			Coalesce(NullIf(issue.gitlab_milestone, ""), parent.gitlab_milestone).as_("milestone"),
		)
	).run(as_dict=True)
	hours = {}
	# a record makes one timesheet; keyed by it, two records on one could not count it twice
	for row in {row.name: row for row in rows if row.milestone}.values():
		hours[row.milestone] = hours.get(row.milestone, 0.0) + flt(row.total_hours)
	return total, hours


def _chapter_hours(milestone_rows, hours):
	return round(sum(hours.get(row.gitlab_milestone, 0.0) for row in milestone_rows), 2)


def _issue_counts(milestones, internal):
	"""{milestone: {"open": n, "closed": n}} from the synced GitLab issues.

	Issues deleted in GitLab never count; confidential ones count unless they are
	hidden from customers. Only the numbers leave the server, no titles.
	"""
	if not milestones:
		return {}
	issue = frappe.qb.DocType("GitLab Issue")
	query = (
		frappe.qb.from_(issue)
		.select(issue.gitlab_milestone, issue.state, Count("*").as_("issues"))
		.where(issue.gitlab_milestone.isin(milestones))
		.where(issue.deleted_in_gitlab == 0)
		.groupby(issue.gitlab_milestone, issue.state)
	)
	if not internal and CONFIDENTIAL_ISSUES_HIDDEN_FROM_CUSTOMERS:
		query = query.where(issue.confidential == 0)
	counts = {}
	for row in query.run(as_dict=True):
		entry = counts.setdefault(row.gitlab_milestone, {"open": 0, "closed": 0})
		entry["closed" if row.state == "closed" else "open"] += row.issues
	return counts


@frappe.whitelist()
def get_milestones(implementation):
	"""The Milestones page: the chapters of an Implementation with their GitLab milestones, then the
	milestones of its GitLab projects that no chapter lists. Open chapters and milestones come in
	the order both sides last set (#2552).

	Customers get only milestones of GitLab projects linked to this Implementation: a chapter may
	list a milestone of any project, such as one of phamos' own apps, which the customer may not know
	about. Nor do they get chapters in CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS or their milestones.

	Each chapter has its estimate and the hours spent on its milestones (#2553), the same figures
	for both sides. The split by milestone is phamos' own planning: staff only.
	"""
	_require_implementation(implementation)

	internal = is_internal_user()
	chapters = frappe.get_all(
		"Implementation Chapter",
		filters={"implementation": implementation},
		fields=["name", "chapter_title", "status", "planned_start", "target_date", "estimate_from", "estimate_to"],
		order_by="planned_start asc, creation asc",
	)
	rows_of = _chapter_milestones([c.name for c in chapters])
	listed = {chapter: [row.gitlab_milestone for row in rows] for chapter, rows in rows_of.items()}
	estimates = {row.gitlab_milestone: _estimate(row) for rows in rows_of.values() for row in rows}
	in_a_chapter = {name for names in listed.values() for name in names}
	total_hours, hours = _hours_by_milestone(implementation)
	orders = latest_orders(implementation)
	open_proposals = set(
		frappe.get_all(
			"Implementation Change",
			filters={"implementation": implementation, "change_type": "Rank", "status": ["in", OPEN_CHANGE_STATUSES]},
			pluck="target_name",
		)
	)
	linked_projects = set(frappe.get_all("GitLab Project", filters={"implementation": implementation}, pluck="name"))

	rows = frappe.get_all(
		"GitLab Milestones",
		or_filters=[
			["name", "in", list(in_a_chapter) or [""]],
			["gitlab_project", "in", list(linked_projects) or [""]],
		],
		fields=list(MILESTONE_FIELDS),
		order_by="due_date asc, title asc",
	)
	# the query puts milestones without a due date first; they belong at the end
	milestones = {m.name: m for m in sorted(rows, key=lambda m: m.due_date is None)}
	if not internal:
		chapters = [c for c in chapters if c.status not in CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS]
		milestones = {name: m for name, m in milestones.items() if m.gitlab_project in linked_projects}
	counts = _issue_counts(list(milestones), internal)

	def order_info(target_doctype, target_name):
		"""When the current order was set, and whether a proposal for a new one is open. The reason
		is on the Decisions page, which leaves out orders a customer must not learn of."""
		change = orders.get((target_doctype, target_name))
		return {
			"applied_on": change and change.applied_on,
			"status": change and change.status,
			"proposal_open": target_name in open_proposals,
		}

	def ranked(names, is_open, target):
		"""Open ones in their order, then the rest (closed, completed, cancelled)."""
		change = orders.get(target)
		open_names = [name for name in names if is_open(name)]
		return in_order(open_names, change and change.ranking) + [name for name in names if not is_open(name)]

	def milestone_row(name):
		m = milestones[name]
		count = counts.get(name, {"open": 0, "closed": 0})
		return {
			"name": m.name,
			"title": m.title or m.name,
			"state": m.state,
			"start_date": m.start_date,
			"due_date": m.due_date,
			"web_url": m.web_url,
			"open": count["open"],
			"closed": count["closed"],
			# staff see why a customer doesn't get this milestone
			"hidden_from_customer": m.gitlab_project not in linked_projects,
			**(
				{
					**estimates.get(name, {"estimate_from": None, "estimate_to": None}),
					"hours_spent": round(hours.get(name, 0.0), 2),
				}
				if internal
				else {}
			),
		}

	by_name = {c.name: c for c in chapters}
	chapter_order = ranked(
		list(by_name),
		lambda name: by_name[name].status in RANKED_CHAPTER_STATUSES,
		("Implementation", implementation),
	)
	shown = [
		{
			"name": c.name,
			"title": c.chapter_title or c.name,
			"status": c.status,
			"planned_start": c.planned_start,
			"target_date": c.target_date,
			"open": c.status in RANKED_CHAPTER_STATUSES,
			"order": order_info("Implementation Chapter", c.name),
			**_estimate(c),
			"hours_spent": _chapter_hours(rows_of.get(c.name, []), hours),
			"milestones": [
				milestone_row(name)
				for name in ranked(
					[name for name in listed.get(c.name, []) if name in milestones],
					lambda name: milestones[name].state != "closed",
					("Implementation Chapter", c.name),
				)
			],
		}
		for c in (by_name[name] for name in chapter_order)
	]
	# `in_a_chapter` still holds the milestones of chapters hidden from customers, so those don't
	# turn up here instead
	others = [milestone_row(name) for name in milestones if name not in in_a_chapter]
	projects = {milestones[row["name"]].gitlab_project for c in shown for row in c["milestones"]}
	projects = (projects | linked_projects) - {None, ""}
	return {
		"side": side_of(implementation),
		"order": order_info("Implementation", implementation),
		# what the chapters shown don't account for: no issue, or an issue outside their milestones
		"hours": {
			"total": round(total_hours, 2),
			"not_attributable": round(total_hours - sum(c["hours_spent"] for c in shown), 2),
		},
		# for phamos to name the meeting an order was decided in; get_list: only what they may read
		"meetings": [
			{"name": m.name, "label": f"{_(m.meeting_type)}, {formatdate(m.meeting_date)}"}
			for m in frappe.get_list(
				"Stakeholder Meeting",
				filters={"implementation": implementation, "docstatus": ["<", 2]},
				fields=["name", "meeting_type", "meeting_date"],
				order_by="meeting_date desc",
				limit=10,
			)
		]
		if internal and frappe.has_permission("Stakeholder Meeting", "read")
		else [],
		"chapters": shown,
		"others": others,
		"projects": frappe.get_all(
			"GitLab Project",
			filters={"name": ["in", list(projects) or [""]]},
			fields=["name", "title", "web_url", "last_synced"],
			order_by="title asc",
		),
	}


# Decisions on plan changes (#2219): proposals, direct edits and their decisions, for both sides.
def _issue_histories(milestones, internal):
	"""[(issue, [(milestone, added_at, removed_at)])] of every issue that is or was in one of the
	milestones, with its whole milestone history (#2554), and how many of them have none yet.

	Those count from the day they were opened in the milestone they are in now, until the sync or
	"Backfill Milestone History" in GitLab Settings has asked GitLab. Which issues count is the
	same as in _issue_counts.
	"""
	were_in = frappe.get_all(MILESTONE_LEDGER, filters={"milestone_id": ["in", milestones]}, pluck="gitlab_issue")
	filters = {"deleted_in_gitlab": 0}
	if not internal and CONFIDENTIAL_ISSUES_HIDDEN_FROM_CUSTOMERS:
		filters["confidential"] = 0
	issues = frappe.get_all(
		"GitLab Issue",
		filters=filters,
		or_filters=[["gitlab_milestone", "in", milestones], ["name", "in", list(set(were_in)) or [""]]],
		fields=["name", "state", "created_at", "closed_at", "gitlab_milestone", "creation"],
	)
	rows = {}
	for row in frappe.get_all(
		MILESTONE_LEDGER,
		filters={"gitlab_issue": ["in", [issue.name for issue in issues] or [""]]},
		fields=["gitlab_issue", "milestone_id", "added_at", "removed_at"],
		order_by="added_at asc",
	):
		rows.setdefault(row.gitlab_issue, []).append((row.milestone_id, row.added_at, row.removed_at))
	histories = [
		(
			issue,
			rows.get(issue.name)
			or [(issue.gitlab_milestone, issue.created_at or _system_to_utc(issue.creation), None)],
		)
		for issue in issues
	]
	return histories, len(issues) - len(rows)


def _scope_reference(implementation, chapter):
	"""Since when the scope of a chapter is compared: {kind, date, moment in UTC}, or None.

	The current baseline if the chapter is in it, else the day the chapter was set as planned.
	A baseline counts from when it was saved, so issues opened later that day are new; one saved
	for an earlier date counts from the end of that date.
	"""
	baseline, chapters, _features = _baseline_rows(implementation)
	if baseline and chapter in chapters:
		moment = baseline.creation
		if getdate(moment) > baseline.baseline_date:
			moment = get_datetime(add_days(baseline.baseline_date, 1))
		return {"kind": "baseline", "date": baseline.baseline_date, "moment": _system_to_utc(moment)}
	planned = frappe.get_all(
		"Implementation Chapter Revision",
		filters={"implementation_chapter": chapter},
		pluck="creation",
		order_by="creation asc",
		limit=1,
	)
	if planned:
		return {"kind": "planned", "date": getdate(planned[0]), "moment": _system_to_utc(planned[0])}
	return None


def _burn_up_scope(implementation, internal):
	"""What the Milestones page shows this user, for the burn-up: (chapters by name, {milestone on one
	of them: chapter}, names of the milestones shown). The rules are those of get_milestones."""
	chapters = {
		c.name: c
		for c in frappe.get_all(
			"Implementation Chapter",
			filters={"implementation": implementation},
			fields=["name", "chapter_title", "status"],
		)
	}
	chapter_of = {
		row.gitlab_milestone: name for name, rows in _chapter_milestones(chapters).items() for row in rows
	}
	linked = frappe.get_all("GitLab Project", filters={"implementation": implementation}, pluck="name")
	shown = frappe.get_all(
		"GitLab Milestones",
		or_filters=[
			["gitlab_project", "in", linked or [""]],
			*([["name", "in", list(chapter_of) or [""]]] if internal else []),
		],
		pluck="name",
	)
	if not internal:
		chapters = {
			name: c for name, c in chapters.items() if c.status not in CHAPTER_STATUSES_HIDDEN_FROM_CUSTOMERS
		}
	shown = {name for name in shown if name not in chapter_of or chapter_of[name] in chapters}
	return chapters, {name: of for name, of in chapter_of.items() if of in chapters}, shown


def _closed_at(issue, history):
	"""When the issue was closed; a closed one without a date counts as closed from its start."""
	return (issue.closed_at or history[0][1]) if issue.state == "closed" else None


def _system_day():
	"""A function that turns a naive UTC time into its calendar day on this site."""
	zone = ZoneInfo(get_system_timezone())
	return lambda moment: moment.replace(tzinfo=timezone.utc).astimezone(zone).date()


@frappe.whitelist()
def get_burn_ups(implementation):
	"""The curve of every chapter and milestone on the Milestones page (#2616):
	{today, chapters: {name: points}, milestones: {name: points}}; none without issues.

	Loaded after the page, so that it doesn't wait for the whole history."""
	_require_implementation(implementation)
	internal = is_internal_user()
	_chapters, chapter_of, shown = _burn_up_scope(implementation, internal)
	milestones_of = {}
	for milestone in shown & set(chapter_of):
		milestones_of.setdefault(chapter_of[milestone], set()).add(milestone)
	by_chapter, by_milestone = {}, {}
	for issue, history in _issue_histories(list(shown), internal)[0] if shown else []:
		closed = _closed_at(issue, history)
		been_in = {row[0] for row in history} & shown
		for milestone in been_in:
			by_milestone.setdefault(milestone, []).append((chapter_stays(history, {milestone}), closed))
		for chapter in {chapter_of[milestone] for milestone in been_in if milestone in chapter_of}:
			by_chapter.setdefault(chapter, []).append((chapter_stays(history, milestones_of[chapter]), closed))
	day_of = _system_day()
	return {
		"today": getdate(today()),
		"chapters": {name: burn_up_points(issues, day_of) for name, issues in by_chapter.items()},
		"milestones": {name: burn_up_points(issues, day_of) for name, issues in by_milestone.items()},
	}


@frappe.whitelist()
def get_chapter_burn_up(implementation, chapter):
	"""All and closed issues of a chapter over time, its pace, and how its scope changed since the
	baseline (#2554). Figures per chapter only, never per person.

	Customers get the same figures without the milestones they don't see, and no name of a chapter
	they don't see.
	"""
	_require_implementation(implementation)
	internal = is_internal_user()
	chapters, chapter_of, shown = _burn_up_scope(implementation, internal)
	if chapter not in chapters:
		frappe.throw(_("This chapter does not belong to the implementation."), frappe.PermissionError)

	def title_of(milestone):
		return _chapter_title(chapters[chapter_of[milestone]]) if milestone in chapter_of else None

	milestones = {name for name in shown if chapter_of.get(name) == chapter}
	return _burn_up(milestones, internal, _scope_reference(implementation, chapter), "chapter", title_of)


@frappe.whitelist()
def get_milestone_burn_up(implementation, milestone):
	"""The same as get_chapter_burn_up for one GitLab milestone (#2616). Its scope is compared since the
	baseline of its chapter; a milestone in no chapter has nothing to compare with."""
	_require_implementation(implementation)
	internal = is_internal_user()
	_chapters, chapter_of, shown = _burn_up_scope(implementation, internal)
	if milestone not in shown:
		frappe.throw(_("This milestone does not belong to the implementation."), frappe.PermissionError)

	def title_of(name):
		return (frappe.db.get_value("GitLab Milestones", name, "title") or name) if name in shown else None

	reference = _scope_reference(implementation, chapter_of[milestone]) if milestone in chapter_of else None
	return _burn_up({milestone}, internal, reference, "milestone", title_of)


def _burn_up(milestones, internal, reference, target, title_of):
	"""The burn-up over `milestones`. Issues that moved out are counted by where they went:
	[{<target>: title_of(milestone), issues: n}], without a title when the user doesn't see it."""
	histories, without_history = _issue_histories(list(milestones), internal) if milestones else ([], 0)
	issues = [(chapter_stays(history, milestones), _closed_at(issue, history)) for issue, history in histories]
	since = None
	if reference:
		since = {**scope_since(issues, reference.pop("moment")), **reference}
		moved_to = {}
		for milestone, count in since["moved_to"].items():
			title = title_of(milestone)
			moved_to[title] = moved_to.get(title, 0) + count
		since["moved_to"] = [{target: title, "issues": count} for title, count in moved_to.items()]
	day_of = _system_day()
	return {
		"today": getdate(today()),
		"points": burn_up_points(issues, day_of),
		"pace": pace(issues, day_of, getdate(today())),
		"since": since,
		# staff see when the figures still miss earlier moves
		"without_history": without_history if internal else 0,
	}


def _chapter_title(chapter):
	return chapter.chapter_title or chapter.name


CHANGE_FIELDS = (
	"name",
	"change_type",
	"status",
	"target_doctype",
	"target_name",
	"old_values",
	"proposed_values",
	"reason",
	"follows_from",
	"decision_reason",
	"dispute_reason",
	"proposed_by",
	"agreed_by_phamos",
	"agreed_by_customer",
	"stakeholder_meeting",
	"creation",
	"decided_on",
	"applied_on",
)


def _waiting_for(change):
	"""Which side must act: the other side of a proposal, the customer on a direct edit, phamos on
	a dispute (to settle it, e.g. in the next meeting). None once decided or while it waits for
	its meeting (Agreed)."""
	if change.status == "Proposed":
		return {"phamos": "customer", "customer": "phamos"}.get(proposer_side(change))
	if change.status == AWAITING_CUSTOMER:
		return "customer"
	if change.status == "Disputed":
		return "phamos"
	return None


def _change_actions(change, side):
	"""What the viewer's side may do with a change, as buttons (the API checks it again)."""
	if not side:
		return []
	if change.status == "Proposed":
		return ["withdraw"] if side == proposer_side(change) else ["agree", "reject"]
	if change.status == AWAITING_CUSTOMER and side == "customer":
		return ["confirm", "dispute"]
	if change.status == "Disputed" and side == "customer":
		return ["confirm"]
	return []


def _json_values(value):
	try:
		parsed = json.loads(value or "{}")
	except ValueError:
		return {}
	return parsed if isinstance(parsed, dict) else {}


def _change_rows(implementation, side, filters=None):
	"""The implementation's plan changes for the cockpit, newest first: what changes from what to
	what, why, who proposed and decided, and what waits for whom. Names only, no e-mail
	addresses. Staff and customers see the same rows (#2219 decision 8); `actions` depend on
	`side`. An order of chapters or milestones shows what moved; a customer gets neither names
	they don't see elsewhere nor an order that moved only those (#2552)."""
	changes = frappe.get_all(
		"Implementation Change",
		filters={"implementation": implementation, **(filters or {})},
		fields=list(CHANGE_FIELDS),
		order_by="creation desc",
	)
	causes = {
		c.name: c
		for c in frappe.get_all(
			"Implementation Change",
			filters={"name": ["in", [c.follows_from for c in changes if c.follows_from] or [""]]},
			fields=["name", "change_type", "target_doctype", "target_name", "old_values", "proposed_values", "applied_on"],
		)
	}
	orders = OrderRows(implementation, [*changes, *causes.values()], is_internal_user())
	changes = [c for c in changes if not (is_order(c.target_doctype, c.change_type) and orders.hidden(c))]
	labels = {}
	for doctype, field in TITLE_FIELDS.items():
		names = [c.target_name for c in changes if c.target_doctype == doctype and c.target_name]
		if names:
			labels[doctype] = dict(
				frappe.get_all(doctype, filters={"name": ["in", names]}, fields=["name", field], as_list=True)
			)
	users = {c.proposed_by for c in changes if c.proposed_by} | {c.agreed_by_phamos for c in changes if c.agreed_by_phamos}
	user_names = dict(
		frappe.get_all("User", filters={"name": ["in", list(users) or [""]]}, fields=["name", "full_name"], as_list=True)
	)
	contact_names = dict(
		frappe.get_all(
			"Contact",
			filters={"name": ["in", [c.agreed_by_customer for c in changes if c.agreed_by_customer] or [""]]},
			fields=["name", "full_name"],
			as_list=True,
		)
	)
	metas = {}
	rows = []
	for change in changes:
		old, new = _json_values(change.old_values), _json_values(change.proposed_values)
		ordering = is_order(change.target_doctype, change.change_type)
		cause = causes.get(change.follows_from)
		if cause and orders.hidden(cause):
			cause = None
		meta = metas.setdefault(change.target_doctype, frappe.get_meta(change.target_doctype))
		rows.append(
			{
				"name": change.name,
				"change_type": change.change_type,
				"status": change.status,
				"target": {
					"doctype": change.target_doctype,
					"name": change.target_name,
					"label": (ordering and order_label(change, orders.chapters))
					or labels.get(change.target_doctype, {}).get(change.target_name)
					or change.target_name
					or implementation,
				},
				"values": orders.moves(change)
				if ordering
				else [
					{"field": field, "label": _(df.label) if df else field, "old": old.get(field), "new": new.get(field)}
					for field, df in ((f, meta.get_field(f)) for f in dict.fromkeys([*new, *old]))
				],
				"reason": change.reason,
				"follows_from": cause
				and {"name": cause.name, "label": order_label(cause, orders.chapters), "applied_on": cause.applied_on},
				"decision_reason": change.decision_reason,
				"dispute_reason": change.dispute_reason,
				"proposed_by": {
					"name": user_names.get(change.proposed_by) or change.proposed_by,
					"side": "phamos" if is_internal_user(change.proposed_by) else "customer",
				}
				if change.proposed_by
				else None,
				"agreed_by_phamos": user_names.get(change.agreed_by_phamos) if change.agreed_by_phamos else None,
				"agreed_by_customer": contact_names.get(change.agreed_by_customer) if change.agreed_by_customer else None,
				"stakeholder_meeting": change.stakeholder_meeting,
				"created": change.creation,
				"decided_on": change.decided_on,
				"applied_on": change.applied_on,
				"waiting_for": _waiting_for(change),
				"actions": _change_actions(change, side),
			}
		)
	return rows


def _decisions_waiting(implementation):
	"""How many plan changes wait for the viewer's side (the count in the nav and on the Overview)."""
	side = side_of(implementation)
	if not side:
		return 0
	# only what _waiting_for reads: this runs on every Overview load
	changes = frappe.get_all(
		"Implementation Change",
		filters={"implementation": implementation, "status": ["in", ("Proposed", AWAITING_CUSTOMER, "Disputed")]},
		fields=["status", "agreed_by_phamos", "agreed_by_customer"],
	)
	return sum(1 for change in changes if _waiting_for(change) == side)


@frappe.whitelist()
def get_changes(implementation):
	"""Every plan change of the implementation for the Decisions page (#2219), newest first, with
	what waits for the viewer and what they may do."""
	_require_implementation(implementation)
	side = side_of(implementation)
	rows = _change_rows(implementation, side)
	return {
		"side": side,
		"changes": rows,
		"waiting_count": sum(1 for row in rows if side and row["waiting_for"] == side),
	}


@frappe.whitelist()
def preview_chapter_dates(implementation, chapter, planned_start=None, target_date=None):
	"""What new dates for one chapter would do to the plan, before anyone proposes or agrees
	(#2219 decision 11). Nothing is saved and nothing is refused for it.

	Returns `end_date` now and with the new dates, `end_shift_days`, the chapter's `slack_days`
	with the new dates, and `clashes`: the dependencies the new dates would overlap. Only agreed
	chapters count, which staff and customers both see.
	"""
	_require_implementation(implementation)
	chapters = frappe.get_all(
		"Implementation Chapter",
		filters={"implementation": implementation, "status": ["in", CHAPTER_STATUSES_ON_CRITICAL_PATH]},
		fields=list(ROADMAP_CHAPTER_FIELDS),
	)
	by_name = {c.name: c for c in chapters}
	if chapter not in by_name:
		frappe.throw(_("Choose a planned chapter of this implementation."))
	current = by_name[chapter]
	new_start = getdate(planned_start) if planned_start else current.planned_start
	new_end = getdate(target_date) if target_date else current.target_date
	if new_start and new_end and getdate(new_end) < getdate(new_start):
		frappe.throw(_("Target Date must be after Planned Start."))

	depends_on = _chapter_dependencies(by_name)
	before = _path_rows(chapters, depends_on)
	after = _path_rows(chapters, depends_on, {chapter: (new_start, new_end)})

	def end_of(rows):
		dates = [getdate(row["target_date"]) for row in rows if row["target_date"]]
		return max(dates) if dates else None

	end_before, end_after = end_of(before), end_of(after)
	moved = {**current, "planned_start": new_start, "target_date": new_end}
	clashes = [
		{"chapter": name, "title": by_name[name].chapter_title or name, "direction": "depends on"}
		for name in depends_on.get(chapter, [])
		if name in by_name and dependency_conflict(by_name[name], moved)
	] + [
		{"chapter": other.name, "title": other.chapter_title or other.name, "direction": "needed by"}
		for other in chapters
		if chapter in depends_on.get(other.name, []) and dependency_conflict(moved, other)
	]
	slack = critical_path(after, end_after)["items"].get(chapter, {}) if end_after else {}
	return {
		"end_date": {"now": end_before, "new": end_after},
		"end_shift_days": _days_between(end_before, end_after) or 0,
		"slack_days": slack.get("slack_days"),
		"clashes": clashes,
	}
