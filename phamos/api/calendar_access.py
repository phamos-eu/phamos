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

The pages that show other people's calendars read them through `people_calendars` (#2481).

Teams and departments with a mailbox have a calendar too (#2482, `group_calendars`). Its members see it
without asking: we share it with them when they join and take that share back when they leave. Everybody
else asks, and the lead decides. The mailbox's own login only sets shares, it never shows appointments.
"""

from __future__ import annotations

import time
from contextlib import contextmanager

import frappe
from frappe import _
from frappe.query_builder import DocType
from frappe.utils import add_days, cint, escape_html, now_datetime

from phamos.api import group_calendars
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
FOR_REQUEST, FOR_BUSY_TIMES, FOR_MEMBERSHIP = "Request", "Busy Times", "Membership"
SET_BY = {FOR_REQUEST: "request", FOR_BUSY_TIMES: "busy_times", FOR_MEMBERSHIP: "membership"}

REASON_LENGTH = 500
# Days until a request is deleted: after the decision, or after it was made if nobody decides
KEEP_REQUEST_DAYS = 180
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
	"""Calendars whose requests this user answers: their own, and those of teams and departments."""
	return [user, *group_calendars.decided_by(user)]


def _deciders(calendar: str) -> list[str]:
	"""Users who answer requests for a calendar, the other way round."""
	group = group_calendars.mailboxes().get(calendar)
	return sorted(group_calendars.deciders(group)) if group else [calendar]


# --- endpoints ------------------------------------------------------------------------------------


@frappe.whitelist()
def my_access(refresh: int = 0) -> dict:
	"""Who sees my calendar and whose calendars I see, both as SOGo says.

	Returns:
		dict:
		- `reason`: why my own shares are missing ("not_connected", "slow", "down"), or None
		- `requests`: open ones for me to answer: name, person, full_name, image, reason, and
		  `calendar_name`: the team or department it is about, "" for my own calendar
		- `everyone`: level of all who have no share of their own
		- `shares`: person, full_name, image, level ("details", "busy"), may_change, set_by
		  ("request", "busy_times", "membership" or "sogo")
		- `groups`: calendars of teams and departments I decide about, with the `shares` that were
		  approved here: calendar, full_name, shares
		- `share_busy_times`: my switch "All colleagues can see when I'm busy"
		- `calendars`: everybody else's, see `get_levels` and `shared_calendars`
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

	calendars = shared_calendars()
	connected = [c.calendar for c in calendars if c.connected]
	# no point in waiting for a Mailcow that has just not answered
	levels = {} if reason else get_levels(connected, refresh=bool(cint(refresh)))
	unknown = {"level": None, "complete": False, "requested": False}
	return {
		"reason": reason,
		"requests": _open_requests(),
		"everyone": everyone,
		"shares": shares,
		"share_busy_times": bool(_connection(mailbox, "share_busy_times")),
		"groups": _groups_i_decide(),
		"calendars": [{**c, **levels.get(c.calendar, unknown)} for c in calendars],
		"sogo_url": _sogo_url(mailbox),
	}


@frappe.whitelist(methods=["POST"])
def ask(calendar: str, reason: str = "", show_mine: int = 0) -> dict:
	"""Ask a colleague, or whoever decides for a team or department, to share a calendar with me or to
	show more than busy times. Who decides themselves sees it at once.

	Args:
		calendar: the mailbox.
		reason: optional, they see it with the request.
		show_mine: 1 also shows a colleague mine, as if they had asked and I had approved. A team has
			nobody to show it to.

	Returns:
		dict: `requested`: False when I decide myself and see it now; `share`: the colleague's row in my
		list (see `my_access`) or None.
	"""
	mailbox = require_colleagues_calendars()
	colleague = next((c for c in shared_calendars() if c.calendar == calendar), None)
	if not colleague:
		frappe.throw(_("There is no calendar to ask for."))
	if not colleague.connected:
		if colleague.kind:
			_throw_no_password(colleague.full_name)
		frappe.throw(_("{0} has not connected their calendar yet.").format(colleague.full_name))
	deciders = _deciders(calendar)
	if not deciders:
		frappe.throw(_("Nobody decides about the calendar of {0} yet.").format(colleague.full_name))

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
	)
	if mailbox in deciders:
		# kept all the same: it says who gave themselves access, and when
		request.update({"status": "Approved", "decided_by": mailbox, "decided_on": now_datetime()})
		request.insert(ignore_permissions=True)
		_give(calendar, mailbox, DETAILS)
		return {"requested": False, "share": None}
	request.insert(ignore_permissions=True)
	for user in deciders:
		_make_todo(request, user, colleague.full_name if colleague.kind else "")
	_notify(request, deciders, "asks")
	# last: SOGo can't be rolled back
	share = _give(mailbox, calendar, DETAILS) if cint(show_mine) and not colleague.kind else None
	return {"requested": True, "share": share}


@frappe.whitelist(methods=["POST"])
def decide(request: str, decision: str) -> dict:
	"""Answer a request for my calendar, or for that of a team or department I decide about.

	Args:
		request: name of the Calendar Access Request.
		decision: "details" shows normal appointments in full, private and confidential ones as
			busy; "busy" shows date and time only; "decline" shows nothing new.

	Returns:
		dict: `status`, and `share`: the person's row in the list of this calendar (see `my_access`)
		or None.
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
		_notify(doc, [doc.requested_by], "decline")
		return {"status": doc.status, "share": None}
	if not frappe.db.get_value("User", doc.requested_by, "enabled"):
		frappe.throw(_("This person can no longer log in. Please decline the request."))
	_notify(doc, [doc.requested_by], decision)
	# last: SOGo can't be rolled back. When it refuses, everything above is, and the request stays open
	return {"status": doc.status, "share": _give(calendar, doc.requested_by, decision)}


@frappe.whitelist(methods=["POST"])
def withdraw(person: str, calendar: str = "") -> dict:
	"""Take back access that was given here, to my calendar or to one I decide about.

	A share made or changed in SOGo is refused: it is changed there. While "All colleagues can see
	when I'm busy" is on, a colleague goes back to busy times. Members of a team keep seeing its calendar.

	Returns:
		dict: `share`: the person's new row in the list of this calendar (see `my_access`), None when
		they see nothing.
	"""
	mailbox = require_colleagues_calendars()
	calendar = calendar or mailbox
	if calendar not in calendars_decided_by(frappe.session.user):
		frappe.throw(_("Only the owner of the calendar can decide."), frappe.PermissionError)
	_lock(calendar)
	if person in _members(calendar):
		frappe.throw(_("{0} is a member and sees this calendar anyway.").format(_full_name(person)))
	with _explain_errors(calendar):
		roles = sharing.read_roles(calendar, [person])[person]
		if sharing.level(roles) == NONE:
			return {"share": None}
		if not _is_ours(_notes(calendar).get(person), roles):
			frappe.throw(_("This share was made or changed in SOGo. Please change it there."))
		access, purpose = NONE, FOR_REQUEST
		if _connection(calendar, "share_busy_times") and person in _connected_colleagues(calendar):
			access, purpose = BUSY, FOR_BUSY_TIMES
		_set_access(calendar, [person], access, purpose)
	return {"share": _share_row(calendar, person)}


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


def update_member_shares():
	"""Daily: the calendars of teams and departments follow who joined and left, also where a job after
	a change got lost, and mailboxes that no longer belong to any team."""
	if not is_switched_on():
		return
	calendars = {calendar for calendar, group in group_calendars.mailboxes().items() if group.connected}
	filters = {"parenttype": CONNECTION, "set_for": FOR_MEMBERSHIP, "roles": ["!=", ""]}
	noted = frappe.get_all(SHARE, filters, pluck="parent", distinct=True)
	if noted:
		names = frappe.get_all(CONNECTION, {"name": ["in", noted]}, pluck="user")
		calendars.update(user.lower() for user in names)
	for calendar in sorted(calendars):
		frappe.enqueue(
			"phamos.api.calendar_access.update_member_shares_of",
			calendar=calendar,
			now=frappe.flags.in_test,
		)


def update_member_shares_of(calendar: str):
	"""Bring the shares of a team's or department's calendar in line with its members."""
	_lock(calendar)
	if not is_switched_on() or not _connection(calendar, "name"):
		return
	try:
		_set_member_shares(calendar)
	except CalDAVError as error:
		frappe.log_error(title="Calendar: shares of members failed", message=f"{calendar}: {error}")


def on_settings_update(doc, method=None):
	"""Mailcow Settings: with the switch turned on, members don't wait for the daily job."""
	if cint(doc.show_colleagues_calendars) and doc.has_value_changed("show_colleagues_calendars"):
		frappe.enqueue("phamos.api.calendar_access.update_member_shares", enqueue_after_commit=True)


def delete_old_requests():
	"""Daily: requests go after 180 days, with their ToDos and notifications. An unanswered one can be
	asked again then."""
	before = add_days(now_datetime(), -KEEP_REQUEST_DAYS)
	decided = {"status": ["!=", "Requested"], "decided_on": ["<", before]}
	unanswered = {"status": "Requested", "creation": ["<", before]}
	for filters in (decided, unanswered):
		for name in frappe.get_all(REQUEST, filters, pluck="name"):
			_delete_request(name)


# --- changing shares ------------------------------------------------------------------------------


def _give(calendar: str, person: str, access: str) -> dict:
	"""Let a person see a calendar after its owner said so. Returns their row in the owner's list."""
	with _explain_errors(calendar):
		roles = sharing.read_roles(calendar, [person])[person]
		order = (NONE, BUSY, DETAILS)
		sees_enough = order.index(sharing.level(roles)) >= order.index(access)
		note = _notes(calendar).get(person)
		if sees_enough and (not _is_ours(note, roles) or note.set_for == FOR_MEMBERSHIP):
			return _share_row(calendar, person, roles)  # through SOGo or as a member, which stays as it is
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


def _set_member_shares(calendar: str):
	"""Members of the team or department see its calendar like after an approval. Who left goes back to
	what a request had given them before, usually nothing. As in `_set_busy_times`, an entry that was
	made or changed in SOGo is left alone."""
	members = _members(calendar)
	found = sharing.list_shares(calendar)
	notes = _notes(calendar)

	def ours(person):
		return _is_ours(notes.get(person), found.get(person))

	add = [
		person
		for person in sorted(members & _with_password(members))
		if sharing.level(found.get(person, found[EVERYONE])) != DETAILS
		and (person not in found or ours(person))
	]
	take = [
		person
		for person, note in notes.items()
		if note.set_for == FOR_MEMBERSHIP and note.roles and person not in members and ours(person)
	]
	# first: an error with the others must not leave somebody with access they no longer have
	for access in (NONE, BUSY, DETAILS):
		people = [person for person in take if (notes[person].before_membership or NONE) == access]
		_set_access(calendar, people, access, FOR_REQUEST)
	_set_access(calendar, add, DETAILS, FOR_MEMBERSHIP)
	for person in add:
		if request := _find_request(calendar, person):
			_delete_request(request)  # nothing left to decide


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
	notes = _notes(calendar)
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
				"before_membership": _approved(notes.get(person)) if purpose == FOR_MEMBERSHIP else "",
			}
		).insert(ignore_permissions=True)


def _approved(note) -> str:
	"""What a request has given a person, whether or not they joined the team since."""
	if not note:
		return ""
	if note.set_for == FOR_MEMBERSHIP:
		return note.before_membership or ""
	level = sharing.level((note.roles or "").split())
	return level if note.set_for == FOR_REQUEST and level != NONE else ""


def _notes(calendar: str) -> dict[str, frappe._dict]:
	"""What we last set, by person."""
	rows = frappe.get_all(
		SHARE,
		filters={"parenttype": CONNECTION, "parent": _connection(calendar, "name") or ""},
		fields=["shared_with", "roles", "set_for", "before_membership"],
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
def _explain_errors(calendar: str = ""):
	"""SOGo's errors as messages for the person who clicked. `calendar`: whose login was used, when it
	may be a team's."""
	try:
		yield
	except CalendarNotConnected:
		if name := _group_name(calendar):
			_throw_no_password(name)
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


def _throw_no_password(name: str):
	frappe.throw(
		_("The mailbox of {0} has no working DAV password. Please ask your administrator.").format(name)
	)


# --- people and rows ------------------------------------------------------------------------------


def shared_calendars() -> list[frappe._dict]:
	"""Calendars I can be shown or ask for: those of my own team and department, my colleagues', then the
	other teams'. Per calendar: calendar, full_name, image, connected, and kind: "Team", "Department" or
	"" for a person."""
	mine = group_calendars.of_member(frappe.session.user)
	groups = [
		frappe._dict({key: group[key] for key in ("calendar", "full_name", "kind", "connected")}, image="")
		for group in group_calendars.mailboxes().values()
	]
	groups.sort(key=lambda group: group.full_name.lower())
	people = [frappe._dict(person, kind="") for person in _colleagues()]
	return [
		*(group for group in groups if group.calendar in mine),
		*people,
		*(group for group in groups if group.calendar not in mine),
	]


def _members(calendar: str) -> set[str]:
	group = group_calendars.mailboxes().get(calendar)
	return group_calendars.members(group) if group else set()


def _with_password(people: set[str]) -> set[str]:
	"""Those of them with a DAV password, which is how we know that their mailbox exists."""
	return set(frappe.get_all(CONNECTION, {"user": ["in", list(people)]}, pluck="user")) if people else set()


def _group_name(calendar: str) -> str:
	"""Name of the team or department with this calendar, "" for a person's."""
	group = group_calendars.mailboxes().get(calendar)
	return group.full_name if group else ""


def _groups_i_decide() -> list[dict]:
	"""The calendars of teams and departments I decide about, with whom a request let in. From our notes:
	what was changed in SOGo since is noticed when it is withdrawn. Members are not listed, they see it
	anyway."""
	rows = []
	for calendar in group_calendars.decided_by(frappe.session.user):
		members = _members(calendar)
		people = {
			person: note
			for person, note in _notes(calendar).items()
			if note.set_for == FOR_REQUEST and note.roles and person not in members
		}
		users = _users(people)
		shares = [_row(person, note.roles.split(), note, users) for person, note in people.items()]
		shares.sort(key=lambda row: row["full_name"].lower())
		rows.append({"calendar": calendar, "full_name": _group_name(calendar), "shares": shares})
	return rows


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
	set_by = SET_BY[note.set_for] if _is_ours(note, roles) else "sogo"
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
		fields=["name", "calendar", "requested_by", "reason"],
		order_by="creation asc",
	)
	users = _users([row.requested_by for row in rows])
	names = {calendar: _group_name(calendar) for calendar in {row.calendar for row in rows}}
	return [
		{
			"name": row.name,
			"reason": row.reason or "",
			"calendar": row.calendar,
			"calendar_name": names[row.calendar],
			**_person(row.requested_by, users),
		}
		for row in rows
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


def _delete_request(name: str):
	"""With its ToDos and notifications. Permanently: "Deleted Document" would keep a copy."""
	frappe.delete_doc(REQUEST, name, ignore_permissions=True, force=True, delete_permanently=True)


def _language(user: str) -> str | None:
	return frappe.db.get_value("User", user, "language")


# What people are told: about a person's calendar, and about that of a team or department ({1}).
MESSAGES = {
	"asks": ("{0} asks to see your calendar.", "{0} asks to see the calendar of {1}."),
	"decline": (
		"{0} declined your request to see their calendar.",
		"{0} declined your request to see the calendar of {1}.",
	),
	DETAILS: ("{0} now shares their calendar with you.", "{0} now shares the calendar of {1} with you."),
	BUSY: ("{0} now shows you when they are busy.", "{0} now shows you when {1} is busy."),
}


def _message(key: str, name: str, group: str, lang: str | None) -> str:
	about_person, about_group = MESSAGES[key]
	return _(about_group if group else about_person, lang=lang).format(name, group)


def _make_todo(request, user: str, group: str):
	"""Without the reason: ToDos are open to more people than the request, which shows it."""
	lang = _language(user)
	text = _message("asks", _full_name(request.requested_by), group, lang)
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
	"""Tell people in their language, with a text of MESSAGES. It never repeats the reason."""
	from frappe.desk.doctype.notification_log.notification_log import make_notification_logs

	me, group = escape_html(_full_name(frappe.session.user)), escape_html(_group_name(request.calendar))
	for user in users:
		subject = _message(message, me, group, _language(user))
		notification = {
			"type": "Alert",
			"subject": subject,
			"from_user": frappe.session.user,
			"document_type": REQUEST,
			"document_name": request.name,
			"link": SHARING_PAGE,
		}
		make_notification_logs(frappe._dict(notification), [user])
