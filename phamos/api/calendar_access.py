# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Who may see whose calendar (#2480): ask, approve, decline, withdraw.

SOGo's own sharing decides, there are no rights in ERPNext. "Calendar Access Request" holds the
question and the answer; approving sets a share in SOGo with the owner's login (`caldav.sharing`).
What we set is noted in "Mailcow DAV Share" rows of the owner's Mailcow DAV Password, so that shares
made in SOGo can be told apart and stay as they are. Rights to change appointments are never given,
and people who have them are never touched.

A calendar is named by its mailbox, for a person also the user id. Everything here is off until
"Show Colleagues' Calendars" is ticked in Mailcow Settings.

The pages that show other people's calendars read them through `people_calendars` (#2481). For
mailboxes of teams (#2482): `calendars_decided_by` and `_deciders` say who decides.
"""

from __future__ import annotations

import time
from contextlib import contextmanager

import frappe
from frappe import _
from frappe.query_builder import DocType
from frappe.utils import add_days, cint, escape_html, now_datetime

from phamos.api.personal_cockpit import check_app_permission
from phamos.api.shared_calendar import _my_mailbox, _only_cockpit_users, _sogo_url
from phamos.mailcow_integration.caldav import sharing, slot_cache
from phamos.mailcow_integration.caldav.client import (
	CalDAVError,
	CalendarNotConnected,
	CalendarUnavailable,
	SharingRefused,
	SharingUnclear,
)
from phamos.mailcow_integration.caldav.sharing import BUSY, DETAILS, EVERYONE, NONE


REQUEST = "Calendar Access Request"
CONNECTION = "Mailcow DAV Password"
SHARE = "Mailcow DAV Share"
# Values of "Set For" in our notes about shares
FOR_REQUEST, FOR_BUSY_TIMES = "Request", "Busy Times"

REASON_LENGTH = 500
KEEP_DECIDED_DAYS = 180
# After a change without an answer: seconds until a job looks what came of it, and how long it may take
SETTLE_AFTER = 10
SETTLE_TIMEOUT = 15
# Opens My Calendar with the Sharing panel
SHARING_PAGE = "/personal-cockpit/calendar?sharing=1"


# --- who may use this -----------------------------------------------------------------------------


def is_switched_on() -> bool:
	return bool(cint(frappe.db.get_single_value("Mailcow Settings", "show_colleagues_calendars")))


def shows_colleagues_calendars() -> bool:
	"""Whether the session user gets to see anything about other people's calendars. The same rules
	as `require_colleagues_calendars`, for pages that leave it out otherwise."""
	return is_switched_on() and bool(_my_mailbox()) and check_app_permission()


def require_colleagues_calendars() -> str:
	"""Gate of every endpoint about other people's calendars. Returns my mailbox."""
	_only_cockpit_users()
	if not is_switched_on():
		frappe.throw(_("Calendars of colleagues are switched off on this site."), frappe.PermissionError)
	mailbox = _my_mailbox()
	if not mailbox:
		frappe.throw(_("Your user has no mailbox to connect."), frappe.PermissionError)
	return mailbox


def calendars_decided_by(user: str) -> list[str]:
	"""Calendars whose requests this user answers: their own. Teams and departments: #2482."""
	return [user]


def _deciders(calendar: str) -> list[str]:
	"""Users who answer requests for a calendar, the other way round."""
	return [calendar]


# --- endpoints ------------------------------------------------------------------------------------


@frappe.whitelist()
def my_access(refresh: int = 0) -> dict:
	"""Who sees my calendar and whose calendars I see, both as SOGo says.

	Returns:
		dict:
		- `reason`: why my own shares are missing ("not_connected", "slow", "down"), or None
		- `requests`: open ones for me to answer: name, person, full_name, image, reason
		- `everyone`: level of all who have no share of their own
		- `shares`: person, full_name, image, level ("details", "busy"), may_change, set_by
		  ("request", "busy_times" or "sogo")
		- `share_busy_times`: my switch "All colleagues can see when I'm busy"
		- `calendars`: my colleagues', see `get_levels`, with full_name, image and connected
		- `sogo_url`: my calendar in SOGo
	"""
	mailbox = require_colleagues_calendars()
	shares, everyone, reason = [], None, None
	try:
		found = sharing.list_shares(mailbox)
		everyone = sharing.level(found[EVERYONE])
		shares = _share_rows(mailbox, found)
	except CalendarUnavailable as error:
		reason = error.reason

	colleagues = _colleagues()
	connected = [c.calendar for c in colleagues if c.connected]
	# no point in waiting for a Mailcow that has just not answered
	levels = {} if reason else get_levels(connected, refresh=bool(cint(refresh)))
	unknown = {"level": None, "complete": False, "requested": False}
	return {
		"reason": reason,
		"requests": _open_requests(),
		"everyone": everyone,
		"shares": shares,
		"share_busy_times": bool(_connection(mailbox, "share_busy_times")),
		"calendars": [{**c, **levels.get(c.calendar, unknown)} for c in colleagues],
		"sogo_url": _sogo_url(mailbox),
	}


@frappe.whitelist(methods=["POST"])
def ask(calendar: str, reason: str = "", show_mine: int = 0) -> dict:
	"""Ask a colleague to share their calendar with me, or to show more than busy times.

	Args:
		calendar: the colleague's mailbox.
		reason: optional, they see it with the request.
		show_mine: 1 also shows them mine, as if they had asked and I had approved.

	Returns:
		dict: `requested` True, and `share`: their row in my list (see `my_access`) or None.
	"""
	mailbox = require_colleagues_calendars()
	colleague = next((c for c in _colleagues() if c.calendar == calendar), None)
	if not colleague:
		frappe.throw(_("There is no calendar to ask for."))
	if not colleague.connected:
		frappe.throw(_("{0} has not connected their calendar yet.").format(colleague.full_name))

	_lock(calendar, mailbox)
	if _find_request(calendar, mailbox):
		frappe.throw(_("You have already asked {0}.").format(colleague.full_name))
	with _explain_errors():
		roles = slot_cache.read_my_roles([calendar], mailbox, refresh=True)[calendar]
	if roles and sharing.level(roles) == DETAILS:
		frappe.throw(_("{0} already shares their calendar with you.").format(colleague.full_name))

	request = frappe.get_doc(
		{
			"doctype": REQUEST,
			"calendar": calendar,
			"requested_by": mailbox,
			"status": "Requested",
			"reason": (reason or "").strip()[:REASON_LENGTH],
		}
	).insert(ignore_permissions=True)
	for user in _deciders(calendar):
		_make_todo(request, user)
	_notify(request, _deciders(calendar), "{0} asks to see your calendar.")
	# last: SOGo can't be rolled back
	share = _give(mailbox, calendar, DETAILS) if cint(show_mine) else None
	return {"requested": True, "share": share}


@frappe.whitelist(methods=["POST"])
def decide(request: str, decision: str) -> dict:
	"""Answer a request for my calendar.

	Args:
		request: name of the Calendar Access Request.
		decision: "details" shows normal appointments in full, private and confidential ones as
			busy; "busy" shows date and time only; "decline" shows nothing new.

	Returns:
		dict: `status`, and `share`: the person's row in my list (see `my_access`) or None.
	"""
	require_colleagues_calendars()
	if decision not in (DETAILS, BUSY, "decline"):
		frappe.throw(_("Please approve or decline."))
	# one answer for "not yours" and "doesn't exist"
	calendar = frappe.db.get_value(REQUEST, request, "calendar")
	if not calendar or calendar not in calendars_decided_by(frappe.session.user):
		frappe.throw(_("Only the owner of the calendar can decide."), frappe.PermissionError)
	_lock(calendar)
	doc = frappe.get_doc(REQUEST, request, for_update=True)
	if doc.status != "Requested":
		frappe.throw(_("This request was already decided."))

	doc.status = "Declined" if decision == "decline" else "Approved"
	doc.decided_by = frappe.session.user
	doc.decided_on = now_datetime()
	doc.save(ignore_permissions=True)
	_close_todos(doc.name)

	if decision == "decline":
		_notify(doc, [doc.requested_by], "{0} declined your request to see their calendar.")
		return {"status": doc.status, "share": None}
	if not frappe.db.get_value("User", doc.requested_by, "enabled"):
		frappe.throw(_("This person can no longer log in. Please decline the request."))
	messages = {
		DETAILS: "{0} now shares their calendar with you.",
		BUSY: "{0} now shows you when they are busy.",
	}
	_notify(doc, [doc.requested_by], messages[decision])
	# last: SOGo can't be rolled back. When it refuses, everything above is, and the request stays open
	return {"status": doc.status, "share": _give(calendar, doc.requested_by, decision)}


@frappe.whitelist(methods=["POST"])
def withdraw(person: str) -> dict:
	"""Take back access to my calendar that was given here.

	A share made or changed in SOGo is refused: it is changed there. While "All colleagues can see
	when I'm busy" is on, a colleague goes back to busy times.

	Returns:
		dict: `share`: the person's new row in my list (see `my_access`), None when they see nothing.
	"""
	mailbox = require_colleagues_calendars()
	_lock(mailbox)
	with _explain_errors():
		roles = sharing.read_roles(mailbox, [person])[person]
		if sharing.level(roles) == NONE:
			return {"share": None}
		if not _is_ours(_notes(mailbox).get(person), roles):
			frappe.throw(_("This share was made or changed in SOGo. Please change it there."))
		access, purpose = NONE, FOR_REQUEST
		if _connection(mailbox, "share_busy_times") and person in _connected_colleagues(mailbox):
			access, purpose = BUSY, FOR_BUSY_TIMES
		_set_access(mailbox, [person], access, purpose)
	return {"share": _share_row(mailbox, person)}


@frappe.whitelist(methods=["POST"])
def share_busy_times(on: int) -> dict:
	"""Turn "All colleagues can see when I'm busy" on or off for my own calendar.

	Returns:
		dict: `share_busy_times` and the new `shares` (see `my_access`).
	"""
	mailbox = require_colleagues_calendars()
	_lock(mailbox)
	name = _connection(mailbox, "name")
	with _explain_errors():
		if not name:
			raise CalendarNotConnected
		found = _set_busy_times(mailbox, cint(on))
	frappe.db.set_value(CONNECTION, name, "share_busy_times", 1 if cint(on) else 0)
	return {"share_busy_times": bool(cint(on)), "shares": _share_rows(mailbox, found)}


# --- for other pages ------------------------------------------------------------------------------


def get_levels(calendars: list[str], refresh: bool = False) -> dict[str, dict]:
	"""What I see in each of these calendars, asked with my own login, at most five minutes old.

	Per calendar:
	- `level`: "details", "busy", "none" (offer "Ask for access"), or None when SOGo didn't answer
	- `complete`: False when some appointments are hidden from me, so a gap doesn't mean "free"
	- `requested`: whether I have asked and wait for an answer
	"""
	mailbox = _my_mailbox()
	try:
		roles = slot_cache.read_my_roles(calendars, mailbox, refresh=refresh)
	except CalendarUnavailable:
		roles = {}
	return describe_levels(calendars, mailbox, roles)


def describe_levels(
	calendars: list[str], mailbox: str, roles: dict[str, list[str] | None]
) -> dict[str, dict]:
	"""`get_levels` for rights that are known already."""
	asked = set(frappe.get_all(REQUEST, {"requested_by": mailbox, "status": "Requested"}, pluck="calendar"))
	return {
		calendar: {
			"level": None if roles.get(calendar) is None else sharing.level(roles[calendar]),
			"complete": sharing.is_complete(roles.get(calendar) or []),
			"requested": calendar in asked,
		}
		for calendar in calendars
	}


def count_open_requests() -> int:
	calendars = calendars_decided_by(frappe.session.user)
	return frappe.db.count(REQUEST, {"calendar": ["in", calendars], "status": "Requested"})


# --- daily jobs -----------------------------------------------------------------------------------


def update_busy_times():
	"""Daily: new colleagues get the busy times of those who show them to all, people who left lose
	them. One job per calendar, so a slow or broken one doesn't stop the others."""
	if not is_switched_on():
		return
	owners = set(frappe.get_all(CONNECTION, {"share_busy_times": 1}, pluck="user"))
	active = {colleague.calendar for colleague in _colleagues("Administrator")}
	for calendar in sorted(owners & active):
		frappe.enqueue(
			"phamos.api.calendar_access.update_busy_times_of",
			calendar=calendar,
			now=frappe.flags.in_test,
		)


def update_busy_times_of(calendar: str):
	"""The only change in SOGo without a click, and only while the owner's switch is on."""
	_lock(calendar)
	if not is_switched_on() or not _connection(calendar, "share_busy_times"):
		return
	try:
		_set_busy_times(calendar, on=True)
	except CalDAVError as error:
		frappe.log_error(title="Calendar: daily busy times failed", message=f"{calendar}: {error}")


def delete_decided_requests():
	"""Daily: decided requests go after 180 days, with their ToDos and notifications."""
	filters = {
		"status": ["!=", "Requested"],
		"decided_on": ["<", add_days(now_datetime(), -KEEP_DECIDED_DAYS)],
	}
	for name in frappe.get_all(REQUEST, filters, pluck="name"):
		# permanently: "Deleted Document" would keep a copy
		frappe.delete_doc(REQUEST, name, ignore_permissions=True, force=True, delete_permanently=True)


# --- changing shares ------------------------------------------------------------------------------


def _give(calendar: str, person: str, access: str) -> dict:
	"""Let a person see a calendar after its owner said so. Returns their row in the owner's list."""
	with _explain_errors():
		roles = sharing.read_roles(calendar, [person])[person]
		order = (NONE, BUSY, DETAILS)
		sees_enough = order.index(sharing.level(roles)) >= order.index(access)
		if sees_enough and not _is_ours(_notes(calendar).get(person), roles):
			return _share_row(calendar, person, roles)  # through SOGo, which stays as it is
		if sharing.may_change(roles):
			frappe.throw(
				_(
					"{0} may already change appointments in this calendar. Please change that share in SOGo."
				).format(_full_name(person))
			)
		_set_access(calendar, [person], access, FOR_REQUEST)
	return _share_row(calendar, person)


def _set_busy_times(calendar: str, on: bool) -> dict[str, list[str]]:
	"""Bring the busy-times shares of a calendar in line with its switch; returns all its shares.

	On: every connected colleague who sees nothing yet. A person whose entry was made or changed in
	SOGo, also one without any rights, is left alone. Off, and for people who left: only what we set.
	"""
	found = sharing.list_shares(calendar)
	notes = _notes(calendar)
	colleagues = _connected_colleagues(calendar) if on else set()

	def ours(person):
		return _is_ours(notes.get(person), found.get(person))

	add = [
		person
		for person in sorted(colleagues)
		if sharing.level(found.get(person, found[EVERYONE])) == NONE and (person not in found or ours(person))
	]
	take = [
		person
		for person, note in notes.items()
		if note.set_for == FOR_BUSY_TIMES and note.roles and person not in colleagues and ours(person)
	]
	_set_access(calendar, add, BUSY, FOR_BUSY_TIMES)
	_set_access(calendar, take, NONE, FOR_BUSY_TIMES)
	found.update({person: list(sharing.ROLES[BUSY]) for person in add})
	found.update({person: [] for person in take})
	return found


def _set_access(calendar: str, people: list[str], access: str, purpose: str):
	"""Set a share in SOGo and note that it was us."""
	if not people:
		return
	try:
		sharing.set_roles(calendar, people, sharing.ROLES[access])
	except SharingUnclear:
		slot_cache.invalidate(calendar)  # nobody may see a copy they perhaps no longer have access to
		# now, not after the commit: the error rolls back what else this click did
		frappe.enqueue(
			"phamos.api.calendar_access.settle_unclear_share",
			queue="short",
			calendar=calendar,
			people=people,
			access=access,
			purpose=purpose,
		)
		raise
	_note_shares(calendar, people, access, purpose)
	slot_cache.invalidate(calendar)


def settle_unclear_share(calendar: str, people: list[str], access: str, purpose: str):
	"""Job after a change SOGo didn't answer: where it was made after all, note that it was us. Without
	the note it would count as made in SOGo, and its owner couldn't take it back here."""
	time.sleep(SETTLE_AFTER)  # SOGo may still be at it; before the lock, so nobody waits for this
	_lock(calendar)
	try:
		found = sharing.list_shares(calendar, timeout=SETTLE_TIMEOUT)
	except CalDAVError as error:
		frappe.log_error(title="Calendar: unclear share not settled", message=f"{calendar}: {error}")
		return
	made = [person for person in people if set(found.get(person, ["?"])) == set(sharing.ROLES[access])]
	_note_shares(calendar, made, access, purpose)
	slot_cache.invalidate(calendar)


def _note_shares(calendar: str, people: list[str], access: str, purpose: str):
	if not people:
		return
	parent = _connection(calendar, "name")
	frappe.db.delete(SHARE, {"parent": parent, "shared_with": ["in", people]})
	for person in people:
		frappe.get_doc(
			{
				"doctype": SHARE,
				"parenttype": CONNECTION,
				"parentfield": "shares",
				"parent": parent,
				"shared_with": person,
				"roles": " ".join(sharing.ROLES[access]),
				"set_for": purpose,
			}
		).insert(ignore_permissions=True)


def _notes(calendar: str) -> dict[str, frappe._dict]:
	"""What we last set, by person."""
	rows = frappe.get_all(
		SHARE,
		filters={"parenttype": CONNECTION, "parent": _connection(calendar, "name") or ""},
		fields=["shared_with", "roles", "set_for"],
	)
	return {row.shared_with: row for row in rows}


def _is_ours(note, roles: list[str] | None) -> bool:
	"""Whether a share is still as we set it. Changed in SOGo since, it is the owner's own."""
	return bool(note) and roles is not None and set((note.roles or "").split()) == set(roles)


def _connection(calendar: str, field: str):
	return frappe.db.get_value(CONNECTION, {"user": calendar}, field)


def _lock(*calendars: str):
	"""One change at a time per calendar. Always in the same order, so two people asking each other
	don't wait for one another."""
	for calendar in sorted(set(calendars)):
		frappe.db.get_value(CONNECTION, {"user": calendar}, "name", for_update=True)


@contextmanager
def _explain_errors():
	"""SOGo's errors as messages for the person who clicked."""
	try:
		yield
	except CalendarNotConnected:
		frappe.throw(_("Your calendar is not connected. Connect it in My Calendar first."))
	except SharingRefused:
		frappe.throw(_("SOGo refused to change who sees this calendar. Nothing was changed."))
	except SharingUnclear:
		frappe.throw(
			_("Mailcow did not answer, so it is unclear whether this was changed. Please check the list."),
			SharingUnclear,
		)
	except CalendarUnavailable:
		frappe.throw(_("Mailcow is not answering. Please try again later."))


# --- people and rows ------------------------------------------------------------------------------


def _colleagues(of: str | None = None) -> list[frappe._dict]:
	"""Everyone with an active Employee and an enabled System User, except `of` (default: me), by name.
	`connected`: there is a DAV password, which is also how we know that the mailbox exists."""
	employee, user, connection = DocType("Employee"), DocType("User"), DocType(CONNECTION)
	rows = (
		frappe.qb.from_(employee)
		.join(user)
		.on(user.name == employee.user_id)
		.left_join(connection)
		.on(connection.user == user.name)
		.select(user.name.as_("calendar"), user.full_name, user.user_image.as_("image"), connection.name)
		.distinct()
		.where((employee.status == "Active") & (user.enabled == 1) & (user.user_type == "System User"))
		.where(user.name != (of or frappe.session.user))
		.orderby(user.full_name)
	).run(as_dict=True)
	for row in rows:
		row.connected = bool(row.pop("name"))
	return rows


def _connected_colleagues(calendar: str) -> set[str]:
	"""Mailboxes of the colleagues of a calendar's owner."""
	return {colleague.calendar for colleague in _colleagues(calendar) if colleague.connected}


def _share_rows(calendar: str, found: dict[str, list[str]]) -> list[dict]:
	"""The people with a share of their own, those the owner chose first, then by name."""
	notes = _notes(calendar)
	people = {
		person: roles
		for person, roles in found.items()
		if person != EVERYONE and (sharing.level(roles) != NONE or sharing.may_change(roles))
	}
	users = _users(people)
	rows = [_row(person, roles, notes.get(person), users) for person, roles in people.items()]
	return sorted(rows, key=lambda row: (row["set_by"] == "busy_times", row["full_name"].lower()))


def _share_row(calendar: str, person: str, roles: list[str] | None = None) -> dict | None:
	"""One person's row. Without `roles`: as we have just set it."""
	note = _notes(calendar).get(person)
	if roles is None:
		roles = (note.roles or "").split()
	return _row(person, roles, note, _users([person])) if sharing.level(roles) != NONE else None


def _row(person: str, roles: list[str], note, users: dict) -> dict:
	set_by = "sogo"
	if _is_ours(note, roles):
		set_by = "busy_times" if note.set_for == FOR_BUSY_TIMES else "request"
	return {
		**_person(person, users),
		"level": sharing.level(roles),
		"may_change": sharing.may_change(roles),
		"set_by": set_by,
	}


def _open_requests() -> list[dict]:
	"""Requests I have to answer, oldest first."""
	rows = frappe.get_all(
		REQUEST,
		filters={"calendar": ["in", calendars_decided_by(frappe.session.user)], "status": "Requested"},
		fields=["name", "requested_by", "reason"],
		order_by="creation asc",
	)
	users = _users([row.requested_by for row in rows])
	return [
		{"name": row.name, "reason": row.reason or "", **_person(row.requested_by, users)} for row in rows
	]


def _users(names) -> dict[str, frappe._dict]:
	names = list(names)
	if not names:
		return {}
	rows = frappe.get_all("User", filters={"name": ["in", names]}, fields=["name", "full_name", "user_image"])
	return {row.name: row for row in rows}


def _person(name: str, users: dict) -> dict:
	"""A mailbox in SOGo can also belong to nobody in ERPNext; then its address is the name."""
	user = users.get(name) or {}
	return {
		"person": name,
		"full_name": user.get("full_name") or name,
		"image": user.get("user_image") or "",
	}


def _full_name(user: str) -> str:
	return frappe.db.get_value("User", user, "full_name") or user


# --- requests -------------------------------------------------------------------------------------


def _find_request(calendar: str, person: str) -> str | None:
	"""The open request. A locking read, so it also sees one that was made a moment ago."""
	filters = {"calendar": calendar, "requested_by": person, "status": "Requested"}
	return frappe.db.get_value(REQUEST, filters, "name", for_update=True)


def _language(user: str) -> str | None:
	return frappe.db.get_value("User", user, "language")


def _make_todo(request, user: str):
	"""Without the reason: ToDos are open to more people than the request, which shows it."""
	lang = _language(user)
	text = _("{0} asks to see your calendar.", lang=lang).format(_full_name(request.requested_by))
	link = f'<a href="{SHARING_PAGE}">{_("Decide in My Calendar", lang=lang)}</a>'
	frappe.get_doc(
		{
			"doctype": "ToDo",
			"allocated_to": user,
			"assigned_by": request.requested_by,
			"reference_type": REQUEST,
			"reference_name": request.name,
			"description": f"<p>{escape_html(text)}</p><p>{link}</p>",
			"priority": "Medium",
		}
	).insert(ignore_permissions=True)


def _close_todos(request: str):
	filters = {"reference_type": REQUEST, "reference_name": request, "status": "Open"}
	for name in frappe.get_all("ToDo", filters, pluck="name"):
		todo = frappe.get_doc("ToDo", name)
		todo.status = "Closed"
		todo.save(ignore_permissions=True)


def _notify(request, users: list[str], message: str):
	"""Tell people in their language. `message` has {0} for my name; it never repeats the reason."""
	from frappe.desk.doctype.notification_log.notification_log import make_notification_logs

	for user in users:
		subject = _(message, lang=_language(user)).format(escape_html(_full_name(frappe.session.user)))
		notification = {
			"type": "Alert",
			"subject": subject,
			"from_user": frappe.session.user,
			"document_type": REQUEST,
			"document_name": request.name,
			"link": SHARING_PAGE,
		}
		make_notification_logs(frappe._dict(notification), [user])
