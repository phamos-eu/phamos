# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Teams and departments with a calendar of their own (#2482): which mailbox, who belongs to it and who
decides about it. Only answers questions; who gets to see a calendar is `calendar_access`.

A Team names its mailbox in "Team Mailbox", a Department in "Department Mailbox". Like a person's
calendar, this one is named by its address. One mailbox can belong to several records; then the people
of all of them count.

A mailbox with a User of its own is a person's. It never counts as a team's, whatever a record says:
only that person decides about it.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.query_builder import DocType

from phamos.api import ophice_spaces
from phamos.cockpits import teams
from phamos.setup.general_management import GENERAL_MANAGEMENT_ROLE


TEAM, DEPARTMENT = "Team", "Department"
MAILBOX_FIELD = {TEAM: "team_mailbox", DEPARTMENT: "custom_department_mailbox"}
TITLE_FIELD = {TEAM: "team_name", DEPARTMENT: "department_name"}
# Whoever picks a mailbox opens its calendar to the people of the department. Team has these rights
# in its own permissions.
MAY_SET_MAILBOX = ("System Manager", GENERAL_MANAGEMENT_ROLE)


# --- which mailboxes ------------------------------------------------------------------------------


def mailboxes() -> dict[str, frappe._dict]:
	"""Every mailbox of a team or department: calendar, full_name, kind, `records` [(doctype, name)]
	and `connected`, whether it has a DAV password."""
	found = {}
	for kind in (TEAM, DEPARTMENT):
		for row in _records(kind):
			calendar = row.address.lower()
			group = found.setdefault(
				calendar, frappe._dict(calendar=calendar, kind=kind, records=[], titles=[])
			)
			group.records.append((kind, row.name))
			group.titles.append(row.title or row.name)
	connected = set()
	if found:
		filters = {"user": ["in", list(found)]}
		connected = {user.lower() for user in frappe.get_all("Mailcow DAV Password", filters, pluck="user")}
	for calendar, group in found.items():
		group.full_name = ", ".join(dict.fromkeys(group.pop("titles")))
		group.connected = calendar in connected
	return found


def _records(kind: str) -> list[frappe._dict]:
	field = MAILBOX_FIELD[kind]
	if not frappe.get_meta(kind).has_field(field):
		return []  # code deployed, migrate not run yet
	record, account, user = DocType(kind), DocType("Email Account"), DocType("User")
	query = (
		frappe.qb.from_(record)
		.join(account)
		.on(account.name == record[field])
		.left_join(user)
		.on((user.name == account.email_id) | (user.email == account.email_id))
		.select(record.name, record[TITLE_FIELD[kind]].as_("title"), account.email_id.as_("address"))
		.where(user.name.isnull() & (account.email_id != ""))
		.orderby(record.name)
	)
	if kind == DEPARTMENT:
		query = query.where(record.disabled == 0)
	return query.run(as_dict=True)


def by_record() -> dict[str, dict]:
	"""For the ophice, whose spaces name their record: {"Team:<name>": {calendar, full_name}}."""
	return {
		f"{kind}:{name}": {"calendar": group.calendar, "full_name": group.full_name}
		for group in mailboxes().values()
		for kind, name in group.records
	}


# --- who ------------------------------------------------------------------------------------------


def members(group) -> set[str]:
	"""Users in any of the teams and departments of a mailbox."""
	employees = set()
	for kind, name in group.records:
		if kind == TEAM:
			employees.update(teams.team_people(name))
		else:
			employees.update(
				frappe.get_all("Employee", {"department": name, "status": "Active"}, pluck="name")
			)
	return _users_of(employees)


def deciders(group) -> set[str]:
	"""Users who answer requests: lead and co-lead of a team, the owners of a department's ophice space.
	Where there is nobody, General Management."""
	users = set()
	for kind, name in group.records:
		users |= (_leads(name) if kind == TEAM else _space_owners(name)) or _general_management()
	return users


def decided_by(user: str) -> list[str]:
	"""Mailboxes whose requests this user answers."""
	return [calendar for calendar, group in mailboxes().items() if user in deciders(group)]


def of_member(user: str) -> set[str]:
	"""Mailboxes of the teams and the department this user is in."""
	groups = mailboxes()
	if not groups:
		return set()
	mine = {(TEAM, team) for team in teams.member_teams(user)}
	department = frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "department")
	mine.add((DEPARTMENT, department))
	return {calendar for calendar, group in groups.items() if mine.intersection(group.records)}


def _leads(team: str) -> set[str]:
	people = teams.team_people(team)
	return _users_of([employee for employee, role in people.items() if role in (teams.LEAD, teams.CO_LEAD)])


def _space_owners(department: str) -> set[str]:
	owners = set()
	for space in ophice_spaces.spaces():
		if space.space_type == DEPARTMENT and space.link_name == department:
			owners.update(space.owners)
	return owners


def _general_management() -> set[str]:
	role, user = DocType("Has Role"), DocType("User")
	rows = (
		frappe.qb.from_(role)
		.join(user)
		.on(user.name == role.parent)
		.select(user.name)
		.where((role.parenttype == "User") & (role.role == GENERAL_MANAGEMENT_ROLE))
		.where((user.enabled == 1) & (user.user_type == "System User") & (user.name != "Administrator"))
	).run()
	return {name for (name,) in rows}


def _users_of(employees) -> set[str]:
	employees = list(employees)
	if not employees:
		return set()
	employee, user = DocType("Employee"), DocType("User")
	rows = (
		frappe.qb.from_(employee)
		.join(user)
		.on(user.name == employee.user_id)
		.select(user.name)
		.where(employee.name.isin(employees) & (employee.status == "Active"))
		.where((user.enabled == 1) & (user.user_type == "System User"))
	).run()
	return {name for (name,) in rows}


# --- when somebody joins or leaves ----------------------------------------------------------------
# doc_events. They only start a job (`calendar_access.update_member_shares_of`), so a Mailcow that is
# slow or down never keeps anybody from saving. What they miss, the daily job finds.


def on_record_update(doc, method=None):
	"""Team, Department: other people, or another mailbox."""
	before = doc.get_doc_before_save()
	if before and _facts(before) == _facts(doc):
		return
	field = MAILBOX_FIELD[doc.doctype]
	_sync({_address(doc.get(field)), _address(before.get(field)) if before else None})


def on_record_trash(doc, method=None):
	_sync({_address(doc.get(MAILBOX_FIELD[doc.doctype]))})


def on_employee_update(doc, method=None):
	before = doc.get_doc_before_save()
	if before and all(before.get(key) == doc.get(key) for key in ("status", "user_id", "department")):
		return
	records = {(DEPARTMENT, doc.department), (DEPARTMENT, before.department if before else None)}
	records |= {(TEAM, team) for team in teams.teams_of_employee(doc.name)}
	_sync({calendar for calendar, group in mailboxes().items() if records.intersection(group.records)})


def on_connection_update(doc, method=None):
	"""Mailcow DAV Password: a team's mailbox can now set its shares, or a member's can get them."""
	if (doc.user or "").lower() in mailboxes():
		_sync({doc.user.lower()})
	else:
		_sync(of_member(doc.user))


def check_mailbox(doc, method=None):
	"""Department, validate."""
	field = MAILBOX_FIELD[doc.doctype]
	before = doc.get_doc_before_save()
	if (doc.get(field) or None) == ((before.get(field) or None) if before else None):
		return
	if frappe.session.user != "Administrator" and not set(MAY_SET_MAILBOX) & set(frappe.get_roles()):
		frappe.throw(
			_("Only System Managers and General Management can change the mailbox of a department."),
			frappe.PermissionError,
		)


def _facts(doc) -> list:
	"""What decides who sees the calendar of a record."""
	facts = [doc.get(MAILBOX_FIELD[doc.doctype]) or None]
	if doc.doctype == DEPARTMENT:
		return [*facts, bool(doc.disabled)]
	return [
		*facts,
		{doc.team_lead, doc.co_team_lead, *(row.employee for row in doc.team_members)} - {None, ""},
	]


def _address(account: str | None) -> str | None:
	return (frappe.db.get_value("Email Account", account, "email_id") or "").lower() if account else None


def _sync(calendars: set):
	from phamos.api.calendar_access import is_switched_on  # it needs this module too

	calendars = calendars - {None, ""}
	if not calendars or not is_switched_on():
		return
	for calendar in sorted(calendars):
		frappe.enqueue(
			"phamos.api.calendar_access.update_member_shares_of",
			queue="short",
			enqueue_after_commit=True,
			calendar=calendar,
		)
