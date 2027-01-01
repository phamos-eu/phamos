# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""How many booked hours reach an Implementation Module, per Implementation (#2564, part of #2252).

The ranges for new projects are to come from the hours of past ones. This report shows how far that can work
today and where the gaps are. It only reads, and it adds hours up: no employee and no single record is shown.
The reference doctype is Implementation, not Timesheet Record: the implementation team may not read the records.
"""

import frappe
from frappe import _
from frappe.query_builder.functions import Coalesce, NullIf, Sum
from frappe.utils import add_days, flt, getdate

# The paths from a timesheet record to a module, the first match wins. The feature path ends with #2555.
PATHS = ("chapter", "feature", "project_row")
SEVERAL, NONE = "several", "none"
HOUR_FIELDS = ("booked", "billable", *PATHS, SEVERAL, NONE)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if filters.from_date and filters.to_date and getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("From Date must be before To Date"))
	return get_columns(), get_data(filters)


def get_columns():
	def hours(fieldname, label, width=130):
		return {"fieldname": fieldname, "label": label, "fieldtype": "Float", "precision": 2, "width": width}

	# For users with User Permissions Frappe checks every Link column and refuses the whole report if one can't be read.
	can_open = frappe.has_permission("Customer", "read")
	customer = {"fieldtype": "Link", "options": "Customer"} if can_open else {"fieldtype": "Data"}
	return [
		{"fieldname": "implementation", "label": _("Implementation"), "fieldtype": "Link", "options": "Implementation", "width": 240},
		{"fieldname": "customer", "label": _("Customer"), **customer, "width": 180},
		hours("booked", _("Booked Hours")),
		hours("billable", _("Billable Hours"), 150),
		hours("chapter", _("Via Chapter")),
		hours("feature", _("Via Feature")),
		hours("project_row", _("Via Project Row"), 150),
		hours(SEVERAL, _("Several Modules"), 140),
		hours(NONE, _("No Module")),
		{"fieldname": "none_percent", "label": _("No Module (%)"), "fieldtype": "Percent", "width": 130},
	]


def get_data(filters):
	implementations = _implementations(filters)
	# Hours outside any Implementation belong to nobody's scope: only for users who may read all of them.
	with_rest = not (filters.customer or filters.implementation) and len(implementations) == frappe.db.count("Implementation")
	groups = _booked_hours(filters, implementations, with_rest)

	rows = {}
	for group, path in zip(groups, attribute(groups), strict=True):
		row = rows.setdefault(group.implementation, dict.fromkeys(HOUR_FIELDS, 0.0))
		row["booked"] += flt(group.seconds) / 3600
		row["billable"] += flt(group.billable)
		row[path] += flt(group.seconds) / 3600

	data = [
		_row(hours, implementation=name, customer=implementations[name])
		for name, hours in sorted(rows.items(), key=lambda item: -item[1]["booked"])
		if name
	]
	if None in rows:
		data.append(_row(rows[None], implementation=_("Without Implementation"), is_label=1))
	if data:
		total = {field: sum(hours[field] for hours in rows.values()) for field in HOUR_FIELDS}
		# Not Frappe's total row: it averages the percent column, whatever the size of each Implementation.
		data.append(_row(total, implementation=_("Total"), is_label=1, bold=1))
	return data


def _row(hours, **values):
	percent = 100 * hours[NONE] / hours["booked"] if hours["booked"] else 0
	return {**values, **{field: flt(hours[field], 2) for field in HOUR_FIELDS}, "none_percent": flt(percent, 1)}


def _implementations(filters):
	"""{name: customer} of the Implementations the user may read, as the cockpit decides it."""
	conditions = {}
	if filters.customer:
		conditions["customer"] = filters.customer
	if filters.implementation:
		conditions["name"] = filters.implementation
	rows = frappe.get_list("Implementation", filters=conditions, fields=["name", "customer"], limit_page_length=0)
	return {row.name: row.customer for row in rows}


def _booked_hours(filters, implementations, with_rest):
	"""Hours of the submitted timesheet records, added up per Implementation, project and GitLab issue."""
	record = frappe.qb.DocType("Timesheet Record")
	project = frappe.qb.DocType("Project")
	# The record keeps an issue without a parent in gitlab_parent_issue (issue_refs.py).
	issue = Coalesce(NullIf(record.gitlab_issue, ""), NullIf(record.gitlab_parent_issue, ""))
	implementation = NullIf(project.custom_implementation, "")
	scope = implementation.isin(list(implementations) or [""])
	query = (
		frappe.qb.from_(record)
		.left_join(project)
		.on(project.name == record.project)
		.select(
			implementation.as_("implementation"),
			record.project,
			issue.as_("issue"),
			Sum(record.actual_time).as_("seconds"),
			Sum(record.billable_hours).as_("billable"),
		)
		.where(record.docstatus == 1)
		.where((scope | implementation.isnull()) if with_rest else scope)
		.groupby(implementation, record.project, issue)
	)
	if filters.from_date:
		query = query.where(record.from_time >= getdate(filters.from_date))
	if filters.to_date:
		query = query.where(record.from_time < add_days(getdate(filters.to_date), 1))
	return query.run(as_dict=True)


def attribute(groups):
	"""For each group (implementation, project, issue) the path that gives exactly one module, else SEVERAL or NONE."""
	issues = _issues({group.issue for group in groups if group.issue})
	chapters = _chapter_modules()
	project_rows = _project_row_modules()
	result = []
	for group in groups:
		issue = issues.get(group.issue) or frappe._dict()
		modules = {
			"chapter": chapters.get((group.implementation, issue.milestone), set()),
			"feature": {issue.feature_module} if issue.feature_module else set(),
			"project_row": project_rows.get((group.implementation, group.project), set()),
		}
		path = next((path for path in PATHS if len(modules[path]) == 1), None)
		result.append(path or (SEVERAL if any(modules.values()) else NONE))
	return result


def _issues(names):
	"""{issue: milestone, feature_module}; what the issue itself doesn't have comes from its parent, the milestone
	by the same rule as the chapter hours of the cockpit (_hours_by_milestone, #2553)."""
	if not names:
		return {}
	issue = frappe.qb.DocType("GitLab Issue")
	parent = frappe.qb.DocType("GitLab Issue").as_("parent_issue")
	feature = frappe.qb.DocType("Implementation Feature")
	parent_feature = frappe.qb.DocType("Implementation Feature").as_("parent_feature")
	rows = (
		frappe.qb.from_(issue)
		.left_join(parent)
		.on(parent.name == issue.parent_issue)
		.left_join(feature)
		.on(feature.name == issue.implementation_feature)
		.left_join(parent_feature)
		.on(parent_feature.name == parent.implementation_feature)
		.select(
			issue.name,
			Coalesce(NullIf(issue.gitlab_milestone, ""), parent.gitlab_milestone).as_("milestone"),
			Coalesce(NullIf(feature.module, ""), parent_feature.module).as_("feature_module"),
		)
		.where(issue.name.isin(list(names)))
	).run(as_dict=True)
	return {row.name: row for row in rows}


def _chapter_modules():
	"""{(implementation, milestone): modules of the chapters that list it}."""
	chapter = frappe.qb.DocType("Implementation Chapter")
	listed = frappe.qb.DocType("Implementation Chapter Milestone")
	return _module_sets(
		frappe.qb.from_(listed)
		.join(chapter)
		.on((chapter.name == listed.parent) & (listed.parenttype == "Implementation Chapter"))
		.select(chapter.implementation, listed.gitlab_milestone, chapter.module)
		.where(NullIf(chapter.module, "").isnotnull())
	)


def _project_row_modules():
	"""{(implementation, project): modules of the Implementation's rows that name the project}."""
	item = frappe.qb.DocType("Implementation Item")
	return _module_sets(
		frappe.qb.from_(item)
		.select(item.parent, item.project, item.module)
		.where(item.parenttype == "Implementation")
		.where(NullIf(item.project, "").isnotnull())
		.where(NullIf(item.module, "").isnotnull())
	)


def _module_sets(query):
	modules = {}
	for implementation, key, module in query.run():
		modules.setdefault((implementation, key), set()).add(module)
	return modules
