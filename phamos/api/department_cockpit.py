# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Shared cockpit engine — Issues, Tasks, Checklists and timesheet settings.

Every cockpit is a CockpitConfig: department cockpits are scoped to a Department
from Cockpit Settings, the Personal Cockpit (scope="personal") to the records
assigned to the session user through ToDo, the Team Cockpit (scope="team") to the
records of the session user's active Team.
"""

from dataclasses import dataclass
from datetime import timedelta
from statistics import median
from typing import Callable, Optional

import frappe
from frappe import _
from frappe.desk.form.load import get_assignments
from frappe.utils import get_datetime, get_fullname, getdate, now_datetime

from frappe.desk.form.assign_to import add as add_assignment
from frappe.desk.form.assign_to import remove as remove_assignment

from phamos.api import issue_chat
from phamos.api.issue_common import (
	LIST_FIELDS,
	_parse_assignees,
	_parse_list,
	_status_filters,
	enrich_issue_rows_for_search,
)
from phamos.api.issue_common import create_issue as _create_issue
from phamos.api.issue_common import get_form_options as _base_form_options
from phamos.api.issue_common import set_assignees as _set_assignees
from phamos.api.issue_common import update_status as _update_status
from phamos.api.presence import assert_fields_unlocked
from phamos.cockpits import teams
from phamos.cockpits.settings import COCKPIT_SETTINGS
from phamos.phriend.gitlab_issues import issue_gitlab_issues
from phamos.phriend.report import issue_report

ISSUE_EDITABLE_FIELDS = ("subject", "description", "priority", "issue_type", "project", "custom_team")
TASK_EDITABLE_FIELDS = (
	"subject",
	"custom_task_owner",
	"description",
	"priority",
	"status",
	"exp_start_date",
	"exp_end_date",
	"progress",
	"project",
	"custom_team",
)

TASK_LIST_FIELDS = [
	"name",
	"subject",
	"description",
	"status",
	"priority",
	"project",
	"department",
	"exp_start_date",
	"exp_end_date",
	"progress",
	"color",
	"depends_on_tasks",
	"modified",
	"_assign",
]

TASK_KANBAN_STATUSES = ("Open", "Working", "Pending Review", "Overdue", "Completed")
TASK_PRIORITIES = ("Low", "Medium", "High", "Urgent")

# Row cap for get_checklists (no real pagination yet — see phamos/phamos#1395).
# Comfortably above any department's current volume; raise further, or build
# real pagination, if a department ever gets close to it.
CHECKLIST_LIST_LIMIT = 1000

# Row cap for get_issues (no real pagination yet — see phamos/phamos#1396).
# IssuesInbox.vue deliberately fetches Closed issues too (include_closed=1)
# so its status filter can toggle them in client-side with no extra round
# trip; this cap is what stops that from being truly unbounded.
ISSUE_LIST_LIMIT = 1000

COCKPIT_SCOPES = ("department", "personal", "team")


@dataclass(frozen=True)
class CockpitConfig:
	"""Cockpit configuration: department-scoped (Cockpit Settings fields), personal, or scoped
	to the session user's active Team (phamos.cockpits.teams, #1955)."""

	label: str
	department_field: str
	project_field: str
	roles: tuple
	settings_method_name: str = ""
	scope: str = "department"

	def __post_init__(self):
		if self.scope not in COCKPIT_SCOPES:
			raise ValueError(f"Unknown cockpit scope: {self.scope}")

	@property
	def is_personal(self) -> bool:
		return self.scope == "personal"

	@property
	def is_team(self) -> bool:
		return self.scope == "team"

	@property
	def project_name_key(self) -> str:
		return f"{self.project_field}_name"

	@property
	def project_count_key(self) -> str:
		prefix = self.department_field.replace("_department", "")
		return f"{prefix}_project_count"


def _user_label(user):
	if not user:
		return ""
	return get_fullname(user) or user


def _get_department(config: CockpitConfig):
	if not config.department_field:
		return None
	return frappe.db.get_single_value(COCKPIT_SETTINGS, config.department_field)


def _get_project(config: CockpitConfig):
	if not config.project_field:
		return None
	return frappe.db.get_single_value(COCKPIT_SETTINGS, config.project_field)


def _team_or_filters(team):
	"""or_filters for the Issues or Tasks of `team`: named on the record (custom_team), or in a
	Project of one of the team's Implementations."""
	or_filters = [["custom_team", "=", team]]
	project_names = teams.team_projects(team)
	if project_names:
		or_filters.append(["project", "in", project_names])
	return or_filters


def _in_team_scope(doc, team):
	if doc.get("custom_team") == team:
		return True
	return bool(doc.project) and doc.project in teams.team_projects(team)


def _personal_reference_names():
	"""Issue and Task names referenced by the session user's open ToDos (assignments)."""
	rows = frappe.get_all(
		"ToDo",
		filters={
			"allocated_to": frappe.session.user,
			"status": "Open",
			"reference_type": ("in", ("Issue", "Task")),
		},
		fields=["reference_type", "reference_name"],
		limit_page_length=0,
	)
	names = {"Issue": [], "Task": []}
	for row in rows:
		if row.reference_name and row.reference_name not in names[row.reference_type]:
			names[row.reference_type].append(row.reference_name)
	return names


def _personal_todo_names():
	"""My ToDos that can carry checklists: allocated to me and not cancelled."""
	return frappe.get_all(
		"ToDo",
		filters={"allocated_to": frappe.session.user, "status": ("!=", "Cancelled")},
		pluck="name",
		limit_page_length=0,
	)


def _is_assigned(doctype, name):
	return bool(
		frappe.db.exists(
			"ToDo",
			{
				"reference_type": doctype,
				"reference_name": name,
				"allocated_to": frappe.session.user,
				"status": "Open",
			},
		)
	)


def _personal_in_scope(doctype, doc):
	"""Personal detail/write gate: assigned to me, or created by me.

	Lists show assigned records only; the owner fallback keeps create flows and
	"remove myself" working before or after the assignment ToDo exists.
	"""
	return doc.owner == frappe.session.user or _is_assigned(doctype, doc.name)


def _project_department(project):
	return frappe.db.get_value("Project", project, "department") if project else None


def _get_project_names(config: CockpitConfig, department=None):
	department = department or _get_department(config)
	if not department:
		return []
	return frappe.get_all(
		"Project",
		filters={"department": department},
		pluck="name",
		limit_page_length=500,
	)


def _issue_or_filters(config: CockpitConfig, department=None):
	if config.is_personal:
		names = _personal_reference_names()["Issue"]
		return [["name", "in", names]] if names else []
	if config.is_team:
		return _team_or_filters(teams.require_active_team())

	department = department or _get_department(config)
	if not department:
		return []

	or_filters = []
	project_names = _get_project_names(config, department)
	if project_names:
		or_filters.append(["project", "in", project_names])
	if frappe.get_meta("Issue").has_field("custom_department"):
		or_filters.append(["custom_department", "=", department])
	return or_filters


def _issue_in_scope(config: CockpitConfig, doc):
	if config.is_personal:
		return _personal_in_scope("Issue", doc)
	if config.is_team:
		return _in_team_scope(doc, teams.require_active_team())

	department = _get_department(config)
	if not department:
		return False

	if getattr(doc, "custom_department", None) == department:
		return True

	if doc.project:
		project_department = frappe.db.get_value("Project", doc.project, "department")
		if project_department == department:
			return True

	return False


def _ensure_issue_in_scope(config: CockpitConfig, doc):
	if not _issue_in_scope(config, doc):
		if config.is_personal:
			frappe.throw(_("This issue is not assigned to you."))
		if config.is_team:
			frappe.throw(_("This issue does not belong to your team."))
		frappe.throw(
			_("This issue is not in the {0} department scope.").format(config.label)
		)


def _require_department(config: CockpitConfig):
	"""The cockpit's Department, or throw. None for the scopes that have none: personal, and team,
	which needs an active team instead."""
	if config.is_personal:
		return None
	if config.is_team:
		teams.require_active_team()
		return None
	department = _get_department(config)
	if not department:
		frappe.throw(
			_("{0} Department is not configured in Cockpit Settings.").format(config.label),
			title=_("Configuration required"),
		)
	return department


def validate_project(config: CockpitConfig, project):
	if config.is_personal or config.is_team:
		return
	if not project:
		frappe.throw(_("Project is required for {0} issues.").format(config.label))
	department = _require_department(config)
	project_department = frappe.db.get_value("Project", project, "department")
	if project_department != department:
		frappe.throw(
			_("Project {0} is not linked to {1} department {2}.").format(
				project, config.label, department
			)
		)


def check_app_permission(config: CockpitConfig, extra_doctypes=()):
	if frappe.session.user in (None, "Guest"):
		return False
	if frappe.session.user == "Administrator":
		return True

	user_type = frappe.get_cached_value("User", frappe.session.user, "user_type")
	if user_type == "Website User":
		return False

	if config.is_personal:
		return True
	if config.is_team:
		return bool(teams.available_teams())

	roles = set(frappe.get_roles())
	if roles & set(config.roles):
		return True

	if frappe.has_permission("Issue", ptype="read") or frappe.has_permission("Task", ptype="read"):
		return True

	for doctype in extra_doctypes:
		if frappe.has_permission(doctype, ptype="read"):
			return True

	return False


def can_join_chat(config: CockpitConfig, user):
	"""Whether `user` may be in the department cockpit's chat (#2472): one of the cockpit's roles.
	Stricter than check_app_permission, which lets in everyone who can read Issues or Tasks."""
	if not user or user == "Guest":
		return False
	if user == "Administrator":
		return True
	if frappe.get_cached_value("User", user, "user_type") == "Website User":
		return False
	return bool(set(frappe.get_roles(user)) & set(config.roles))


def get_settings(config: CockpitConfig, read_permission: Optional[Callable[[], None]] = None):
	"""Return SPA configuration for the frontend."""
	if read_permission:
		read_permission()
	else:
		frappe.has_permission("Issue", "read", throw=True)

	if config.is_personal:
		return {}
	if config.is_team:
		return {"team": teams.require_active_team(), "teams": teams.available_teams()}

	department = _get_department(config)
	project = _get_project(config)
	project_names = _get_project_names(config, department)

	project_label = None
	if project:
		project_label = frappe.db.get_value("Project", project, "project_name") or project

	return {
		config.department_field: department,
		config.project_field: project,
		config.project_name_key: project_label,
		config.project_count_key: len(project_names),
	}


def get_timesheet_project_tasks(config: CockpitConfig, project=None):
	"""Return open Tasks for the configured timesheet/standard project."""
	frappe.has_permission("Task", "read", throw=True)
	department = _require_department(config)
	if config.is_team:
		# a team has no timesheet project yet; without this any project's Tasks could be listed
		return []
	project = project or _get_project(config)
	if not project:
		return []

	validate_project(config, project)

	filters = {
		"project": project,
		"status": ("not in", ["Cancelled", "Template", "Completed"]),
	}
	if department:
		filters["department"] = department

	return frappe.get_list(
		"Task",
		filters=filters,
		fields=["name", "subject"],
		order_by="modified desc",
		limit_page_length=200,
	)


def get_inbox(config: CockpitConfig, view="assigned", include_closed=0):
	"""Return department-scoped Issues for the current user: assigned | created."""
	frappe.has_permission("Issue", "read", throw=True)
	_require_department(config)

	view = (view or "assigned").lower()
	include_closed = frappe.utils.cint(include_closed)
	user = frappe.session.user
	filters = _status_filters(include_closed)
	or_filters = _issue_or_filters(config)
	if not or_filters:
		return []

	if view == "created":
		filters.append(["owner", "=", user])
		rows = frappe.get_list(
			"Issue",
			filters=filters,
			or_filters=or_filters,
			fields=LIST_FIELDS,
			order_by="modified desc",
			limit_page_length=200,
		)
	else:
		todos = frappe.get_all(
			"ToDo",
			filters={
				"reference_type": "Issue",
				"allocated_to": user,
				"status": ("not in", ("Cancelled", "Closed")),
			},
			fields=["reference_name"],
			order_by="modified desc",
			limit_page_length=500,
		)
		names = list({t.reference_name for t in todos if t.reference_name})
		if not names:
			return []
		filters.append(["name", "in", names])
		rows = frappe.get_list(
			"Issue",
			filters=filters,
			or_filters=or_filters,
			fields=LIST_FIELDS,
			order_by="modified desc",
			limit_page_length=200,
		)

	serialized = enrich_issue_rows_for_search(rows)
	_attach_converted_tasks(serialized)
	return serialized


def get_issues(config: CockpitConfig, include_closed=0):
	"""Return all department-scoped Issues (not limited to assigned/created)."""
	frappe.has_permission("Issue", "read", throw=True)
	_require_department(config)

	include_closed = frappe.utils.cint(include_closed)
	filters = _status_filters(include_closed)
	or_filters = _issue_or_filters(config)
	if not or_filters:
		return {"items": [], "truncated": False}

	rows = frappe.get_list(
		"Issue",
		filters=filters,
		or_filters=or_filters,
		fields=LIST_FIELDS,
		order_by="modified desc",
		limit_page_length=ISSUE_LIST_LIMIT + 1,
	)
	truncated = len(rows) > ISSUE_LIST_LIMIT
	rows = rows[:ISSUE_LIST_LIMIT]
	serialized = enrich_issue_rows_for_search(rows)
	_attach_converted_tasks(serialized)
	return {"items": serialized, "truncated": truncated}


def _attach_converted_tasks(rows):
	"""Attach converted_task name when a Task.issue link exists."""
	names = [r.get("name") for r in rows if r.get("name")]
	if not names:
		return
	linked = frappe.get_all(
		"Task",
		filters={"issue": ("in", names)},
		fields=["name", "issue"],
		order_by="creation asc",
	)
	by_issue = {}
	for row in linked:
		# Prefer the earliest Task if duplicates exist.
		by_issue.setdefault(row.issue, row.name)
	for row in rows:
		row["converted_task"] = by_issue.get(row.get("name"))


def _converted_task_for_issue(issue_name):
	if not issue_name:
		return None
	rows = frappe.get_all(
		"Task",
		filters={"issue": issue_name},
		pluck="name",
		order_by="creation asc",
		limit_page_length=1,
	)
	return rows[0] if rows else None


def _normalize_task_priority(priority):
	"""Map Issue Priority (Link or string) onto Task Select options."""
	if priority is None or priority == "":
		return None
	value = str(priority).strip()
	if value in TASK_PRIORITIES:
		return value
	lower = value.lower()
	for option in TASK_PRIORITIES:
		if option.lower() == lower:
			return option
	frappe.throw(
		_("Priority {0} is not valid for Task. Use one of: {1}.").format(
			value, ", ".join(TASK_PRIORITIES)
		)
	)


def _user_images(users):
	"""Return user_image for each user name, preserving order."""
	if not users:
		return []
	rows = frappe.get_all(
		"User",
		filters={"name": ("in", list(users))},
		fields=["name", "user_image"],
	)
	by_name = {r.name: r.user_image for r in rows}
	return [by_name.get(u) for u in users]


def _serialize_issue_detail(doc):
	"""Build SPA issue detail payload from an already-loaded Issue doc."""
	assignees = [a.get("owner") for a in get_assignments("Issue", doc.name)]
	return {
		"name": doc.name,
		"subject": doc.subject,
		"description": doc.description or "",
		"status": doc.status,
		"priority": doc.priority,
		"issue_type": doc.issue_type,
		"project": doc.project,
		"department": getattr(doc, "custom_department", None),
		"custom_team": doc.get("custom_team") or None,
		"owner": doc.owner,
		"owner_name": _user_label(doc.owner),
		"raised_by": doc.raised_by,
		"modified": doc.modified,
		"modified_by": doc.modified_by,
		"modified_by_name": _user_label(doc.modified_by),
		"creation": doc.creation,
		"opening_date": getattr(doc, "opening_date", None),
		"assignees": assignees,
		"assignee_names": [_user_label(u) for u in assignees],
		"assignee_images": _user_images(assignees),
		"converted_task": _converted_task_for_issue(doc.name),
		"desk_url": f"/app/issue/{doc.name}",
		# what Phriend captured, for the report section on the Issue page (#1901)
		"phriend": issue_report(doc),
		# the GitLab issues created from this Issue, each a GitLab Issue record
		"gitlab_issues": issue_gitlab_issues(doc.name),
	}


def _get_scoped_issue(config: CockpitConfig, name):
	"""Load an Issue the session user may read in this cockpit, or throw."""
	frappe.has_permission("Issue", "read", throw=True)
	_require_department(config)

	doc = frappe.get_doc("Issue", name)
	doc.check_permission("read")
	_ensure_issue_in_scope(config, doc)
	return doc


def get_issue(config: CockpitConfig, name):
	"""Return Issue detail if it belongs to department scope."""
	return _serialize_issue_detail(_get_scoped_issue(config, name))


def get_issue_chat(config: CockpitConfig, name):
	"""Chat state of an Issue in scope: channel, membership, unread count (#1614)."""
	return issue_chat.get_chat(_get_scoped_issue(config, name))


def ensure_issue_chat(config: CockpitConfig, name):
	"""Start or join the chat of an Issue in scope."""
	return issue_chat.ensure_chat(_get_scoped_issue(config, name))


def get_issue_chat_states(names):
	"""Chat state per Issue for list views (readable Issues with a chat only)."""
	return issue_chat.get_chat_states("Issue", names)



def get_form_options(config: CockpitConfig):
	"""Form options scoped to the configured department (all open projects when personal)."""
	frappe.has_permission("Issue", "read", throw=True)
	if config.is_personal or config.is_team:
		options = _base_form_options(project_filters={"status": "Open"})
		if config.is_team:
			# the people to assign to are the team mates
			options["shortlist_users"] = teams.team_users(teams.require_active_team())
		else:
			options["shortlist_users"] = _role_shortlist_users(config)
			# the teams the user may put a record into (#1955); in the Team Cockpit the record's
			# team is the cockpit's, so there is nothing to pick
			options["teams"] = teams.available_teams()
		options.update(_task_form_options())
		return options

	department = _require_department(config)

	options = _base_form_options()
	project_names = set(_get_project_names(config, department))
	standard_project = _get_project(config)
	if standard_project:
		project_names.add(standard_project)
	options["departments"] = [department]
	if project_names:
		options["projects"] = [p for p in options.get("projects", []) if p["name"] in project_names]
	options[config.department_field] = department
	options[config.project_field] = _get_project(config)
	options["shortlist_users"] = _role_shortlist_users(config)
	options.update(_task_form_options())
	options["teams"] = teams.available_teams()
	return options


def _task_form_options():
	"""Choices for the "New Task" dialog (#1752)."""
	return {
		"task_priorities": list(TASK_PRIORITIES),
		"task_types": frappe.get_all("Task Type", pluck="name", order_by="name asc", limit_page_length=0),
	}


def _role_shortlist_users(config: CockpitConfig, limit=50):
	"""Enabled System Users who hold any of the cockpit roles."""
	return role_shortlist_users(config.roles, limit=limit)


def role_shortlist_users(roles, limit=50):
	"""Enabled System Users who hold any of the given roles.

	Split out of `_role_shortlist_users` so a cockpit that works from a plain
	list of roles rather than a CockpitConfig can reuse it — the Sales cockpit
	offers lead owners this way (#1757).
	"""
	role_names = [r for r in (roles or ()) if r]
	if not role_names:
		return []

	user_names = set()
	for role in role_names:
		try:
			from frappe.utils.user import get_users_with_role

			user_names.update(get_users_with_role(role) or [])
		except ImportError:
			rows = frappe.get_all(
				"Has Role",
				filters={"role": role, "parenttype": "User"},
				pluck="parent",
			)
			user_names.update(rows or [])

	user_names.discard("Guest")
	if not user_names:
		return []

	users = frappe.get_all(
		"User",
		filters={
			"name": ("in", list(user_names)),
			"enabled": 1,
			"user_type": "System User",
		},
		fields=["name", "full_name", "user_image"],
		order_by="full_name asc",
		limit_page_length=limit,
	)
	return [
		{"name": u.name, "full_name": u.full_name or u.name, "user_image": u.user_image}
		for u in users
	]


def create_issue(
	config: CockpitConfig,
	subject,
	description=None,
	priority=None,
	issue_type=None,
	assign_to=None,
	project=None,
	department=None,
):
	"""Create a department-scoped Issue (personal: assigned to me unless told otherwise)."""
	frappe.has_permission("Issue", "create", throw=True)
	if config.is_personal:
		return _create_issue(
			subject=subject,
			description=description,
			priority=priority,
			issue_type=issue_type,
			assign_to=_parse_list(assign_to) or [frappe.session.user],
			project=project,
			department=department,
		)
	if config.is_team:
		return _create_issue(
			subject=subject,
			description=description,
			priority=priority,
			issue_type=issue_type,
			assign_to=assign_to,
			project=project,
			department=department,
			team=teams.require_active_team(),
		)

	configured_department = _require_department(config)

	if not project:
		project = _get_project(config)
	if not department:
		department = configured_department

	if project:
		validate_project(config, project)

	return _create_issue(
		subject=subject,
		description=description,
		priority=priority,
		issue_type=issue_type,
		assign_to=assign_to,
		project=project,
		department=department,
	)


def update_status(config: CockpitConfig, name, status):
	"""Update Issue status within department scope."""
	get_issue(config, name)
	return _update_status(name, status)


def set_assignees(config: CockpitConfig, name, users=None):
	"""Replace Issue assignees within department scope."""
	get_issue(config, name)
	return _set_assignees(name, users)


def update_issue(config: CockpitConfig, name, **fields):
	"""Update whitelisted Issue fields within department scope."""
	frappe.has_permission("Issue", "write", throw=True)
	get_issue(config, name)

	doc = frappe.get_doc("Issue", name)
	doc.check_permission("write")

	client_modified = fields.pop("modified", None)

	updates = {k: fields[k] for k in ISSUE_EDITABLE_FIELDS if k in fields}
	unknown = set(fields) - set(ISSUE_EDITABLE_FIELDS)
	if unknown:
		frappe.throw(_("Invalid Issue field(s): {0}").format(", ".join(sorted(unknown))))

	if "subject" in updates:
		subject = (updates["subject"] or "").strip()
		if not subject:
			frappe.throw(_("Subject is required"))
		updates["subject"] = subject

	if "project" in updates and updates["project"]:
		validate_project(config, updates["project"])

	if "custom_team" in updates:
		updates["custom_team"] = _validate_team_change(config, doc, updates["custom_team"])

	assert_fields_unlocked("Issue", doc.name, list(updates))

	for key, value in updates.items():
		doc.set(key, value)

	if client_modified:
		doc.modified = get_datetime(client_modified)

	doc.save()
	return get_issue(config, name)


def _task_dates(task):
	"""Plain days for the pages: the two fields are Date in ERPNext 15 and Datetime in 16."""
	return {
		field: getdate(task.get(field)) if task.get(field) else None for field in ("exp_start_date", "exp_end_date")
	}


def _serialize_task_row(row):
	assignees = _parse_assignees(row.get("_assign"))
	return {
		"name": row.get("name"),
		"subject": row.get("subject"),
		"description": row.get("description") or "",
		"status": row.get("status"),
		"priority": row.get("priority"),
		"project": row.get("project"),
		"department": row.get("department"),
		**_task_dates(row),
		"progress": row.get("progress") or 0,
		"color": row.get("color"),
		"depends_on_tasks": row.get("depends_on_tasks") or "",
		"modified": row.get("modified"),
		"assignees": assignees,
		"assignee_names": [_user_label(u) for u in assignees],
		"assignee_images": _user_images(assignees),
	}


def _task_scope_filters(config: CockpitConfig):
	"""The get_list filters for the Tasks of this cockpit, as (filters, or_filters).

	Returns None for a Personal Cockpit user without any Task, so callers can return early.
	"""
	department = _require_department(config)
	if config.is_personal:
		names = _personal_reference_names()["Task"]
		if not names:
			return None
		return [["name", "in", names]], None
	if config.is_team:
		return [], _team_or_filters(teams.require_active_team())
	return [["department", "=", department]], None


def get_tasks(config: CockpitConfig, include_completed=0):
	"""Return Tasks for the configured department."""
	frappe.has_permission("Task", "read", throw=True)
	include_completed = frappe.utils.cint(include_completed)
	scope = _task_scope_filters(config)
	if scope is None:
		return []
	filters, or_filters = scope
	if not include_completed:
		filters.append(["status", "not in", ["Cancelled", "Template", "Completed"]])

	rows = frappe.get_list(
		"Task",
		filters=filters,
		or_filters=or_filters,
		fields=TASK_LIST_FIELDS,
		order_by="exp_start_date asc, modified desc",
		limit_page_length=500,
	)
	return [_serialize_task_row(r) for r in rows]


def _get_scoped_task(config: CockpitConfig, name):
	"""Load a Task the session user may read in this cockpit, or throw."""
	frappe.has_permission("Task", "read", throw=True)
	department = _require_department(config)

	doc = frappe.get_doc("Task", name)
	doc.check_permission("read")
	if config.is_personal:
		if not _personal_in_scope("Task", doc):
			frappe.throw(_("This task is not assigned to you."))
	elif config.is_team:
		if not _in_team_scope(doc, teams.require_active_team()):
			frappe.throw(_("This task does not belong to your team."))
	elif doc.department != department:
		frappe.throw(_("This task is not in the {0} department.").format(config.label))
	return doc


def get_task(config: CockpitConfig, name):
	"""Return Task detail for the department cockpit."""
	return _serialize_task_detail(_get_scoped_task(config, name))


def get_task_chat(config: CockpitConfig, name):
	"""Chat state of a Task in scope: channel, membership, unread counts (#1779)."""
	return issue_chat.get_chat(_get_scoped_task(config, name))


def ensure_task_chat(config: CockpitConfig, name):
	"""Start or join the chat of a Task in scope."""
	return issue_chat.ensure_chat(_get_scoped_task(config, name))


def _serialize_task_detail(doc):
	"""Build SPA task detail payload from an already-loaded Task doc."""
	assignees = [a.get("owner") for a in get_assignments("Task", doc.name)]
	issue_name = doc.issue or None
	task_owner = doc.get("custom_task_owner") or None

	return {
		"name": doc.name,
		"subject": doc.subject,
		"description": doc.description or "",
		"status": doc.status,
		"priority": doc.priority,
		"project": doc.project,
		"department": doc.department,
		"custom_team": doc.get("custom_team") or None,
		"issue": issue_name,
		**_task_dates(doc),
		"progress": doc.progress or 0,
		"color": doc.color,
		"depends_on_tasks": doc.depends_on_tasks or "",
		"dependencies": _task_dependencies(doc),
		"custom_task_owner": task_owner,
		"custom_task_owner_name": _user_label(task_owner),
		"owner": doc.owner,
		"owner_name": _user_label(doc.owner),
		"modified": doc.modified,
		"modified_by": doc.modified_by,
		"modified_by_name": _user_label(doc.modified_by),
		"assignees": assignees,
		"assignee_names": [_user_label(u) for u in assignees],
		"assignee_images": _user_images(assignees),
		"desk_url": f"/app/task/{doc.name}",
	}


DEPENDENCY_FIELDS = ["name", "subject", "department", "status", "exp_start_date", "exp_end_date", "color"]


def _task_dependencies(doc):
	"""The predecessors of a Task (its Depends On rows) for the side panel (#2000).

	Subject, department and dates only of Tasks the session user may read; any other predecessor
	shows up with its name and `readable` False, so it can still be removed.
	"""
	names = [row.task for row in doc.get("depends_on") or [] if row.task]
	if not names:
		return []
	readable = {
		row.name: row
		for row in frappe.get_list(
			"Task", filters=[["name", "in", names]], fields=DEPENDENCY_FIELDS, limit_page_length=0
		)
	}
	return [
		{**readable[name], **_task_dates(readable[name]), "readable": True} if name in readable else {"name": name, "readable": False}
		for name in names
	]


def _department_checklist_references(config: CockpitConfig, department):
	"""Return parent Issue and Task names defining this cockpit's Checklist scope."""
	if config.is_personal:
		names = _personal_reference_names()
		return names["Issue"], names["Task"]
	if config.is_team:
		or_filters = _team_or_filters(teams.require_active_team())
		return tuple(
			frappe.get_list(doctype, or_filters=or_filters, pluck="name", limit_page_length=500)
			for doctype in ("Issue", "Task")
		)

	department = _require_department(config)

	issue_names = []
	or_filters = _issue_or_filters(config, department)
	if or_filters:
		issue_names = frappe.get_list(
			"Issue",
			or_filters=or_filters,
			pluck="name",
			limit_page_length=500,
		)

	task_names = frappe.get_list(
		"Task",
		filters={"department": department},
		pluck="name",
		limit_page_length=500,
	)
	return issue_names, task_names


def _department_checklist_rows(config, fields, filters=None, limit=10000):
	department = _require_department(config)
	issue_names, task_names = _department_checklist_references(config, department)
	filters = filters or {}
	merged = {}

	for document, names in (("Issue", issue_names), ("Task", task_names)):
		if not names:
			continue
		for row in frappe.get_list(
			"Checklist",
			filters={**filters, "document": document, "reference_record": ("in", names)},
			fields=fields,
			order_by="modified desc",
			limit_page_length=limit,
		):
			merged[row.name] = row

	if config.is_personal:
		todo_names = _personal_todo_names()
		if todo_names:
			for row in frappe.get_list(
				"Checklist",
				filters={**filters, "document": "ToDo", "reference_record": ("in", todo_names)},
				fields=fields,
				order_by="modified desc",
				limit_page_length=limit,
			):
				merged[row.name] = row
		# Checklists I own count as mine, wherever they are attached.
		for row in frappe.get_list(
			"Checklist",
			filters={**filters, "checklist_owner": frappe.session.user},
			fields=fields,
			order_by="modified desc",
			limit_page_length=limit,
		):
			merged[row.name] = row
	return list(merged.values())


def get_checklists(config: CockpitConfig, include_completed=0):
	"""Return Checklists linked to Issues/Tasks in this department scope."""
	frappe.has_permission("Checklist", "read", throw=True)
	include_completed = frappe.utils.cint(include_completed)

	from phamos.api.checklist_inbox import _item_counts_map, _item_search_map, _serialize_row

	filters_base = {}
	if not include_completed:
		filters_base["status"] = ("!=", "Completed")

	fields = [
		"name",
		"status",
		"completion_percentage",
		"document",
		"reference_record",
		"checklist_owner",
		"creation",
		"modified",
		"owner",
	]
	if frappe.get_meta("Checklist").has_field("title"):
		fields.insert(1, "title")
	rows = _department_checklist_rows(config, fields, filters_base, limit=CHECKLIST_LIST_LIMIT)
	ordered = sorted(rows, key=lambda r: r.modified or "", reverse=True)[:CHECKLIST_LIST_LIMIT]
	counts = _item_counts_map([r.name for r in ordered])
	item_search = _item_search_map([r.name for r in ordered])
	owners = list(dict.fromkeys(r.checklist_owner for r in ordered if r.checklist_owner))
	owner_images = dict(zip(owners, _user_images(owners)))
	result = []
	for row in ordered:
		serialized = _serialize_row(row, counts, item_search)
		serialized["checklist_owner_name"] = _user_label(row.checklist_owner) if row.checklist_owner else None
		serialized["checklist_owner_image"] = owner_images.get(row.checklist_owner)
		result.append(serialized)
	return {"items": result, "truncated": len(rows) > CHECKLIST_LIST_LIMIT}


def _window_metric(rows, start, end):
	created = [r for r in rows if start <= get_datetime(r.creation) < end]
	completed = [
		r for r in rows
		if r.completed_on and start <= get_datetime(r.completed_on) < end
	]
	durations = [
		(get_datetime(r.completed_on) - get_datetime(r.creation)).total_seconds() / 86400
		for r in completed
	]
	return {
		"created": len(created),
		"completed": len(completed),
		"completion_rate": round(len(completed) * 100 / len(created), 1) if created else 0,
		"median_days": round(median(durations), 1) if durations else None,
	}


def _open_at(rows, point):
	return sum(
		1
		for r in rows
		if get_datetime(r.creation) <= point
		and not (r.status == "Completed" and not r.completed_on)
		and (not r.completed_on or get_datetime(r.completed_on) > point)
	)


def get_checklist_dashboard(config: CockpitConfig):
	"""Return truthful HR-scoped Checklist dashboard metrics and chart series."""
	frappe.has_permission("Checklist", "read", throw=True)
	meta = frappe.get_meta("Checklist")
	fields = [
		"name", "status", "completion_percentage", "checklist_owner",
		"creation", "modified", "completed_on", "document", "reference_record",
	]
	if not meta.has_field("completed_on"):
		fields.remove("completed_on")

	rows = _department_checklist_rows(config, fields)
	for row in rows:
		if "completed_on" not in row:
			row.completed_on = None

	now = now_datetime()
	current_start = now - timedelta(days=90)
	previous_start = current_start - timedelta(days=90)
	year_end = now - timedelta(days=365)
	year_start = current_start - timedelta(days=365)

	current = _window_metric(rows, current_start, now)
	previous = _window_metric(rows, previous_start, current_start)
	year_ago = _window_metric(rows, year_start, year_end)
	current["open"] = _open_at(rows, now)
	previous["open"] = _open_at(rows, current_start)
	year_ago["open"] = _open_at(rows, year_end)

	months = []
	cursor = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
	for offset in range(11, -1, -1):
		year = cursor.year
		month = cursor.month - offset
		while month <= 0:
			year -= 1
			month += 12
		start = cursor.replace(year=year, month=month, day=1)
		if month == 12:
			end = start.replace(year=year + 1, month=1)
		else:
			end = start.replace(month=month + 1)
		metric = _window_metric(rows, start, end)
		months.append({"label": start.strftime("%b"), **metric})

	open_rows = [r for r in rows if r.status != "Completed"]
	owners = {}
	for row in open_rows:
		owner = row.checklist_owner or _("Unassigned")
		owners[owner] = owners.get(owner, 0) + 1

	age_buckets = [
		{"label": "0–7 days", "min": 0, "max": 7},
		{"label": "8–14 days", "min": 8, "max": 14},
		{"label": "15–30 days", "min": 15, "max": 30},
		{"label": "31–90 days", "min": 31, "max": 90},
		{"label": "90+ days", "min": 91, "max": None},
	]
	for bucket in age_buckets:
		bucket["value"] = sum(
			1 for row in open_rows
			if bucket["min"] <= (now - get_datetime(row.creation)).days
			and (bucket["max"] is None or (now - get_datetime(row.creation)).days <= bucket["max"])
		)
		bucket.pop("min")
		bucket.pop("max")

	return {
		"windows": {"current": current, "previous": previous, "year_ago": year_ago},
		"monthly": months,
		"status": [
			{"label": status, "value": sum(1 for r in open_rows if r.status == status)}
			for status in ("Not Started", "In Progress")
		],
		"owners": [
			{"label": _user_label(owner) if owner != _("Unassigned") else owner, "value": count}
			for owner, count in sorted(owners.items(), key=lambda item: item[1], reverse=True)[:8]
		],
		"aging": age_buckets,
		"generated_at": now,
	}


def create_checklist(
	config: CockpitConfig,
	document,
	reference_record,
	name=None,
	items=None,
	checklist_owner=None,
	checklist_template=None,
):
	"""Create a Checklist only when its parent belongs to this department cockpit."""
	department = _require_department(config)
	issue_names, task_names = _department_checklist_references(config, department)
	allowed = {"Issue": set(issue_names), "Task": set(task_names)}
	if config.is_personal:
		allowed["ToDo"] = set(_personal_todo_names())
	if document not in allowed or reference_record not in allowed[document]:
		if config.is_personal:
			frappe.throw(_("Select one of your Issues or Tasks."))
		if config.is_team:
			frappe.throw(_("Select an Issue or Task of your team."))
		frappe.throw(_("Select an Issue or Task in the {0} department.").format(config.label))

	from phamos.api.checklist_inbox import create_spa_checklist

	return create_spa_checklist(
		document=document,
		reference_record=reference_record,
		name=name,
		items=items,
		checklist_owner=checklist_owner,
		checklist_template=checklist_template,
	)


def checklist_reference_query(config, doctype, txt, searchfield, start, page_len, filters):
	"""Link search restricted to Issues and Tasks belonging to this cockpit."""
	department = _require_department(config)
	issue_names, task_names = _department_checklist_references(config, department)
	allowed = {"Issue": issue_names, "Task": task_names}
	if config.is_personal and doctype == "ToDo":
		return _todo_reference_query(txt, start, page_len)
	if doctype not in allowed or not allowed[doctype]:
		return []

	title_field = "subject"
	return frappe.get_list(
		doctype,
		filters={"name": ("in", allowed[doctype])},
		or_filters=[
			["name", "like", f"%{txt}%"],
			[title_field, "like", f"%{txt}%"],
		],
		fields=["name", title_field],
		order_by=f"{title_field} asc",
		limit_start=frappe.utils.cint(start),
		limit_page_length=frappe.utils.cint(page_len),
		as_list=True,
	)


def _todo_reference_query(txt, start, page_len):
	"""Search my open ToDos by their text, for the "New checklist" dialog."""
	from phamos.api.personal_todos import _summary

	rows = frappe.get_list(
		"ToDo",
		filters={"allocated_to": frappe.session.user, "status": "Open", "description": ("like", f"%{txt}%")},
		fields=["name", "description"],
		order_by="modified desc",
		limit_start=frappe.utils.cint(start),
		limit_page_length=frappe.utils.cint(page_len),
	)
	return [[row.name, _summary(row.description)] for row in rows]


def update_task_status(config: CockpitConfig, name, status):
	"""Update Task status (Kanban drag)."""
	frappe.has_permission("Task", "write", throw=True)
	status = (status or "").strip()
	if status not in TASK_KANBAN_STATUSES:
		frappe.throw(_("Invalid status: {0}").format(status))

	get_task(config, name)
	doc = frappe.get_doc("Task", name)
	doc.status = status
	doc.save()
	return get_task(config, name)


def update_task_dates(config: CockpitConfig, name, exp_start_date=None, exp_end_date=None):
	"""Update Task expected dates (Gantt drag)."""
	frappe.has_permission("Task", "write", throw=True)
	get_task(config, name)

	doc = frappe.get_doc("Task", name)
	if exp_start_date:
		doc.exp_start_date = exp_start_date
	if exp_end_date:
		doc.exp_end_date = exp_end_date
	doc.save()
	return get_task(config, name)


def create_task(
	config: CockpitConfig,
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
	"""Create a Task in the configured department from the "New Task" dialog (#1752).

	Subject, both expected dates, the estimate (hours, > 0), the Task Owner and the
	priority are required here even where the site keeps them optional: the cockpits
	need dates to plan, and production makes the dates and estimate mandatory anyway.
	The Task Owner is also assigned; after that, owner and assignment are independent.
	"""
	frappe.has_permission("Task", "create", throw=True)
	configured_department = _require_department(config)

	subject = (subject or "").strip()
	if not subject:
		frappe.throw(_("Subject is required"))

	if not exp_start_date or not exp_end_date:
		frappe.throw(_("Expected start and end dates are required"))
	if getdate(exp_end_date) < getdate(exp_start_date):
		frappe.throw(_("Expected end date cannot be before start date"))

	expected_time = frappe.utils.flt(expected_time)
	if expected_time <= 0:
		frappe.throw(_("Estimated time must be more than 0 hours"))

	task_owner = _validate_task_owner(custom_task_owner)
	if not task_owner:
		frappe.throw(_("Task Owner is required"))

	priority = _normalize_task_priority(priority)
	if not priority:
		frappe.throw(_("Priority is required"))

	task_type = (task_type or "").strip() or None
	if task_type and not frappe.db.exists("Task Type", task_type):
		frappe.throw(_("Task Type {0} does not exist").format(task_type))

	if config.is_personal or config.is_team:
		department = department or _project_department(project)
	else:
		if not department:
			department = configured_department
		if department != configured_department:
			frappe.throw(
				_("Task department must match {0} department in Cockpit Settings.").format(config.label)
			)

	if not project:
		project = _get_project(config)
	if project:
		validate_project(config, project)

	doc = frappe.get_doc(
		{
			"doctype": "Task",
			"subject": subject,
			"status": "Open",
			"department": department,
			"project": project,
			"priority": priority,
			"exp_start_date": exp_start_date,
			"exp_end_date": exp_end_date,
			"expected_time": expected_time,
			"custom_task_owner": task_owner,
			"type": task_type,
		}
	)
	if config.is_team:
		doc.custom_team = teams.require_active_team()
	if description:
		doc.description = description
	doc.insert()
	add_assignment(
		{
			"doctype": "Task",
			"name": doc.name,
			"assign_to": [task_owner],
			"description": subject,
		}
	)
	return get_task(config, doc.name)


def _reparent_issue_checklists(issue_name, task_name):
	"""Move Checklists linked to the Issue onto the new Task."""
	checklist_names = frappe.get_all(
		"Checklist",
		filters={"document": "Issue", "reference_record": issue_name},
		pluck="name",
	)
	for checklist_name in checklist_names:
		if not frappe.has_permission("Checklist", "write", doc=checklist_name):
			frappe.throw(
				_("Cannot move Checklist {0}: write permission required.").format(checklist_name)
			)
		checklist = frappe.get_doc("Checklist", checklist_name)
		checklist.document = "Task"
		checklist.reference_record = task_name
		checklist.save()


def create_task_from_issue(
	config: CockpitConfig,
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
	"""Hand off an Issue to a Task: create Task, reparent checklists, close Issue."""
	frappe.has_permission("Task", "create", throw=True)
	frappe.has_permission("Issue", "write", throw=True)
	configured_department = _require_department(config)

	issue_name = (issue_name or "").strip()
	if not issue_name:
		frappe.throw(_("Issue is required"))

	issue_detail = get_issue(config, issue_name)
	existing = _converted_task_for_issue(issue_name)
	if existing:
		frappe.throw(_("This Issue was already converted to Task {0}.").format(existing))

	exp_start_date = (exp_start_date or "").strip()
	exp_end_date = (exp_end_date or "").strip()
	if not exp_start_date or not exp_end_date:
		frappe.throw(_("Expected start and end dates are required"))
	if exp_end_date < exp_start_date:
		frappe.throw(_("Expected end date cannot be before start date"))

	assignee_list = _parse_list(assignees)
	if not assignee_list:
		frappe.throw(_("At least one assignee is required"))

	# Validate predecessors before insert (department-scoped).
	predecessor_names = []
	seen_predecessors = set()
	for name in _parse_list(depends_on):
		name = (name or "").strip()
		if not name or name in seen_predecessors:
			continue
		get_task(config, name)
		predecessor_names.append(name)
		seen_predecessors.add(name)

	subject = (subject if subject is not None else issue_detail.get("subject") or "").strip()
	if not subject:
		frappe.throw(_("Subject is required"))

	if description is None:
		description = issue_detail.get("description") or ""

	raw_priority = issue_detail.get("priority") if priority is None else priority
	priority = _normalize_task_priority(raw_priority)

	if project is None:
		project = issue_detail.get("project")
	if project:
		validate_project(config, project)
	else:
		project = _get_project(config)

	# Task.department is stock; Issue may only be in scope via project.
	if config.is_personal or config.is_team:
		department = _project_department(project)
	else:
		department = configured_department

	doc = frappe.get_doc(
		{
			"doctype": "Task",
			"subject": subject,
			"status": "Open",
			"department": department,
			"project": project,
			"issue": issue_name,
			"exp_start_date": exp_start_date,
			"exp_end_date": exp_end_date,
		}
	)
	if config.is_team:
		# the Issue was in this team's scope, maybe only through its project; the Task names the team
		doc.custom_team = teams.require_active_team()
	if description:
		doc.description = description
	if priority:
		doc.priority = priority
	for pred in predecessor_names:
		doc.append("depends_on", {"task": pred})
	doc.insert()

	# Re-check after insert to reduce duplicate converts under concurrency.
	existing = frappe.get_all(
		"Task",
		filters={"issue": issue_name, "name": ("!=", doc.name)},
		pluck="name",
		order_by="creation asc",
		limit_page_length=1,
	)
	if existing:
		frappe.throw(_("This Issue was already converted to Task {0}.").format(existing[0]))

	set_task_assignees(config, doc.name, users=assignee_list)
	_reparent_issue_checklists(issue_name, doc.name)

	issue_doc = frappe.get_doc("Issue", issue_name)
	issue_doc.check_permission("write")
	issue_doc.status = "Closed"
	issue_doc.save()
	issue_doc.add_comment(
		"Info",
		_("Converted to Task {0}").format(frappe.utils.get_link_to_form("Task", doc.name)),
	)

	return {
		"task": get_task(config, doc.name),
		"issue": get_issue(config, issue_name),
	}


def update_task(config: CockpitConfig, name, **fields):
	"""Update whitelisted Task fields within department scope."""
	frappe.has_permission("Task", "write", throw=True)
	get_task(config, name)

	doc = frappe.get_doc("Task", name)
	doc.check_permission("write")

	client_modified = fields.pop("modified", None)

	updates = {k: fields[k] for k in TASK_EDITABLE_FIELDS if k in fields}
	unknown = set(fields) - set(TASK_EDITABLE_FIELDS)
	if unknown:
		frappe.throw(_("Invalid Task field(s): {0}").format(", ".join(sorted(unknown))))

	if "subject" in updates:
		subject = (updates["subject"] or "").strip()
		if not subject:
			frappe.throw(_("Subject is required"))
		updates["subject"] = subject

	if "status" in updates:
		status = (updates["status"] or "").strip()
		if status not in TASK_KANBAN_STATUSES:
			frappe.throw(_("Invalid status: {0}").format(status))
		updates["status"] = status

	if "project" in updates and updates["project"]:
		validate_project(config, updates["project"])

	if "custom_task_owner" in updates:
		updates["custom_task_owner"] = _validate_task_owner(updates["custom_task_owner"])

	if "custom_team" in updates:
		updates["custom_team"] = _validate_team_change(config, doc, updates["custom_team"])

	if "progress" in updates and updates["progress"] is not None:
		updates["progress"] = frappe.utils.flt(updates["progress"])

	assert_fields_unlocked("Task", doc.name, list(updates))

	for key, value in updates.items():
		doc.set(key, value)

	if client_modified:
		doc.modified = get_datetime(client_modified)

	doc.save()
	return get_task(config, name)


def _validate_team_change(config: CockpitConfig, doc, team):
	"""Return the team to store on an Issue or Task, or None to clear it (#1955).

	A member puts a record into their own team, or takes it out of their own team. A record of
	another team stays where it is. General Management and System Manager may set any team.
	In the Team Cockpit the record belongs to the cockpit's team, so its team is not changed there.
	"""
	team = (team or "").strip() or None
	if team == (doc.get("custom_team") or None):
		return team
	if config.is_team:
		frappe.throw(_("The team is changed outside the Team Cockpit."))
	allowed = set(teams.available_teams())
	current = doc.get("custom_team")
	if (team and team not in allowed) or (current and current not in allowed):
		frappe.throw(_("You can only move records into or out of your own team."), frappe.PermissionError)
	return team


def _validate_task_owner(user):
	"""Return the Task Owner to store: an enabled System User, or None to clear it (#1751).

	Guest and website users are enabled too, but can't own work in the cockpits.
	"""
	user = (user or "").strip()
	if not user:
		return None
	row = frappe.db.get_value("User", user, ["enabled", "user_type"], as_dict=True)
	if not row or not row.enabled or row.user_type != "System User":
		frappe.throw(_("Task Owner must be an active user"))
	return user


def set_task_assignees(config: CockpitConfig, name, users=None):
	"""Replace Task assignees within department scope."""
	frappe.has_permission("Task", "write", throw=True)
	task = get_task(config, name)

	doc = frappe.get_doc("Task", name)
	doc.check_permission("write")

	desired = set(_parse_list(users))
	current = {a.get("owner") for a in get_assignments("Task", name)}

	for user in current - desired:
		remove_assignment("Task", name, user)

	to_add = list(desired - current)
	if to_add:
		add_assignment(
			{
				"doctype": "Task",
				"name": name,
				"assign_to": to_add,
				"description": doc.subject or task.get("subject"),
			}
		)

	if config.is_personal:
		# The caller may just have removed themself; the entry gate already ran.
		return _serialize_task_detail(frappe.get_doc("Task", name))
	return get_task(config, name)


def add_task_dependency(config: CockpitConfig, name, depends_on):
	"""Add a predecessor dependency to a Task (Gantt link mode)."""
	frappe.has_permission("Task", "write", throw=True)
	get_task(config, name)
	get_task(config, depends_on)

	if name == depends_on:
		frappe.throw(_("A task cannot depend on itself."))

	doc = frappe.get_doc("Task", name)
	existing = {row.task for row in doc.depends_on if row.task}
	if depends_on in existing:
		return get_task(config, name)

	doc.append("depends_on", {"task": depends_on})
	doc.save()
	return get_task(config, name)


def remove_task_dependency(config: CockpitConfig, name, depends_on):
	"""Remove a predecessor from a Task's Depends On table (#2000).

	Only the Task itself must be in this cockpit and writable: the predecessor is just a
	reference, so a link to a Task out of scope can still be removed. Removing a predecessor
	that isn't there changes nothing.
	"""
	doc = _get_scoped_task(config, name)
	doc.check_permission("write")
	kept = [row for row in doc.depends_on if row.task != depends_on]
	if len(kept) != len(doc.depends_on):
		doc.set("depends_on", kept)
		doc.save()
	return get_task(config, name)


DEPENDENCY_SEARCH_LIMIT = 20


def search_dependency_candidates(config: CockpitConfig, name, txt=""):
	"""Tasks of this cockpit that `name` could depend on, for the side panel's search (#2000).

	Leaves out the Task itself, its current predecessors and cancelled or template Tasks.
	Matches `txt` against the subject and the name.

	Returns:
		list[dict]: up to DEPENDENCY_SEARCH_LIMIT rows with DEPENDENCY_FIELDS, latest end first.
	"""
	doc = _get_scoped_task(config, name)
	scope = _task_scope_filters(config)
	if scope is None:
		return []
	filters, or_filters = scope
	exclude = [name, *(row.task for row in doc.depends_on if row.task)]
	filters = [
		*filters,
		["name", "not in", exclude],
		["status", "not in", ["Cancelled", "Template"]],
	]
	txt = (txt or "").strip()
	if txt:
		# A team scope already uses or_filters; the name search then stays out.
		if or_filters:
			filters.append(["subject", "like", f"%{txt}%"])
		else:
			or_filters = [["subject", "like", f"%{txt}%"], ["name", "like", f"%{txt}%"]]
	rows = frappe.get_list(
		"Task",
		filters=filters,
		or_filters=or_filters,
		fields=DEPENDENCY_FIELDS,
		order_by="exp_end_date desc, modified desc",
		limit_page_length=DEPENDENCY_SEARCH_LIMIT,
	)
	return [{**row, **_task_dates(row)} for row in rows]
