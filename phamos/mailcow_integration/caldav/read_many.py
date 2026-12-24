# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Several people's calendars read side by side, always with the viewer's login (#2481).

`sync_event.read_slots` asks for one calendar and waits for it. Ten people one after another would
take ten times as long, and one slow mailbox would hold up the rest. Here the requests run in
threads, at most `PARALLEL` at a time, and each calendar is handed over as soon as it is complete.
Nothing here is whitelisted and nothing is cached; `phamos.api.people_calendars` does both.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import NamedTuple

from frappe import _

from . import sharing, sync_event
from .cancellable import CancellableSession
from .client import (
	CalendarNotConnected,
	CalendarNotShared,
	CalendarUnavailable,
	dav_password,
	settings,
)


# Requests at a time for one viewer; each calendar needs two.
PARALLEL = 8
TIMEOUT = 15


class Reading(NamedTuple):
	"""What came back for one calendar."""

	slots: list[dict] | None  # as `read_slots` returns them, None with an `error`
	roles: list[str] | None  # my rights there, None when SOGo didn't say
	error: CalendarUnavailable | None


def read_many(
	calendars: list[str], viewer: str, start: str, end: str, timeout: float = TIMEOUT
) -> Iterator[tuple[str, Reading]]:
	"""Yield (calendar, Reading) in the order the answers arrive, all within `timeout` seconds.

	`start` and `end` are ISO strings. One calendar's error never stops the others.
	"""
	if not calendars:
		return
	password = dav_password(viewer)
	base_url = (settings().base_url or "").rstrip("/")
	if not password or not base_url:
		error = (
			CalendarUnavailable(_("Mailcow Settings have no Base URL."))
			if password
			else CalendarNotConnected(_("Missing DAV password for {0}").format(viewer))
		)
		yield from ((calendar, Reading(None, None, error)) for calendar in calendars)
		return

	deadline = time.monotonic() + timeout
	pool = ThreadPoolExecutor(max_workers=min(PARALLEL, 2 * len(calendars)))
	sessions = []

	def send(question, *args):
		sessions.append(CancellableSession())  # one for each request, so that each can be ended
		return pool.submit(_in_session, sessions[-1], question, *args)

	try:
		sent = {}
		for calendar in calendars:
			url = f"{base_url}/SOGo/dav/{calendar}/Calendar/personal/"
			sent[calendar] = (
				send(sync_event.send_report, url, (viewer, password), start, end, timeout),
				send(sharing.ask_my_roles, url, (viewer, password), timeout),
			)
		while sent:
			open_requests = [request for pair in sent.values() for request in pair if not request.done()]
			wait(open_requests, timeout=max(deadline - time.monotonic(), 0), return_when=FIRST_COMPLETED)
			late = time.monotonic() >= deadline
			for calendar, (report, roles) in list(sent.items()):
				if late or (report.done() and roles.done()):
					del sent[calendar]
					yield calendar, _reading(report, roles, viewer, start, end)
	finally:
		pool.shutdown(wait=False, cancel_futures=True)
		for session in sessions:
			session.cancel()  # ends the requests that are still waiting, and with them their threads


def _in_session(session, question, *args):
	with session:
		return question(session, *args)


def _reading(report, roles, viewer: str, start: str, end: str) -> Reading:
	"""The two answers of one calendar put together."""
	try:
		mine, no_answer = sharing.my_roles(roles, viewer)
		if mine is not None and sharing.level(mine) == sharing.NONE:
			raise CalendarNotShared(_("This calendar is not shared with you in SOGo."))
		slots = sync_event.slots_of_report(report, viewer, start, end)
		if not slots and mine is None:
			# an empty answer can also mean that I have no right to see anything
			raise no_answer
	except CalendarNotShared as error:
		return Reading(None, [], error)
	except CalendarUnavailable as error:
		return Reading(None, None, error)
	return Reading(slots, mine, None)
