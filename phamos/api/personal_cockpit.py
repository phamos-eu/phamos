# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Personal Cockpit API — the Issues, Tasks and Checklists assigned to the session user.

Same endpoints as the department cockpits, so the shared spa_shared views work
unchanged; the personal scope lives in department_cockpit (scope="personal").
"""

import frappe

from phamos.access import only_for_desk_users
from phamos.api import department_cockpit as dc
from phamos.api import personal_todos
from phamos.api import personal_todo_dashboard
from phamos.api import personal_todo_matrix
from phamos.api import personal_focus
from phamos.api import personal_challenges
from phamos.api import personal_day_plan
from phamos.api import personal_checkin
from phamos.api import personal_contracts
from phamos.api import personal_ideas
from phamos.api import personal_leave
from phamos.api import personal_receipts
from phamos.api import personal_timer
from phamos.api import personal_timeline
from phamos.api import personal_work_dashboard

CONFIG = dc.CockpitConfig(
	label="Personal Cockpit",
	department_field="",
	project_field="",
	roles=("Employee",),  # assignee shortlist only, not a permission gate
	settings_method_name="get_personal_settings",
	scope="personal",
)


def check_app_permission():
	"""Show the Personal Cockpit on the Apps screen for every System User."""
	return dc.check_app_permission(CONFIG)


def can_open_chat(user):
	"""Whether `user` may use the Personal Cockpit's chat (#2473): every System User, as for the
	cockpit itself. Website Users (customers) never."""
	if not user or user == "Guest":
		return False
	return frappe.get_cached_value("User", user, "user_type") == "System User"


@frappe.whitelist()
def get_personal_settings():
	"""Return the Personal Cockpit configuration for the frontend (nothing to configure yet)."""
	return dc.get_settings(CONFIG)


@frappe.whitelist()
def has_chat():
	"""Whether the sidebar shows Chat (#2473): a channel is linked in Cockpit Settings and the user
	may use it. Apart from get_personal_settings, which needs Issue read."""
	from phamos.cockpits import cockpit_chat

	return can_open_chat(frappe.session.user) and bool(cockpit_chat.linked_channel("personal", throw=False))


@frappe.whitelist()
def get_timesheet_project_tasks(project=None):
	"""Return open Tasks of a project (timesheet start-modal dropdown)."""
	return dc.get_timesheet_project_tasks(CONFIG, project=project)


@frappe.whitelist()
def get_inbox(view="assigned", include_closed=0):
	"""Return my Issues: assigned | created (assigned only, intersected)."""
	return dc.get_inbox(CONFIG, view=view, include_closed=include_closed)


@frappe.whitelist()
def get_issues(include_closed=0):
	"""Return the Issues assigned to me."""
	return dc.get_issues(CONFIG, include_closed=include_closed)


@frappe.whitelist()
def get_issue(name):
	"""Return Issue detail if it is assigned to me or created by me."""
	return dc.get_issue(CONFIG, name)


@frappe.whitelist()
def get_form_options():
	"""Form options: all departments, open projects, Employee shortlist."""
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
	"""Create an Issue, assigned to me unless assignees are given."""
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
	"""Update the status of one of my Issues."""
	return dc.update_status(CONFIG, name, status)


@frappe.whitelist(methods=["POST"])
def set_assignees(name, users=None):
	"""Replace the assignees of one of my Issues."""
	return dc.set_assignees(CONFIG, name, users=users)


@frappe.whitelist()
def get_issue_chat(name):
	"""Return the Raven chat state of one of my Issues."""
	return dc.get_issue_chat(CONFIG, name)


@frappe.whitelist(methods=["POST"])
def ensure_issue_chat(name):
	"""Start or join the Raven chat of an Issue of one of my Issues."""
	return dc.ensure_issue_chat(CONFIG, name)


@frappe.whitelist()
def get_issue_chat_states(names):
	"""Return the chat state per Issue for list views."""
	return dc.get_issue_chat_states(names)


@frappe.whitelist()
def get_task_chat(name):
	"""Return the Raven chat state of one of my Tasks."""
	return dc.get_task_chat(CONFIG, name)


@frappe.whitelist(methods=["POST"])
def ensure_task_chat(name):
	"""Start or join the Raven chat of one of my Tasks."""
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
	"""Autosave whitelisted fields of one of my Issues."""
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
	"""Return the Tasks assigned to me."""
	return dc.get_tasks(CONFIG, include_completed=include_completed)


@frappe.whitelist()
def get_checklists(include_completed=0):
	"""Return Checklists I own or that are linked to my Issues/Tasks."""
	return dc.get_checklists(CONFIG, include_completed=include_completed)


@frappe.whitelist()
def get_checklist_dashboard():
	"""Return dashboard metrics for my Checklists."""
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
	"""Create a Checklist on one of my Issues or Tasks."""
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
	"""Search my Issues/Tasks as Checklist parents."""
	return dc.checklist_reference_query(CONFIG, doctype, txt, searchfield, start, page_len, filters)


@frappe.whitelist()
def get_task(name):
	"""Return Task detail if it is assigned to me or created by me."""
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
	"""Autosave whitelisted fields of one of my Tasks."""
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
	"""Replace the assignees of one of my Tasks."""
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
	"""Create a Task assigned to its Task Owner (department taken from the project)."""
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
	"""Convert one of my Issues into a Task."""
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


# ToDos (phamos/phamos#1541) — logic in phamos.api.personal_todos.


@frappe.whitelist()
def get_my_todos(include_closed=0):
	"""Return my ToDos sorted by due date, then priority (High first)."""
	return personal_todos.get_my_todos(include_closed=include_closed)


@frappe.whitelist()
def get_todo(name):
	"""Return one of my ToDos."""
	return personal_todos.get_todo(name)


@frappe.whitelist()
def get_todo_reference_types():
	"""Reference types offered when creating a ToDo."""
	return personal_todos.get_reference_types()


@frappe.whitelist(methods=["POST"])
def create_todo(description, date=None, priority=None, reference_type=None, reference_name=None):
	"""Create a ToDo for me, optionally referencing a record."""
	return personal_todos.create_todo(
		description,
		date=date,
		priority=priority,
		reference_type=reference_type,
		reference_name=reference_name,
	)


@frappe.whitelist(methods=["POST"])
def update_todo(
	name, description=None, date=None, priority=None, modified=None, important=None, estimate_minutes=None
):
	"""Update description, due date, priority, importance or estimate of one of my ToDos."""
	return personal_todos.update_todo(
		name,
		description=description,
		date=date,
		priority=priority,
		modified=modified,
		important=important,
		estimate_minutes=estimate_minutes,
	)


@frappe.whitelist(methods=["POST"])
def close_todo(name):
	"""Mark one of my ToDos as done."""
	return personal_todos.set_status(name, "Closed")


@frappe.whitelist(methods=["POST"])
def reopen_todo(name):
	"""Reopen one of my closed ToDos."""
	return personal_todos.set_status(name, "Open")


# ToDo dashboard and decisions (phamos/phamos#1553).


@frappe.whitelist()
def get_todo_dashboard(period=30):
	"""Open vs closed ratio, backlog flow, lead time, age and stale ToDos for the session user."""
	return personal_todo_dashboard.get_todo_dashboard(period=period)


@frappe.whitelist(methods=["POST"])
def decide_todo(name, action, date=None, reason=None):
	"""Decide on one of my ToDos: today, later this week, a chosen date, or drop (with a reason)."""
	return personal_todos.decide_todo(name, action, date=date, reason=reason)


# Eisenhower matrix (phamos/phamos#1555) — logic in phamos.api.personal_todo_matrix.


@frappe.whitelist()
def get_todo_matrix(scope="week"):
	"""Return my open ToDos sorted into the four Eisenhower quadrants."""
	return personal_todo_matrix.get_matrix(scope=scope)


@frappe.whitelist(methods=["POST"])
def set_todo_quadrant(name, quadrant, date=None, payoff_note=None):
	"""Move one of my ToDos into a quadrant (sets the important flag and, if needed, the date)."""
	return personal_todo_matrix.set_quadrant(name, quadrant, date=date, payoff_note=payoff_note)


# Focus mode (phamos/phamos#1556) — logic in phamos.api.personal_focus.


@frappe.whitelist()
def get_active_focus():
	"""My running focus session, or None."""
	return personal_focus.get_active_focus()


@frappe.whitelist()
def get_focus_options():
	return personal_focus.get_focus_options()


@frappe.whitelist()
def get_focus_session(name):
	return personal_focus.get_focus_session(name)


@frappe.whitelist()
def get_focus_history(limit=10):
	return personal_focus.get_focus_history(limit=limit)


@frappe.whitelist(methods=["POST"])
def start_focus(todos, minutes=25):
	"""Lock in 1–5 of my open ToDos for `minutes` (0 = stopwatch)."""
	return personal_focus.start_focus(todos, minutes=minutes)


@frappe.whitelist(methods=["POST"])
def focus_switch(todo):
	return personal_focus.focus_switch(todo)


@frappe.whitelist(methods=["POST"])
def focus_mark_done(todo):
	return personal_focus.focus_mark_done(todo)


@frappe.whitelist(methods=["POST"])
def focus_park(todo, resume_note=None):
	return personal_focus.focus_park(todo, resume_note=resume_note)


@frappe.whitelist(methods=["POST"])
def end_focus(outcome="Broke out", reason=None, resume_note=None):
	"""End my focus session. Always allowed."""
	return personal_focus.end_focus(outcome=outcome, reason=reason, resume_note=resume_note)


# ToDo challenges (phamos/phamos#1557) — logic in phamos.api.personal_challenges.


@frappe.whitelist()
def get_challenges():
	"""My running challenges with today's progress, and the latest finished ones."""
	return personal_challenges.get_challenges()


@frappe.whitelist()
def suggest_challenge(kind="Closes per day"):
	"""A target from my own history (median closes per working day × 1.2)."""
	return personal_challenges.suggest_challenge(kind=kind)


@frappe.whitelist(methods=["POST"])
def create_challenge(
	kind, target_per_day=None, working_days=10, start_date=None, title=None, target_planned=None, target_spontaneous=None
):
	return personal_challenges.create_challenge(
		kind,
		target_per_day,
		working_days=working_days,
		start_date=start_date,
		title=title,
		target_planned=target_planned,
		target_spontaneous=target_spontaneous,
	)


@frappe.whitelist(methods=["POST"])
def end_challenge(name):
	return personal_challenges.end_challenge(name)


# My Day (phamos/phamos#1559) — logic in phamos.api.personal_day_plan.


@frappe.whitelist()
def get_day_plan(date=None):
	"""My plan for a day (today by default) with candidates, capacity and calibration."""
	return personal_day_plan.get_day_plan(date=date)


@frappe.whitelist()
def get_day_state():
	return personal_day_plan.get_day_state()


@frappe.whitelist(methods=["POST"])
def add_to_day(todo, date=None):
	return personal_day_plan.add_to_day(todo, date=date)


@frappe.whitelist(methods=["POST"])
def remove_from_day(todo, date=None):
	return personal_day_plan.remove_from_day(todo, date=date)


@frappe.whitelist(methods=["POST"])
def move_in_day(todo, direction, date=None):
	return personal_day_plan.move_in_day(todo, direction, date=date)


@frappe.whitelist(methods=["POST"])
def start_day(date=None):
	"""Fix today's plan; ToDos added later count as spontaneous."""
	return personal_day_plan.start_day(date=date)


@frappe.whitelist(methods=["POST"])
def shutdown_day(decisions=None, reflection=None, date=None):
	"""Close the day with a decision for every open ToDo on the plan."""
	return personal_day_plan.shutdown_day(decisions=decisions, reflection=reflection, date=date)


# Check-in and check-out (phamos/phamos#1571) — logic in phamos.api.personal_checkin.


@frappe.whitelist()
def get_checkin_state():
	"""My last check-in, the next action (IN/OUT) and today's logs with worked minutes."""
	return personal_checkin.get_checkin_state()


@frappe.whitelist(methods=["POST"])
def add_checkin(log_type, latitude=None, longitude=None):
	"""Check in or out now (server time). Refused when it is not the expected next action."""
	return personal_checkin.add_checkin(log_type, latitude=latitude, longitude=longitude)


@frappe.whitelist(methods=["POST"])
def revoke_checkin(name):
	"""Undo a check-in I made moments ago."""
	return personal_checkin.revoke_checkin(name)


# Timesheet timer (phamos/phamos#1572) — logic in phamos.api.personal_timer, on top of the
# Developer Action Panel functions; every call checks that the record is mine.


@frappe.whitelist()
def get_timer_state():
	"""My running or paused timer, or what blocks starting one."""
	return personal_timer.get_timer_state()


@frappe.whitelist()
def get_timer_options():
	"""My projects, recent projects and working modes for the start and stop dialogs."""
	return personal_timer.get_timer_options()


@frappe.whitelist()
def search_timer_projects(txt=""):
	only_for_desk_users()
	return personal_timer.search_timer_projects(txt)


@frappe.whitelist()
def get_timer_project_info(project):
	"""Task rule, open tasks and default billable share of a project."""
	only_for_desk_users()
	return personal_timer.get_timer_project_info(project)


@frappe.whitelist(methods=["POST"])
def start_timer(project, expected_seconds, goal, task=None, manual_start_time=None, gitlab_issue=None, todo=None):
	return personal_timer.start_timer(
		project, expected_seconds, goal, task=task, manual_start_time=manual_start_time, gitlab_issue=gitlab_issue, todo=todo
	)


@frappe.whitelist(methods=["POST"])
def pause_timer(name, break_goal=None, break_expected_seconds=None):
	"""Pause my timer for a break with a goal and an estimate."""
	return personal_timer.pause_timer(name, break_goal=break_goal, break_expected_seconds=break_expected_seconds)


@frappe.whitelist(methods=["POST"])
def resume_timer(name, track_break=0, break_project=None, break_goal=None, break_result=None, break_activity_type=None, break_percent_billable=0, break_value_add=100, break_working_mode=None):
	"""Resume; track_break logs the break as its own record, otherwise it is dropped.
	break_activity_type is ignored: records get the fallback from Phamos Settings (#2409); kept for older clients."""
	return personal_timer.resume_timer(
		name,
		track_break=track_break,
		break_project=break_project,
		break_goal=break_goal,
		break_result=break_result,
		break_percent_billable=break_percent_billable,
		break_value_add=break_value_add,
		break_working_mode=break_working_mode,
	)


@frappe.whitelist(methods=["POST"])
def stop_timer(name, result, percent_billable=100, activity_type=None, manual_end_time=None, value_add=100, working_mode=None, close_todo=0):
	# activity_type is ignored: records get the fallback from Phamos Settings (#2409); kept for older clients.
	return personal_timer.stop_timer(
		name,
		result,
		percent_billable=percent_billable,
		working_mode=working_mode,
		manual_end_time=manual_end_time,
		value_add=value_add,
		close_todo=close_todo,
	)


@frappe.whitelist(methods=["POST"])
def continue_timer_with_available_hours(name):
	return personal_timer.continue_with_available_hours(name)


@frappe.whitelist(methods=["POST"])
def notify_timer_account_manager(name):
	return personal_timer.notify_account_manager(name)


@frappe.whitelist(methods=["POST"])
def discard_timer_draft(name):
	return personal_timer.discard_draft(name)


# My Day timeline (phamos/phamos#1573) — logic in phamos.api.personal_timeline.


@frappe.whitelist()
def get_timeline(from_date, to_date):
	"""My check-ins, time logs, closed ToDos and day plans for up to 31 days."""
	return personal_timeline.get_timeline(from_date, to_date)
@frappe.whitelist()
def get_checkin_dashboard(period=30):
	"""Worked time per day, typical start and end, and days without a check-out."""
	return personal_checkin.get_checkin_dashboard(period=period)


@frappe.whitelist()
def get_my_checkins(start=0, page_length=100):
	"""All my check-ins, newest first, a page at a time."""
	return personal_checkin.get_my_checkins(start=start, page_length=page_length)


# My Leave (phamos/phamos#1714) — logic in phamos.api.personal_leave.


@frappe.whitelist()
def get_my_leave(status=None):
	"""All my Leave Applications, newest first, optionally of one status."""
	return personal_leave.get_my_leave(status=status)


@frappe.whitelist()
def get_my_leave_entry(name):
	"""One of my Leave Applications."""
	return personal_leave.get_my_leave_entry(name)


@frappe.whitelist()
def get_my_leave_balance(date=None):
	"""Remaining leave days per allocated leave type."""
	return personal_leave.get_my_leave_balance(date=date)


@frappe.whitelist()
def get_leave_form_options(from_date=None):
	"""Leave types, approver and colleagues for the Apply dialog."""
	return personal_leave.get_leave_form_options(from_date=from_date)


@frappe.whitelist(methods=["POST"])
def apply_leave(leave_type, from_date, to_date, half_day=0, half_day_date=None, description=None, cover_employee=None):
	"""Hand in leave as Open for my leave approver."""
	return personal_leave.apply_leave(
		leave_type, from_date, to_date, half_day=half_day, half_day_date=half_day_date,
		description=description, cover_employee=cover_employee,
	)


@frappe.whitelist(methods=["POST"])
def update_leave(name, leave_type, from_date, to_date, half_day=0, half_day_date=None, description=None, cover_employee=None, modified=None):
	"""Edit my own leave while it is Open."""
	return personal_leave.update_leave(
		name, leave_type, from_date, to_date, half_day=half_day, half_day_date=half_day_date,
		description=description, cover_employee=cover_employee, modified=modified,
	)


@frappe.whitelist(methods=["POST"])
def withdraw_leave(name):
	"""Withdraw (delete) my own leave while it is Open."""
	return personal_leave.withdraw_leave(name)


# My Accounting Receipts (phamos/phamos#2297) — logic in phamos.api.personal_receipts.


@frappe.whitelist()
def get_my_receipts():
	"""My Accounting Receipts, newest first; tells the sidebar whether the page is available."""
	return personal_receipts.get_my_receipts()


@frappe.whitelist()
def get_my_receipt(name):
	"""One of my Accounting Receipts with every filled field."""
	return personal_receipts.get_my_receipt(name)


@frappe.whitelist()
def get_my_receipt_file(name):
	"""The file of one of my Accounting Receipts, shown in the browser."""
	return personal_receipts.get_my_receipt_file(name)


@frappe.whitelist()
def get_receipt_chat(name):
	"""The Raven chat of one of my receipts (#2300)."""
	return personal_receipts.get_chat(name)


@frappe.whitelist(methods=["POST"])
def ensure_receipt_chat(name):
	"""Start or join the Raven chat of one of my receipts."""
	return personal_receipts.ensure_chat(name)


@frappe.whitelist(methods=["POST"])
def revoke_receipt(name):
	"""Take one of my receipts back, while accounting has not started on it (#2299)."""
	return personal_receipts.revoke(name)


@frappe.whitelist(methods=["POST"])
def hand_in_receipt():
	"""Hand one file in to accounting. Called through /api/method/upload_file?method=...,
	with an optional `comment`."""
	return personal_receipts.hand_in(
		frappe.local.uploaded_filename, frappe.local.uploaded_file, comment=frappe.form_dict.comment
	)


@frappe.whitelist()
def get_issue_dashboard():
	"""Numbers about my Issues (#1604)."""
	return personal_work_dashboard.get_issue_dashboard()


@frappe.whitelist()
def get_task_dashboard():
	"""Numbers about my Tasks and my hours (#1604)."""
	return personal_work_dashboard.get_task_dashboard()


# Ideas (phamos/phamos#1771) — logic in phamos.api.personal_ideas.


@frappe.whitelist()
def get_ideas(stage=None, include_closed=0):
	"""My ideas, recently edited first; Harvest and Compost only on request."""
	return personal_ideas.get_ideas(stage=stage, include_closed=include_closed)


@frappe.whitelist()
def get_idea(name):
	return personal_ideas.get_idea(name)


@frappe.whitelist()
def get_idea_options():
	"""Stages, their jobs and the feelings, so the cockpit shows the server's words."""
	return personal_ideas.get_idea_options()


@frappe.whitelist()
def idea_word_goal(name, aim_choice="similar"):
	return personal_ideas.word_goal(name, aim_choice=aim_choice)


@frappe.whitelist(methods=["POST"])
def create_idea(title=None, content=None, spawned_from=None):
	return personal_ideas.create_idea(title=title, content=content, spawned_from=spawned_from)


@frappe.whitelist(methods=["POST"])
def update_idea(name, title=None, content=None, stage=None, modified=None):
	"""Autosave target with an optimistic lock on `modified`."""
	return personal_ideas.update_idea(name, title=title, content=content, stage=stage, modified=modified)


@frappe.whitelist(methods=["POST"])
def snapshot_idea(name):
	"""The editor was left: record the edit as one Version row."""
	return personal_ideas.snapshot_idea(name)


@frappe.whitelist(methods=["POST"])
def complete_idea_writing_session(
	name, started_on, words_written, word_goal, aim_choice, felt_productive="", content=None
):
	return personal_ideas.complete_writing_session(
		name,
		started_on=started_on,
		words_written=words_written,
		word_goal=word_goal,
		aim_choice=aim_choice,
		felt_productive=felt_productive,
		content=content,
	)


@frappe.whitelist(methods=["POST"])
def capture_side_idea(parent, text, name=None):
	"""A thought caught while writing becomes a child idea."""
	return personal_ideas.capture_side_idea(parent, text, name=name)


# My Employment Contracts (phamos/phamos#1600) — logic in phamos.api.personal_contracts.


@frappe.whitelist()
def get_my_contracts():
	"""My own submitted contracts: the one in force, upcoming changes and the history."""
	return personal_contracts.get_my_contracts()


# Hand in for vote (phamos/phamos#1842).


@frappe.whitelist(methods=["POST"])
def hand_in_idea_for_vote(name):
	"""Open my idea for a vote by every cockpit user."""
	return personal_ideas.hand_in_idea_for_vote(name)


@frappe.whitelist(methods=["POST"])
def withdraw_idea_from_vote(name):
	"""Make my idea private again; its votes are removed."""
	return personal_ideas.withdraw_idea_from_vote(name)


@frappe.whitelist(methods=["POST"])
def share_idea_with_team(name):
	"""Share my idea with my team only (#1980): the team reads, votes and chats on it."""
	return personal_ideas.share_idea_with_team(name)


@frappe.whitelist()
def get_ideas_for_vote():
	"""Every idea open for vote, most votes first."""
	return personal_ideas.get_ideas_for_vote()


@frappe.whitelist()
def get_idea_for_vote(name):
	return personal_ideas.get_idea_for_vote(name)


@frappe.whitelist(methods=["POST"])
def vote_idea(name):
	"""Toggle my upvote on an idea open for vote."""
	return personal_ideas.vote_idea(name)


@frappe.whitelist()
def get_idea_chat(name):
	"""Raven chat state of an idea up for vote (or my own idea)."""
	return personal_ideas.get_idea_chat(name)


@frappe.whitelist(methods=["POST"])
def ensure_idea_chat(name):
	"""Start or join the Raven chat of an idea up for vote."""
	return personal_ideas.ensure_idea_chat(name)
