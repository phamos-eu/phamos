# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Who may see a SOGo calendar: read and set its shares (#2480).

SOGo keeps the rights. It answers an `acl-query`, a POST to the calendar's own address: the owner's
login may list and set shares, everyone else reads only their own rights. No rules here and nothing
whitelisted; `phamos.api.calendar_access` decides who may do what. The owner's login is used for
sharing only, never to read appointments for somebody else.

What SOGo does (its source: SOGoObject.m, SOGoGCSFolder.m):

- Someone without an entry of their own gets the rights of the "<default>" entry ("any authenticated
  user" in SOGo), and without that one the server's default. Mailcow ships with a default that shows
  everyone all normal appointments. An entry of one's own replaces both.
- `set-roles` without roles stores an entry "None": this person sees nothing, whatever the default.
  That is how we take access away. `remove-user` would bring the default back, and it sends the
  colleague a mail.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait
from xml.etree import ElementTree
from xml.sax.saxutils import quoteattr

import frappe
import requests
from frappe import _

from .cancellable import CancellableSession
from .client import (
	CalendarNotConnected,
	CalendarNotShared,
	CalendarSlow,
	CalendarUnavailable,
	SharingRefused,
	SharingUnclear,
	dav_password,
	settings,
)


# Seconds for one step; questions of one step run side by side.
TIMEOUT = 5
PARALLEL = 8

EVERYONE = "<default>"
NOTHING = "None"
DETAILS, BUSY, NONE = "details", "busy", "none"

# What each access means in SOGo, per class of appointment.
ROLES = {
	DETAILS: ("PublicViewer", "ConfidentialDAndTViewer", "PrivateDAndTViewer"),
	BUSY: ("PublicDAndTViewer", "ConfidentialDAndTViewer", "PrivateDAndTViewer"),
	NONE: (),
}
CLASSES = ("Public", "Confidential", "Private")
IN_FULL = ("Viewer", "Responder", "Modifier")
CHANGES = ("Responder", "Modifier", "ObjectCreator", "ObjectEraser", "ObjectEditor")


# --- what rights mean -----------------------------------------------------------------------------


def level(roles) -> str:
	"""DETAILS when normal appointments show in full, BUSY when anything shows, else NONE."""
	if any(f"Public{right}" in roles for right in IN_FULL):
		return DETAILS
	return BUSY if any(_sees(roles, klass) for klass in CLASSES) else NONE


def is_complete(roles) -> bool:
	"""Whether every appointment shows at least as busy. SOGo leaves out a class that isn't shared,
	so without this a gap in the calendar doesn't mean the person is free."""
	return all(_sees(roles, klass) for klass in CLASSES)


def may_change(roles) -> bool:
	"""Whether the person may answer, change, add or delete appointments."""
	return any(role.endswith(CHANGES) for role in roles)


def _sees(roles, klass: str) -> bool:
	return any(f"{klass}{right}" in roles for right in (*IN_FULL, "DAndTViewer"))


# --- asking SOGo ----------------------------------------------------------------------------------


def list_shares(calendar: str, timeout: float | None = None) -> dict[str, list[str]]:
	"""Everyone with an entry in this calendar's sharing and their roles, with the owner's login.
	EVERYONE is always in it and stands for all who have no entry of their own."""
	users = _ask(calendar, [(calendar, '<user-list params="nocn,noemail"/>')], timeout=timeout)[0]
	people = [element.text for element in users.iterfind("user/id") if element.text]
	return read_roles(calendar, [EVERYONE, *people], timeout)


def read_roles(calendar: str, people: list[str], timeout: float | None = None) -> dict[str, list[str]]:
	"""The rights these people have in effect, with the owner's login."""
	answers = _ask(calendar, [(calendar, _roles_of(person)) for person in people], timeout=timeout)
	return {person: _names(answer) for person, answer in zip(people, answers, strict=True)}


def read_my_roles(
	calendars: list[str], viewer: str, timeout: float | None = None
) -> dict[str, list[str] | None]:
	"""My own rights in other people's calendars, with my login. None: SOGo gave no answer."""
	questions = [(calendar, _roles_of(viewer)) for calendar in calendars]
	answers = _ask(viewer, questions, keep_errors=True, timeout=timeout)
	return {calendar: _my_names(answer) for calendar, answer in zip(calendars, answers, strict=True)}


def ask_my_roles(session, url: str, auth: tuple[str, str], timeout: float):
	"""The question of `read_my_roles` for one calendar's address, to run in a thread (#2481)."""
	return _post(session, url, auth, _roles_of(auth[0]), timeout)


def my_roles(request, viewer: str) -> tuple[list[str] | None, CalendarUnavailable | None]:
	"""What the Future of `ask_my_roles` has brought: my rights, or None and why there is no answer."""
	answer = _answer(request, viewer)
	if isinstance(answer, CalendarNotConnected):
		raise answer
	roles = _my_names(answer)
	return roles, answer if roles is None else None


def set_roles(calendar: str, people: list[str], roles) -> None:
	"""Give these people exactly these roles, with the owner's login. No roles: they see nothing.
	SOGo sends no mails about it.

	Raises SharingUnclear when SOGo's answer doesn't say whether it was done. It may even do it later:
	hanging up doesn't take the request back.
	"""
	if not people:
		return
	names = "".join(f"<{role}/>" for role in roles)
	command = f"<set-roles users={quoteattr(','.join(people))}>{names}</set-roles>"
	answer = _ask(calendar, [(calendar, command)], keep_errors=True)[0]
	if isinstance(answer, CalendarNotShared | SharingRefused):
		raise answer
	if isinstance(answer, Exception):
		raise SharingUnclear(_("Mailcow did not answer, so it is unclear whether the share was changed."))


def _roles_of(person: str) -> str:
	return f"<roles user={quoteattr(person)}/>"


def _my_names(answer) -> list[str] | None:
	if isinstance(answer, CalendarNotShared):
		return []
	return None if isinstance(answer, Exception) else _names(answer)


def _names(answer) -> list[str]:
	"""Role names of an answer. "Authenticated" only says that the person can log in."""
	return [element.tag for element in answer if element.tag not in (NOTHING, "Authenticated")]


def _ask(
	login: str, questions: list[tuple[str, str]], keep_errors=False, timeout: float | None = None
) -> list:
	"""Send (calendar, command) pairs side by side with one login; the answers' XML in that order.

	Raises the first error, or returns errors in place of their answers with `keep_errors`. A login
	that Mailcow doesn't accept always raises CalendarNotConnected.
	"""
	if not questions:
		return []
	timeout = timeout or TIMEOUT
	password = dav_password(login)
	if not password:
		raise CalendarNotConnected(_("Missing DAV password for {0}").format(login))
	base_url = (settings().base_url or "").rstrip("/")
	if not base_url:
		raise CalendarUnavailable(_("Mailcow Settings have no Base URL."))

	pool = ThreadPoolExecutor(max_workers=min(PARALLEL, len(questions)))
	sessions = [CancellableSession() for _question in questions]
	try:
		requests_sent = [
			pool.submit(
				session.run,
				_post,
				f"{base_url}/SOGo/dav/{calendar}/Calendar/personal/",
				(login, password),
				command,
				timeout,
			)
			for session, (calendar, command) in zip(sessions, questions, strict=True)
		]
		wait(requests_sent, timeout=timeout)
		answers = [_answer(request, login) for request in requests_sent]
	finally:
		pool.shutdown(wait=False, cancel_futures=True)
		for session in sessions:
			session.cancel()  # what is late ends here, and its thread with it
	for answer in answers:
		if isinstance(answer, CalendarNotConnected) or (isinstance(answer, Exception) and not keep_errors):
			raise answer
	return answers


def _post(session, url: str, auth: tuple[str, str], command: str, timeout: float):
	"""One request. Runs in a thread of its own, so nothing of frappe may be used here."""
	return session.post(
		url,
		auth=auth,
		headers={"Content-Type": "application/xml; charset=utf-8"},
		data=(
			'<?xml version="1.0" encoding="utf-8"?>'
			f'<acl-query xmlns="urn:inverse:params:xml:ns:inverse-dav">{command}</acl-query>'
		).encode(),
		timeout=timeout,
		allow_redirects=False,
	)


def _answer(request, login: str):
	"""The XML of an answer (empty for 204), or the error it stands for."""
	if not request.done() or request.cancelled() or isinstance(request.exception(), requests.Timeout):
		return CalendarSlow(_("Mailcow did not answer in time."))
	if request.exception():
		error = request.exception()
		_log(f"{type(error).__name__}: {error}")
		return CalendarUnavailable(_("Could not connect to Mailcow CalDAV."))
	response = request.result()
	if response.status_code == 204:
		return ElementTree.Element("empty")
	if response.status_code == 207:
		try:
			return ElementTree.fromstring(response.content)
		except ElementTree.ParseError:
			return CalendarUnavailable(_("Invalid XML returned by Mailcow."))
	if response.status_code == 401:
		return CalendarNotConnected(_("Mailcow no longer accepts the DAV password of {0}").format(login))
	if response.status_code in (403, 404):
		return CalendarNotShared(_("This calendar is not shared with you in SOGo."))
	_log(f"HTTP {response.status_code}")
	if response.status_code == 400:
		return SharingRefused(_("SOGo refused to change who sees this calendar."))
	return CalendarUnavailable(_("SOGo answered with an error: {0}").format(response.status_code))


def _log(message: str):
	# deferred: the click that failed is rolled back, and the entry would go with it
	frappe.log_error(title="SOGo sharing request failed", message=message, defer_insert=True)
