# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Short-lived cache of SOGo calendar slots (milestone 68, Phase 0).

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
	key = _key(email, start, end, viewer)
	if not refresh:
		# expires=True: a miss must not be remembered in frappe.local.cache, or the value set
		# right after it would stay invisible for the rest of the request
		cached = frappe.cache.get_value(key, expires=True)
		if cached is not None:
			return cached
	result = {"slots": read_slots(email, viewer, start, end, timeout=timeout), "read_at": time.time()}
	frappe.cache.set_value(key, result, expires_in_sec=TTL_SECONDS)
	return result


def invalidate(email: str | None) -> None:
	"""Forget every cached range of one calendar, for all viewers."""
	if email:
		frappe.cache.delete_keys(f"{PREFIX}:{email}:")
