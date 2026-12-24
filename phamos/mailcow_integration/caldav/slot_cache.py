# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Short-lived cache of SOGo calendar slots (milestone 68, Phase 0) and of my rights to see them (#2480).

Reading a calendar costs a CalDAV REPORT round trip, and week navigation hits the same ranges again
and again, so the result is kept for five minutes per calendar, viewer and range. The viewer is part
of the key because SOGo answers each person differently (#2477): one person's copy never reaches
another. Every push or delete through the Event sync drops the calendar's entries, so a change made
in ERPNext is visible on the next read.
"""

from __future__ import annotations

import time

import frappe


PREFIX = "phamos_sogo_slots"
TTL_SECONDS = 300
# Notes beside the slots (#2481), see `note`
LOADING = "loading"


def _key(email: str, start: str, end: str, viewer: str | None = None) -> str:
	return f"{PREFIX}:{email}:{viewer or email}:{start}:{end}"


def get_slots(email: str, start: str, end: str, timeout: int = 8, refresh: bool = False) -> list[dict]:
	"""Slots of `email`'s SOGo calendar between `start` and `end` (ISO strings), read with the
	session user's own login. `refresh` skips the cached copy."""
	return read(email, start, end, timeout=timeout, refresh=refresh)["slots"]


def read(email: str, start: str, end: str, timeout: int = 8, refresh: bool = False) -> dict:
	"""Like `get_slots`, with the time of the read: {"slots": [...], "read_at": Unix time}."""
	from .sync_event import organizer_email, read_slots

	viewer = organizer_email()
	cached = None if refresh else peek(email, viewer, start, end)
	if cached is not None:
		return cached
	return store(email, viewer, start, end, read_slots(email, viewer, start, end, timeout=timeout))


def peek(email: str, viewer: str, start: str, end: str) -> dict | None:
	"""The copy `read` would return, without ever asking Mailcow."""
	return _get(_key(email, start, end, viewer))


def store(email: str, viewer: str, start: str, end: str, slots: list[dict]) -> dict:
	"""Keep slots that were read with the viewer's login."""
	result = {"slots": slots, "read_at": time.time()}
	frappe.cache.set_value(_key(email, start, end, viewer), result, expires_in_sec=TTL_SECONDS)
	return result


def note(email: str, viewer: str, start: str, end: str) -> str | None:
	"""Why there may be no copy (#2481): LOADING, or the `reason` of a read that has just failed."""
	return _get(_key(email, start, end, viewer) + ":note")


def set_note(email: str, viewer: str, start: str, end: str, text: str | None, seconds: int = 60) -> None:
	key = _key(email, start, end, viewer) + ":note"
	if text:
		frappe.cache.set_value(key, text, expires_in_sec=seconds)
	else:
		frappe.cache.delete_value(key)


def _get(key: str):
	# expires=True: a miss must not be remembered in frappe.local.cache, or the value set right after
	# it would stay invisible for the rest of the request
	return frappe.cache.get_value(key, expires=True)


def read_my_roles(calendars: list[str], viewer: str, refresh: bool = False) -> dict[str, list[str] | None]:
	"""`sharing.read_my_roles` with the same five-minute copy. None (no answer) is not kept."""
	from .sharing import read_my_roles as ask_sogo

	roles = {} if refresh else peek_my_roles(calendars, viewer)
	missing = [calendar for calendar in calendars if calendar not in roles]
	for calendar, found in (ask_sogo(missing, viewer) if missing else {}).items():
		roles[calendar] = found
		store_my_roles(calendar, viewer, found)
	return roles


def peek_my_roles(calendars: list[str], viewer: str) -> dict[str, list[str]]:
	"""The rights that are in the cache, without ever asking Mailcow."""
	cached = {calendar: _get(_roles_key(calendar, viewer)) for calendar in calendars}
	return {calendar: roles for calendar, roles in cached.items() if roles is not None}


def store_my_roles(calendar: str, viewer: str, roles: list[str] | None) -> None:
	if roles is not None:
		frappe.cache.set_value(_roles_key(calendar, viewer), roles, expires_in_sec=TTL_SECONDS)


def _roles_key(calendar: str, viewer: str) -> str:
	return f"{PREFIX}:{calendar}:{viewer}:roles"


def invalidate(email: str | None) -> None:
	"""Forget every cached range of one calendar and the rights to see it, for all viewers."""
	if email:
		frappe.cache.delete_keys(f"{PREFIX}:{email}:")
