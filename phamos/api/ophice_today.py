# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""My day in Ophice (#2488): the "Today" menu on the map and the dialog on my own chip.

- Priorities (#2489): the ToDos of my Day Plan, the same list as "My Day" in the Personal Cockpit.
- GitLab issues I work on (#2490): from the synced GitLab Issue records, not live from GitLab.
- Today's appointments (#2491): read from my own Mailcow calendar, nothing is stored.

Everything here is about the session user only; no function takes a user.
"""

import html
import re
from datetime import datetime, time, timedelta
from itertools import islice

import frappe
from frappe import _
from frappe.utils import escape_html, get_system_timezone, getdate, now_datetime, today
from pytz import UTC, timezone

from phamos.api import ophice, personal_day_plan, personal_timer, personal_todos


GITLAB = "GitLab Issue"
GITLAB_LABEL = "working"
GITLAB_ROWS = 10
# My other open ToDos in the menu; the search finds all of them.
SUGGESTIONS = 100
SUGGESTIONS_FIRST = ("leftovers", "due_today", "this_week", "important")
NO_PRIORITY = 9
# Seconds for Mailcow: the dialog is open already and only this part waits.
CALENDAR_TIMEOUT = 6
# Seconds not to ask again after it did not answer: each try keeps a web worker waiting.
CALENDAR_PAUSE = 60


# priorities


@frappe.whitelist()
def get_today():
	"""Today's priorities, and my other open ToDos that could become one."""
	ophice._require_user()
	return _today()


@frappe.whitelist(methods=["POST"])
def add_priority(description):
	"""A new ToDo of mine, on today's plan. An open one with the same text is used instead."""
	ophice._require_user()
	text = (description or "").strip()
	same = [row.name for row in _my_open_todos() if _plain(row.description).lower() == text.lower()] if text else []
	todo = same[0] if same else personal_todos.create_todo(escape_html(text))["name"]
	return _today(personal_day_plan.add_to_day(todo))


@frappe.whitelist()
def find_todos(text):
	"""My open ToDos that contain every word of `text`, newest first; at most as many as the menu lists."""
	ophice._require_user()
	words = str(text or "").lower().split()
	if not words:
		return []
	rows = ({"todo": row.name, "summary": _plain(row.description), "reason": ""} for row in _my_open_todos())
	return list(islice((row for row in rows if all(word in row["summary"].lower() for word in words)), SUGGESTIONS))


@frappe.whitelist(methods=["POST"])
def plan_today(todo):
	"""Put one of my open ToDos on today's plan."""
	ophice._require_user()
	return _today(personal_day_plan.add_to_day(todo))


@frappe.whitelist(methods=["POST"])
def unplan_today(todo):
	"""Take a ToDo off my plan for today. The ToDo itself stays open."""
	ophice._require_user()
	return _today(personal_day_plan.remove_from_day(todo))


@frappe.whitelist(methods=["POST"])
def set_done(todo, done=1):
	"""Tick one of my ToDos off, or open it again."""
	ophice._require_user()
	personal_todos.set_status(todo, "Closed" if frappe.utils.cint(done) else "Open")
	return _today()


def _today(plan=None):
	plan = plan or personal_day_plan.get_day_plan()
	items = [
		{
			"todo": row["todo"],
			"summary": html.unescape(row["summary"] or ""),
			"done": row["outcome"] == "Done",
			"overdue": row["overdue"],
			"estimate_minutes": row["estimate_minutes"],
		}
		for row in plan["items"]
		if row["outcome"] in ("Open", "Done")
	]
	closed = plan["status"] == "Closed"
	suggestions, others = ([], 0) if closed else _other_todos(plan)
	todos = [row["todo"] for row in items]
	work = _work_of(todos)
	seconds = personal_timer.seconds_today(todos)
	return {
		"items": [{**row, **work.get(row["todo"], {}), "seconds_today": seconds.get(row["todo"], 0)} for row in items],
		"suggestions": suggestions,
		"others": others,
		"closed": closed,
		"cap": plan["cap"],
	}


def _other_todos(plan):
	"""({todo, summary, reason} of the first ToDos not on today's plan, how many there are in all).

	Some people have 2,000 open ToDos, hundreds of them overdue for long. So what is due comes before
	what is overdue, newest first, and only the first ones are sent; find_todos() searches the rest.
	"""
	groups = {group["key"]: group["items"] for group in plan["candidates"]}
	overdue = sorted(groups["overdue"], key=lambda todo: str(todo["date"]), reverse=True)
	seen = {row["todo"] for row in plan["items"]}
	rows = [
		{"todo": todo["name"], "summary": html.unescape(todo["summary"] or ""), "reason": reason}
		for reason, todos in [*((key, groups[key]) for key in SUGGESTIONS_FIRST), ("overdue", overdue)]
		for todo in todos
		if todo["name"] not in seen
	]
	seen.update(row["todo"] for row in rows)
	others = [name for name in _my_open_todos(pluck="name") if name not in seen]
	total = len(rows) + len(others)
	rows = rows[:SUGGESTIONS]
	wanted = others[: SUGGESTIONS - len(rows)]
	if wanted:
		texts = {row.name: row.description for row in _my_open_todos({"name": ("in", wanted)})}
		rows += [{"todo": name, "summary": _plain(texts.get(name)), "reason": ""} for name in wanted]
	return rows, total


def _my_open_todos(filters=None, **kwargs):
	"""name and description of my open ToDos, newest first."""
	return frappe.get_list(
		"ToDo",
		filters={"allocated_to": frappe.session.user, "status": "Open", **(filters or {})},
		fields=["name", "description"],
		order_by="creation desc, name desc",
		limit_page_length=0,
		**kwargs,
	)


def _plain(description):
	return html.unescape(personal_todos._summary(description))


def _work_of(todos):
	"""{todo: {project, project_name, task, task_subject, reference_type, gitlab_issue, issue_id}}: what a timer for it is booked on."""
	if not todos:
		return {}
	rows = frappe.get_all(
		"ToDo",
		filters={"name": ("in", todos), "allocated_to": frappe.session.user},
		fields=["name", "reference_type", "reference_name"],
	)
	names = {}
	for row in rows:
		names.setdefault(row.reference_type, set()).add(row.reference_name)

	task_project = _values("Task", "project", names.get("Task", ()))
	task_subject = _values("Task", "subject", names.get("Task", ()))
	issue_project = _values("Issue", "project", names.get("Issue", ()))
	gitlab = _work_of_gitlab_issues(names.get(GITLAB, ()))

	work = {}
	for row in rows:
		project = {
			"Project": row.reference_name,
			"Task": task_project.get(row.reference_name),
			"Issue": issue_project.get(row.reference_name),
		}.get(row.reference_type)
		work[row.name] = {
			"reference_type": row.reference_type,
			"project": project or None,
			"task": row.reference_name if row.reference_type == "Task" and project else None,
			"task_subject": task_subject.get(row.reference_name) if row.reference_type == "Task" else None,
			**(gitlab.get(row.reference_name, {}) if row.reference_type == GITLAB else {}),
		}
	return _with_project_names(work)


def _values(doctype, field, wanted):
	"""{name: field} of the records that exist."""
	wanted = [name for name in wanted if name]
	if not wanted:
		return {}
	return dict(frappe.get_all(doctype, filters={"name": ("in", wanted)}, fields=["name", field], as_list=True))


def _work_of_gitlab_issues(names):
	"""{GitLab Issue: {gitlab_issue, issue_id, project}}; project: the one linked to its GitLab Project, or None."""
	if not names:
		return {}
	rows = frappe.get_all(GITLAB, filters={"name": ("in", list(names))}, fields=["name", "issue_id", "gitlab_project"])
	linked = _values("GitLab Project", "frappe_project", {row.gitlab_project for row in rows})
	return {
		row.name: {"gitlab_issue": row.name, "issue_id": row.issue_id, "project": linked.get(row.gitlab_project) or None}
		for row in rows
	}


def _with_project_names(work):
	"""The same entries, each with the project_name of its project."""
	titles = _values("Project", "project_name", {entry["project"] for entry in work.values()})
	for entry in work.values():
		entry["project_name"] = titles.get(entry["project"]) or entry["project"]
	return work


# GitLab


@frappe.whitelist()
def get_gitlab_in_work():
	"""My open GitLab issues with the label "Working", P:1 first, each with what a timer for it is booked on."""
	ophice._require_user()
	rows = _my_gitlab_issues()
	shown = rows[:GITLAB_ROWS]
	planned = _planned_gitlab_issues()
	work = _with_project_names(_work_of_gitlab_issues([row["name"] for row in shown]))
	return {
		"total": len(rows),
		"rows": [{**row, **work.get(row["name"], {}), "planned": row["name"] in planned} for row in shown],
	}


@frappe.whitelist(methods=["POST"])
def plan_gitlab_issue(name):
	"""Put a GitLab issue of mine on today's plan, as a ToDo. An open ToDo for it is used again."""
	ophice._require_user()
	issue = next((row for row in _my_gitlab_issues() if row["name"] == name), None)
	if not issue:
		frappe.throw(_("This GitLab issue is not assigned to you, or not in work any more."), frappe.PermissionError)
	todo = frappe.db.get_value("ToDo", {**_gitlab_todo(), "reference_name": name, "status": "Open"}, "name")
	if not todo:
		todo = (
			frappe.get_doc(
				{
					"doctype": "ToDo",
					"description": escape_html(f"{issue['title']} (#{issue['issue_id']})"),
					"assigned_by": frappe.session.user,
					"reference_name": name,
					"status": "Open",
					"priority": "Medium",
					**_gitlab_todo(),
				}
			)
			.insert()
			.name
		)
	return _today(personal_day_plan.add_to_day(todo))


def _gitlab_todo():
	return {"allocated_to": frappe.session.user, "reference_type": GITLAB}


def _planned_gitlab_issues():
	"""GitLab issues whose ToDo is on today's plan."""
	plan = personal_day_plan._plan_name(today())
	todos = frappe.get_all("Day Plan Item", filters={"parent": plan, "parenttype": "Day Plan"}, pluck="todo") if plan else []
	if not todos:
		return set()
	return set(frappe.get_all("ToDo", filters={**_gitlab_todo(), "name": ("in", todos)}, pluck="reference_name"))


def _my_gitlab_issues():
	"""Mine as in the Developer Action Panel: the assignee's email, else the GitLab user name.

	The records are readable for System Managers only; this returns just the caller's own.
	"""
	email = (frappe.db.get_value("User", frappe.session.user, "email") or "").strip().lower()
	if not email:
		return []
	rows = frappe.get_all(
		GITLAB,
		filters={"state": "opened", "deleted_in_gitlab": 0, "labels": ("like", f"%{GITLAB_LABEL}%")},
		or_filters={"assignee_email": email, "gitlab_username": email.split("@")[0]},
		fields=["name", "issue_id", "title", "issue_url", "labels", "assignee_email", "due_date"],
		order_by="modified desc",
	)
	mine = []
	for row in rows:
		labels = [label.strip().lower() for label in (row.labels or "").split(",")]
		# An email decides; the user name only counts without one.
		if GITLAB_LABEL not in labels or (row.assignee_email or email).strip().lower() != email:
			continue
		mine.append(
			{
				"name": row.name,
				"issue_id": row.issue_id,
				"title": row.title,
				"url": row.issue_url if re.match(r"https?://", row.issue_url or "") else None,
				"priority": _priority(labels),
				"overdue": bool(row.due_date and getdate(row.due_date) < getdate(today())),
			}
		)
	return sorted(mine, key=lambda row: row["priority"] or NO_PRIORITY)


def _priority(labels):
	"""1 to 3 from the label P:1 to P:3, else None."""
	found = [int(match.group(1)) for match in (re.fullmatch(r"p:\s*(\d)", label) for label in labels) if match]
	return min(found) if found else None


# appointments


@frappe.whitelist()
def get_appointments():
	"""What is left of today in my own Mailcow calendar. Never an error: the dialog works without it."""
	ophice._require_user()
	from phamos.mailcow_integration.caldav import client, slot_cache

	user = frappe.session.user
	if user == "Administrator" or not frappe.db.exists("Mailcow DAV Password", {"user": user}):
		return {"available": False, "reason": "not_connected", "rows": []}
	paused = f"ophice_calendar_down:{user}"
	if frappe.cache.get_value(paused, expires=True):
		return {"available": False, "reason": "unreachable", "rows": []}
	zone = timezone(get_system_timezone())
	day = getdate(today())
	# The whole day, so every look at it today finds the cached copy.
	start = zone.localize(datetime.combine(day, time.min)).astimezone(UTC)
	end = zone.localize(datetime.combine(day + timedelta(days=1), time.min)).astimezone(UTC)
	try:
		slots = slot_cache.get_slots(client.organizer_email(), start.isoformat(), end.isoformat(), timeout=CALENDAR_TIMEOUT)
	except Exception:
		# The reader logged it; its message must not pop up in Ophice.
		frappe.clear_messages()
		frappe.cache.set_value(paused, 1, expires_in_sec=CALENDAR_PAUSE)
		return {"available": False, "reason": "unreachable", "rows": []}
	now = zone.localize(now_datetime().replace(tzinfo=None)).astimezone(UTC)
	return {"available": True, "reason": None, "rows": _rest_of_day(slots, day, now, end)}


def _rest_of_day(slots, day, now, day_end):
	"""All-day entries first, then what is running or still to come."""
	whole_day, timed = [], []
	for slot in slots:
		# `cancelled` and `free` (does not block the time) come with the reader of #2479.
		if slot.get("cancelled"):
			continue
		row = {
			"title": slot.get("subject") or "",
			"start": slot["start"],
			"end": slot["end"],
			"all_day": bool(slot.get("all_day")),
			"free": bool(slot.get("free")),
		}
		if row["all_day"]:
			if getdate(slot["start_date"]) <= day <= getdate(slot["end_date"]):
				whole_day.append(row)
		# The reader also returns what only touches the range.
		elif datetime.fromisoformat(slot["end"]) > now and datetime.fromisoformat(slot["start"]) < day_end:
			timed.append(row)
	return whole_day + sorted(timed, key=lambda row: row["start"])
