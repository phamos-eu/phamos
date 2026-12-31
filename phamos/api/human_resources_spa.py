# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Human Resources cockpit API — department-scoped Issues and Tasks."""

import frappe

from phamos.api import department_cockpit as dc
from phamos.phamos.hr import sick_leave

CONFIG = dc.CockpitConfig(
	label="Human Resources",
	department_field="human_resources_department",
	project_field="human_resources_timesheet_project",
	roles=("System Manager", "HR Manager", "HR User"),
	settings_method_name="get_human_resources_settings",
)

# Privacy mode (#1839): seconds data stays visible when the setting is empty.
DEFAULT_PRIVACY_REVEAL_SECONDS = 120


def check_app_permission():
	"""Show the Human Resources cockpit on the Apps screen for eligible users."""
	return dc.check_app_permission(CONFIG)


def can_join_chat(user):
	"""Whether `user` may be in this cockpit's chat (phamos.cockpits.cockpit_chat)."""
	return dc.can_join_chat(CONFIG, user)


@frappe.whitelist()
def get_human_resources_settings():
	"""Return the Human Resources cockpit configuration for the frontend.

	Requires read permission on Issue (checked in department_cockpit.get_settings).

	Returns:
		dict: human_resources_department, human_resources_timesheet_project,
		human_resources_timesheet_project_name (the project's title) and
		human_resources_project_count (projects linked to the department).
	"""
	return dc.get_settings(CONFIG)


@frappe.whitelist()
def get_privacy_settings():
	"""How long the HR Cockpit's privacy mode shows data after "Show data" (#1839).

	No role check: a duration is not sensitive, and every cockpit user needs it to draw the top bar.
	"""
	seconds = frappe.db.get_single_value(sick_leave.SETTINGS, "human_resources_privacy_reveal_seconds")
	return {"reveal_seconds": int(seconds) if seconds else DEFAULT_PRIVACY_REVEAL_SECONDS}


@frappe.whitelist()
def get_timesheet_project_tasks(project=None):
	"""Return open Tasks for the HR timesheet project (start-modal dropdown)."""
	return dc.get_timesheet_project_tasks(CONFIG, project=project)


@frappe.whitelist()
def get_inbox(view="assigned", include_closed=0):
	"""Return HR-scoped Issues for the current user: assigned | created."""
	return dc.get_inbox(CONFIG, view=view, include_closed=include_closed)


@frappe.whitelist()
def get_issues(include_closed=0):
	"""Return all HR department Issues."""
	return dc.get_issues(CONFIG, include_closed=include_closed)


@frappe.whitelist()
def get_issue(name):
	"""Return Issue detail if it belongs to HR scope."""
	return dc.get_issue(CONFIG, name)


@frappe.whitelist()
def get_form_options():
	"""Form options scoped to HR department."""
	return dc.get_form_options(CONFIG)


@frappe.whitelist(methods=["POST"])
def create_issue(
	subject,
	description=None,
	priority=None,
	issue_type=None,
	assign_to=None,
	project=None,
	department=None,
):
	"""Create an HR-scoped Issue."""
	return dc.create_issue(
		CONFIG,
		subject,
		description=description,
		priority=priority,
		issue_type=issue_type,
		assign_to=assign_to,
		project=project,
		department=department,
	)


@frappe.whitelist(methods=["POST"])
def update_status(name, status):
	"""Update Issue status within HR scope."""
	return dc.update_status(CONFIG, name, status)


@frappe.whitelist(methods=["POST"])
def set_assignees(name, users=None):
	"""Replace Issue assignees within HR scope."""
	return dc.set_assignees(CONFIG, name, users=users)


@frappe.whitelist()
def get_issue_chat(name):
	"""Return the Raven chat state of an Issue in HR scope."""
	return dc.get_issue_chat(CONFIG, name)


@frappe.whitelist(methods=["POST"])
def ensure_issue_chat(name):
	"""Start or join the Raven chat of an Issue in HR scope."""
	return dc.ensure_issue_chat(CONFIG, name)


@frappe.whitelist()
def get_issue_chat_states(names):
	"""Return the chat state per Issue for list views."""
	return dc.get_issue_chat_states(names)


@frappe.whitelist()
def get_task_chat(name):
	"""Return the Raven chat state of a Task in HR scope."""
	return dc.get_task_chat(CONFIG, name)


@frappe.whitelist(methods=["POST"])
def ensure_task_chat(name):
	"""Start or join the Raven chat of a Task in HR scope."""
	return dc.ensure_task_chat(CONFIG, name)



@frappe.whitelist(methods=["POST"])
def update_issue(
	name,
	subject=None,
	description=None,
	priority=None,
	issue_type=None,
	project=None,
	custom_team=None,
	modified=None,
):
	"""Update whitelisted Issue fields within HR scope."""
	fields = {}
	if subject is not None:
		fields["subject"] = subject
	if description is not None:
		fields["description"] = description
	if priority is not None:
		fields["priority"] = priority
	if issue_type is not None:
		fields["issue_type"] = issue_type
	if project is not None:
		fields["project"] = project
	if custom_team is not None:
		fields["custom_team"] = custom_team
	if modified is not None:
		fields["modified"] = modified
	return dc.update_issue(CONFIG, name, **fields)


@frappe.whitelist()
def get_tasks(include_completed=0):
	"""Return Tasks for the HR department."""
	return dc.get_tasks(CONFIG, include_completed=include_completed)


@frappe.whitelist()
def get_checklists(include_completed=0):
	"""Return Checklists linked to HR Issues/Tasks."""
	return dc.get_checklists(CONFIG, include_completed=include_completed)


@frappe.whitelist()
def get_checklist_dashboard():
	"""Return HR Checklist dashboard metrics and chart data."""
	return dc.get_checklist_dashboard(CONFIG)


@frappe.whitelist(methods=["POST"])
def create_checklist(
	document,
	reference_record,
	name=None,
	items=None,
	checklist_owner=None,
	checklist_template=None,
):
	"""Create a Checklist linked to an HR Issue or Task."""
	return dc.create_checklist(
		CONFIG,
		document,
		reference_record,
		name=name,
		items=items,
		checklist_owner=checklist_owner,
		checklist_template=checklist_template,
	)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def checklist_reference_query(doctype, txt, searchfield, start, page_len, filters):
	"""Search HR-scoped Issue/Task parents for Checklist creation."""
	return dc.checklist_reference_query(CONFIG, doctype, txt, searchfield, start, page_len, filters)


@frappe.whitelist()
def get_task(name):
	"""Return Task detail for the HR SPA."""
	return dc.get_task(CONFIG, name)


@frappe.whitelist(methods=["POST"])
def update_task_status(name, status):
	"""Update Task status (Kanban drag)."""
	return dc.update_task_status(CONFIG, name, status)


@frappe.whitelist(methods=["POST"])
def update_task_dates(name, exp_start_date=None, exp_end_date=None):
	"""Update Task expected dates (Gantt drag)."""
	return dc.update_task_dates(CONFIG, name, exp_start_date=exp_start_date, exp_end_date=exp_end_date)


@frappe.whitelist(methods=["POST"])
def update_task(
	name,
	subject=None,
	description=None,
	priority=None,
	status=None,
	exp_start_date=None,
	exp_end_date=None,
	progress=None,
	project=None,
	custom_task_owner=None,
	custom_team=None,
	modified=None,
):
	"""Update whitelisted Task fields within HR scope."""
	fields = {}
	if subject is not None:
		fields["subject"] = subject
	if description is not None:
		fields["description"] = description
	if priority is not None:
		fields["priority"] = priority
	if status is not None:
		fields["status"] = status
	if exp_start_date is not None:
		fields["exp_start_date"] = exp_start_date
	if exp_end_date is not None:
		fields["exp_end_date"] = exp_end_date
	if progress is not None:
		fields["progress"] = progress
	if project is not None:
		fields["project"] = project
	if custom_task_owner is not None:
		fields["custom_task_owner"] = custom_task_owner
	if custom_team is not None:
		fields["custom_team"] = custom_team
	if modified is not None:
		fields["modified"] = modified
	return dc.update_task(CONFIG, name, **fields)


@frappe.whitelist(methods=["POST"])
def set_task_assignees(name, users=None):
	"""Replace Task assignees within HR scope."""
	return dc.set_task_assignees(CONFIG, name, users=users)


@frappe.whitelist(methods=["POST"])
def create_task(
	subject,
	description=None,
	priority=None,
	project=None,
	department=None,
	exp_start_date=None,
	exp_end_date=None,
	expected_time=None,
	custom_task_owner=None,
	task_type=None,
):
	"""Create a Task in the HR department."""
	return dc.create_task(
		CONFIG,
		subject,
		description=description,
		priority=priority,
		project=project,
		department=department,
		exp_start_date=exp_start_date,
		exp_end_date=exp_end_date,
		expected_time=expected_time,
		custom_task_owner=custom_task_owner,
		task_type=task_type,
	)


@frappe.whitelist(methods=["POST"])
def create_task_from_issue(
	issue_name,
	exp_start_date,
	exp_end_date,
	assignees=None,
	subject=None,
	description=None,
	priority=None,
	project=None,
	depends_on=None,
):
	"""Convert an Issue into a Task (HR cockpit hand-off)."""
	return dc.create_task_from_issue(
		CONFIG,
		issue_name,
		exp_start_date=exp_start_date,
		exp_end_date=exp_end_date,
		assignees=assignees,
		subject=subject,
		description=description,
		priority=priority,
		project=project,
		depends_on=depends_on,
	)


@frappe.whitelist(methods=["POST"])
def add_task_dependency(name, depends_on):
	"""Add a predecessor dependency to a Task (Gantt link mode)."""
	return dc.add_task_dependency(CONFIG, name, depends_on)


@frappe.whitelist(methods=["POST"])
def remove_task_dependency(name, depends_on):
	"""Remove a predecessor from a Task (side panel, Gantt)."""
	return dc.remove_task_dependency(CONFIG, name, depends_on)


@frappe.whitelist()
def search_dependency_candidates(name, txt=""):
	"""Tasks the given Task could depend on, for the side panel's search."""
	return dc.search_dependency_candidates(CONFIG, name, txt)
