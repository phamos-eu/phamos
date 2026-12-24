# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""General Management cockpit API — department-scoped Issues, Tasks and Checklists (#1946).

Unlike the department cockpits, only the role `phamos General Management` (and System Manager)
gets in: reading Issues or Tasks is not enough. Every whitelisted function checks this first.
"""

import functools
import re

import frappe
from frappe import _
from frappe.utils import add_days, today

from phamos.api import department_cockpit as dc
from phamos.cockpits import appointments, cockpit_chat
from phamos.cockpits.settings import COCKPIT_SETTINGS, COCKPITS, cockpit_window
from phamos.events import team_daily_schedule
from phamos.setup.general_management import GENERAL_MANAGEMENT_ROLE

ACCESS_ROLES = ("System Manager", GENERAL_MANAGEMENT_ROLE)
# This cockpit's chat (phamos.cockpits.cockpit_chat.CHAT_COCKPITS)
CHAT_KEY = "general-management"

CONFIG = dc.CockpitConfig(
	label="General Management",
	department_field="general_management_department",
	project_field="general_management_timesheet_project",
	roles=ACCESS_ROLES,
	settings_method_name="get_general_management_settings",
)


def check_app_permission():
	"""True for Administrator and the ACCESS_ROLES; everyone else stays out (Apps screen, page, API).

	Deliberately not dc.check_app_permission, which also lets in anyone who can read Issue or Task.
	"""
	return can_open(frappe.session.user)


def can_open(user):
	"""Whether `user` may open the cockpit (also guards who joins its chat)."""
	if user in (None, "Guest"):
		return False
	if user == "Administrator":
		return True
	return bool(set(frappe.get_roles(user)) & set(ACCESS_ROLES))


def _require_access(fn):
	"""Refuse a whitelisted call unless check_app_permission() passes.

	functools.wraps keeps the signature, which frappe uses to pick the request arguments.
	"""

	@functools.wraps(fn)
	def wrapper(*args, **kwargs):
		if not check_app_permission():
			frappe.throw(
				_("You do not have permission to access the General Management Cockpit"),
				frappe.PermissionError,
			)
		return fn(*args, **kwargs)

	# Marker for the tests; functools.wraps carries it up through frappe.whitelist's own wrapper.
	wrapper.requires_general_management = True
	return wrapper


@frappe.whitelist()
@_require_access
def get_general_management_settings():
	"""Return the General Management cockpit configuration for the frontend.

	Requires read permission on Issue (checked in department_cockpit.get_settings).

	Returns:
		dict: general_management_department, general_management_timesheet_project,
		general_management_timesheet_project_name (the project's title) and
		general_management_project_count (projects linked to the department).
	"""
	return dc.get_settings(CONFIG)


@frappe.whitelist()
@_require_access
def get_timesheet_project_tasks(project=None):
	"""Return open Tasks for the General Management timesheet project (start-modal dropdown)."""
	return dc.get_timesheet_project_tasks(CONFIG, project=project)


@frappe.whitelist()
@_require_access
def get_inbox(view="assigned", include_closed=0):
	"""Return General Management-scoped Issues for the current user: assigned | created."""
	return dc.get_inbox(CONFIG, view=view, include_closed=include_closed)


@frappe.whitelist()
@_require_access
def get_issues(include_closed=0):
	"""Return all General Management department Issues."""
	return dc.get_issues(CONFIG, include_closed=include_closed)


@frappe.whitelist()
@_require_access
def get_issue(name):
	"""Return Issue detail if it belongs to General Management scope."""
	return dc.get_issue(CONFIG, name)


@frappe.whitelist()
@_require_access
def get_form_options():
	"""Form options scoped to General Management department."""
	return dc.get_form_options(CONFIG)


@frappe.whitelist(methods=["POST"])
@_require_access
def create_issue(
	subject,
	description=None,
	priority=None,
	issue_type=None,
	assign_to=None,
	project=None,
	department=None,
):
	"""Create a General Management-scoped Issue."""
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
@_require_access
def update_status(name, status):
	"""Update Issue status within General Management scope."""
	return dc.update_status(CONFIG, name, status)


@frappe.whitelist(methods=["POST"])
@_require_access
def set_assignees(name, users=None):
	"""Replace Issue assignees within General Management scope."""
	return dc.set_assignees(CONFIG, name, users=users)


@frappe.whitelist()
@_require_access
def get_issue_chat(name):
	"""Return the Raven chat state of an Issue in General Management scope."""
	return dc.get_issue_chat(CONFIG, name)


@frappe.whitelist(methods=["POST"])
@_require_access
def ensure_issue_chat(name):
	"""Start or join the Raven chat of an Issue in General Management scope."""
	return dc.ensure_issue_chat(CONFIG, name)


@frappe.whitelist()
@_require_access
def get_issue_chat_states(names):
	"""Return the chat state per Issue for list views."""
	return dc.get_issue_chat_states(names)


@frappe.whitelist(methods=["POST"])
@_require_access
def open_cockpit_chat():
	"""Start or join the cockpit's chat; its latest messages."""
	return cockpit_chat.open_chat(CHAT_KEY)


@frappe.whitelist()
@_require_access
def get_cockpit_chat_messages():
	"""The cockpit chat's latest messages (the page catches up)."""
	return cockpit_chat.get_messages(CHAT_KEY)


@frappe.whitelist(methods=["POST"])
@_require_access
def send_cockpit_chat_message(text):
	return cockpit_chat.send_message(CHAT_KEY, text)


@frappe.whitelist()
@_require_access
def get_cockpit_chat_person(user):
	"""My chats with someone in the cockpit's chat: our direct message and the channels we share."""
	return cockpit_chat.get_person_chats(CHAT_KEY, user)


@frappe.whitelist()
@_require_access
def get_cockpit_chat_conversation(channel):
	return cockpit_chat.get_conversation(channel)


@frappe.whitelist(methods=["POST"])
@_require_access
def send_cockpit_chat_conversation_message(text, channel=None, user=None):
	return cockpit_chat.send_to_conversation(CHAT_KEY, text, channel=channel, user=user)


@frappe.whitelist()
@_require_access
def get_cockpit_chat_conversation_thread(message):
	return cockpit_chat.get_conversation_thread(message)


@frappe.whitelist(methods=["POST"])
@_require_access
def send_cockpit_chat_conversation_reply(message, text):
	return cockpit_chat.send_conversation_reply(message, text)


@frappe.whitelist()
@_require_access
def get_cockpit_chat_thread(message):
	return cockpit_chat.get_thread(CHAT_KEY, message)


@frappe.whitelist(methods=["POST"])
@_require_access
def send_cockpit_chat_reply(message, text):
	return cockpit_chat.send_thread_reply(CHAT_KEY, message, text)


@frappe.whitelist()
@_require_access
def get_task_chat(name):
	"""Return the Raven chat state of a Task in General Management scope."""
	return dc.get_task_chat(CONFIG, name)


@frappe.whitelist(methods=["POST"])
@_require_access
def ensure_task_chat(name):
	"""Start or join the Raven chat of a Task in General Management scope."""
	return dc.ensure_task_chat(CONFIG, name)


@frappe.whitelist(methods=["POST"])
@_require_access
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
	"""Update whitelisted Issue fields within General Management scope."""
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
@_require_access
def get_tasks(include_completed=0):
	"""Return Tasks for the General Management department."""
	return dc.get_tasks(CONFIG, include_completed=include_completed)


@frappe.whitelist()
@_require_access
def get_checklists(include_completed=0):
	"""Return Checklists linked to General Management Issues/Tasks."""
	return dc.get_checklists(CONFIG, include_completed=include_completed)


@frappe.whitelist()
@_require_access
def get_checklist_dashboard():
	"""Return General Management Checklist dashboard metrics and chart data."""
	return dc.get_checklist_dashboard(CONFIG)


@frappe.whitelist(methods=["POST"])
@_require_access
def create_checklist(
	document,
	reference_record,
	name=None,
	items=None,
	checklist_owner=None,
	checklist_template=None,
):
	"""Create a Checklist linked to a General Management Issue or Task."""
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
@_require_access
@frappe.validate_and_sanitize_search_inputs
def checklist_reference_query(doctype, txt, searchfield, start, page_len, filters):
	"""Search General Management-scoped Issue/Task parents for Checklist creation.

	The access check sits outside frappe's sanitiser: that one finds `searchfield` among the
	positional arguments by the names of the function it wraps, so it must wrap this one (#1956).
	"""
	return dc.checklist_reference_query(CONFIG, doctype, txt, searchfield, start, page_len, filters)


@frappe.whitelist()
@_require_access
def get_task(name):
	"""Return Task detail for the General Management SPA."""
	return dc.get_task(CONFIG, name)


@frappe.whitelist(methods=["POST"])
@_require_access
def update_task_status(name, status):
	"""Update Task status (Kanban drag)."""
	return dc.update_task_status(CONFIG, name, status)


@frappe.whitelist(methods=["POST"])
@_require_access
def update_task_dates(name, exp_start_date=None, exp_end_date=None):
	"""Update Task expected dates (Gantt drag)."""
	return dc.update_task_dates(CONFIG, name, exp_start_date=exp_start_date, exp_end_date=exp_end_date)


@frappe.whitelist(methods=["POST"])
@_require_access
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
	"""Update whitelisted Task fields within General Management scope."""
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
@_require_access
def set_task_assignees(name, users=None):
	"""Replace Task assignees within General Management scope."""
	return dc.set_task_assignees(CONFIG, name, users=users)


@frappe.whitelist(methods=["POST"])
@_require_access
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
	"""Create a Task in the General Management department."""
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
@_require_access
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
	"""Convert an Issue into a Task (General Management cockpit hand-off)."""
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
@_require_access
def add_task_dependency(name, depends_on):
	"""Add a predecessor dependency to a Task (Gantt link mode)."""
	return dc.add_task_dependency(CONFIG, name, depends_on)


@frappe.whitelist(methods=["POST"])
@_require_access
def remove_task_dependency(name, depends_on):
	"""Remove a predecessor from a Task (side panel, Gantt)."""
	return dc.remove_task_dependency(CONFIG, name, depends_on)


@frappe.whitelist()
@_require_access
def search_dependency_candidates(name, txt=""):
	"""Tasks the given Task could depend on, for the side panel's search."""
	return dc.search_dependency_candidates(CONFIG, name, txt)


# --- Company view: "All departments" on the Tasks Gantt (#1948) ---------------------------------

# Cap per department, like department_cockpit.get_tasks.
COMPANY_TASKS_PER_DEPARTMENT = 500
OWN_PREFIX = "general_management"


def _company_cockpits():
	"""The cockpits with a department set in Cockpit Settings, General Management first.

	Returns:
		list[dict]: department, label (the cockpit's name), color (Cockpit Settings, else the
		cockpit's default), route and own (True for General Management). The others follow in the
		order of their tabs in Cockpit Settings. The Personal Cockpit has no department.
	"""
	field_order = [field.fieldname for field in frappe.get_meta(COCKPIT_SETTINGS).fields]
	cockpits = []
	for route, (prefix, default_color) in COCKPITS.items():
		department_field = f"{prefix}_department"
		if department_field not in field_order:
			continue
		department = frappe.db.get_single_value(COCKPIT_SETTINGS, department_field)
		if not department:
			continue
		cockpits.append(
			{
				"department": department,
				"label": prefix.replace("_", " ").title(),
				"color": cockpit_window(route)["color"] or default_color,
				"route": route,
				"own": prefix == OWN_PREFIX,
				"_position": field_order.index(department_field),
			}
		)
	cockpits.sort(key=lambda c: (not c["own"], c["_position"]))
	for cockpit in cockpits:
		del cockpit["_position"]
	return cockpits


@frappe.whitelist()
@_require_access
def get_company_tasks(include_completed=0):
	"""Top-level Tasks of every cockpit department, one group per department (#1948).

	Subtasks (with a Parent Task) stay in the department cockpits. Completed and cancelled Tasks
	only with include_completed, as in department_cockpit.get_tasks.

	Returns:
		list[dict]: the groups of _company_cockpits(), each with its `tasks` (get_tasks rows).
	"""
	frappe.has_permission("Task", "read", throw=True)
	include_completed = frappe.utils.cint(include_completed)
	groups = []
	for cockpit in _company_cockpits():
		filters = [["department", "=", cockpit["department"]], ["parent_task", "is", "not set"]]
		if not include_completed:
			filters.append(["status", "not in", ["Cancelled", "Template", "Completed"]])
		rows = frappe.get_list(
			"Task",
			filters=filters,
			fields=dc.TASK_LIST_FIELDS,
			order_by="exp_start_date asc, modified desc",
			limit_page_length=COMPANY_TASKS_PER_DEPARTMENT,
		)
		groups.append({**cockpit, "tasks": [dc._serialize_task_row(row) for row in rows]})
	return groups


@frappe.whitelist()
@_require_access
def get_company_task(name):
	"""Read-only detail of a Task of a cockpit department, for the company view (#1948).

	Returns:
		dict: the department_cockpit task detail plus `cockpit` (label, color, route, own) of the
		Task's department. Throws for a Task outside the cockpit departments.
	"""
	doc = frappe.get_doc("Task", name)
	doc.check_permission("read")
	cockpit = next((c for c in _company_cockpits() if c["department"] == doc.department), None)
	if not cockpit:
		frappe.throw(_("This task is not in a department with a cockpit."), frappe.PermissionError)
	return {**dc._serialize_task_detail(doc), "cockpit": cockpit}


# --- Company appointments (#1949) ---------------------------------------------------------------
# Company-wide appointments are the rows of the General Management Department's Event Schedule
# ("Team Daily Schedule", phamos/setup/event_schedule.py); saving the Department sends them as
# Mailcow invites (phamos.events.team_daily_schedule), whose source link then points to it.
# The logic is shared with the Team Cockpit (phamos.cockpits.appointments, #1979).

# kept here for callers and tests that import them from this module
EVENT_TABLE = appointments.EVENT_TABLE
WEEKDAYS = appointments.WEEKDAYS
APPOINTMENT_FIELDS = appointments.APPOINTMENT_FIELDS
_sync_error_line = appointments._sync_error_line
_serialize_appointment = appointments._serialize_appointment
_allowed_mailboxes = appointments._allowed_mailboxes


def _appointments_department():
	"""The General Management Department from Cockpit Settings, or throw."""
	department = frappe.db.get_single_value(COCKPIT_SETTINGS, CONFIG.department_field)
	if not department:
		frappe.throw(_("Configure {0} Department in Cockpit Settings.").format(CONFIG.label))
	return department


def _department_doc():
	return frappe.get_doc("Department", _appointments_department())


@frappe.whitelist()
@_require_access
def get_company_appointments():
	"""Company-wide appointments: the Event Schedule rows of the General Management Department.

	Returns:
		dict: department, department_label and appointments (rows with attendee lists and the
		Mailcow sync status).
	"""
	department_doc = _department_doc()
	return {
		"department": department_doc.name,
		"department_label": department_doc.department_name,
		"appointments": appointments.list_appointments(department_doc),
	}


@frappe.whitelist()
@_require_access
def get_appointment_options():
	"""What the appointment dialog offers (mailboxes and people by department)."""
	return appointments.appointment_options()


@frappe.whitelist(methods=["POST"])
@_require_access
def save_appointment(appointment):
	"""Create or update a company appointment and send its invite."""
	return appointments.save_appointment(_department_doc(), appointment)


@frappe.whitelist(methods=["POST"])
@_require_access
def delete_appointment(name):
	"""Remove a company appointment; the Mailcow sync cancels its invite."""
	return appointments.delete_appointment(_department_doc(), name)


# --- Contracts (#2148) -----------------------------------------------------------------------------
# ERPNext's standard Contract, typed by phamos' Contract Type (AVV, NDA, ...). Read through
# frappe.get_list, so the role's Contract rights (phamos/setup/general_management.py) apply.

CONTRACT_FIELDS = (
	"name",
	"custom_contract_type",
	"party_type",
	"party_name",
	"party_full_name",
	"status",
	"is_signed",
	"start_date",
	"end_date",
	"docstatus",
)
CONTRACT_STATUSES = ("Unsigned", "Active", "Inactive")
CONTRACT_LIMIT = 500
# Upper bound for the "ends within N days" filter: ten years.
MAX_ENDING_WITHIN_DAYS = 3650


@frappe.whitelist()
@_require_access
def get_contracts(contract_type=None, status=None, party=None, ending_within_days=None):
	"""Contracts for the list, newest first; cancelled ones stay out.

	Args:
		contract_type: a Contract Type name, or empty for all.
		status: Unsigned, Active or Inactive, or empty for all.
		party: text matched against the party's ID and name.
		ending_within_days: only contracts whose end date lies between today and today + N days.

	Returns:
		list[dict]: CONTRACT_FIELDS per contract, at most CONTRACT_LIMIT.
	"""
	filters = [["docstatus", "<", 2]]
	if contract_type:
		filters.append(["custom_contract_type", "=", contract_type])
	if status:
		if status not in CONTRACT_STATUSES:
			frappe.throw(_("Unknown contract status: {0}").format(status))
		filters.append(["status", "=", status])
	if ending_within_days not in (None, ""):
		# cint() would turn "abc" into 0 ("ends today") and a huge number makes add_days overflow,
		# so only whole numbers in a sane range are accepted.
		days_text = str(ending_within_days).strip()
		if not re.fullmatch(r"[0-9]{1,5}", days_text) or int(days_text) > MAX_ENDING_WITHIN_DAYS:
			frappe.throw(
				_("Days must be a whole number from 0 to {0}.").format(MAX_ENDING_WITHIN_DAYS)
			)
		days = int(days_text)
		filters.append(["end_date", "between", [today(), add_days(today(), days)]])
	or_filters = None
	if party:
		# Escape LIKE wildcards so a typed % or _ matches itself (MariaDB's LIKE escape is a backslash).
		escaped = party.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
		pattern = f"%{escaped}%"
		or_filters = [["party_name", "like", pattern], ["party_full_name", "like", pattern]]
	return frappe.get_list(
		"Contract",
		fields=list(CONTRACT_FIELDS),
		filters=filters,
		or_filters=or_filters,
		order_by="modified desc",
		limit_page_length=CONTRACT_LIMIT,
	)


@frappe.whitelist()
@_require_access
def get_contract_options():
	"""What the Contracts filters offer: the contract types and the statuses."""
	return {
		"types": frappe.get_all("Contract Type", pluck="name", order_by="name asc"),
		"statuses": list(CONTRACT_STATUSES),
		# The list stops at this many rows; the page then shows "500+" instead of a wrong total.
		"limit": CONTRACT_LIMIT,
	}
