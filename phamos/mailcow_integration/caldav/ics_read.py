# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Calendar objects → the appointments that fall into a time range (#2479).

One calendar object (one UID, as SOGo stores it) holds the appointment itself and, for a repeating
one, a further VEVENT with RECURRENCE-ID for each date that was changed on its own. `slots_from_ics`
turns it into one entry per date. The repeat is counted in the wall-clock time of the appointment's
own time zone, so a meeting at 10:00 stays at 10:00 after the clocks change.

No request, no database: the caller passes the site's time zone.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

import pytz
from dateutil.rrule import rrulestr
from icalendar import Calendar


# A rule by the second or minute has no place in a calendar and would expand to millions of dates.
IGNORED_FREQUENCIES = ("SECONDLY", "MINUTELY")


def slots_from_ics(ics: str, start: datetime, end: datetime, site_tz) -> list[dict]:
	"""The appointments of one calendar object between `start` and `end` (timezone-aware).

	- A date moved on its own shows only at its new time; a date cancelled on its own not at all.
	- An appointment that is cancelled as a whole stays, marked `cancelled`.
	"""
	events = [c for c in Calendar.from_ical(ics).walk("VEVENT") if c.get("DTSTART")]
	single_dates = [e for e in events if e.get("RECURRENCE-ID")]
	replaced = {_utc(e["RECURRENCE-ID"].dt, site_tz) for e in single_dates}
	repeating = len(events) > 1 or any(e.get("RRULE") or e.get("RDATE") for e in events)

	slots = []
	for event in events:
		if event.get("RECURRENCE-ID"):
			if _text(event, "STATUS").upper() == "CANCELLED":
				continue
			periods = [_period(event, site_tz)]
		else:
			periods = _periods(event, start, end, site_tz, replaced)
		slots += [
			{**_slot(event, *period, site_tz), "repeating": repeating or bool(event.get("RECURRENCE-ID"))}
			for period in periods
			if overlaps(*period, start, end)
		]
	return slots


def overlaps(first: datetime, last: datetime, start: datetime, end: datetime) -> bool:
	"""Whether first to last touches the range. An end exactly at the range's start is outside, or an
	all-day entry would also show on the day after it."""
	return first < end and (last > start or first == last == start)


def expand(first: datetime, rule: str, start: datetime, end: datetime, duration: timedelta) -> list[datetime]:
	"""Local start times of a repeat, for the dates that can touch the range.

	`first` is naive local time; `start` and `end` are naive too and get a day of room on both
	sides, the caller checks the exact overlap. The first date always counts, also when the rule
	leaves it out (#1991, see ics._start_outside_rule).
	"""
	parts = dict(part.split("=", 1) for part in rule.upper().split(";") if "=" in part)
	if parts.get("FREQ") in IGNORED_FREQUENCIES:
		return [first]
	rules = rrulestr(";".join(f"{k}={v}" for k, v in parts.items()), dtstart=first, forceset=True)
	rules.rdate(first)
	room = timedelta(days=1)
	return rules.between(start - duration - room, end + room, inc=True)


def _periods(event, start, end, site_tz, replaced) -> list[tuple[datetime, datetime]]:
	"""(start, end) of every date of an appointment, without excluded and separately changed ones."""
	first, last = _period(event, site_tz)
	rule = event.get("RRULE")
	extra = _dates(event, "RDATE")
	if not rule and not extra:
		return [(first, last)]

	raw = event["DTSTART"].dt
	all_day = _is_date(raw)
	tz = site_tz if all_day or raw.tzinfo is None else raw.tzinfo
	local_first = _naive(raw)
	# an all-day entry lasts whole days, also over the night the clocks change
	duration = _naive(last.astimezone(site_tz)) - local_first if all_day else last - first

	starts = {local_first}
	if rule:
		if isinstance(rule, list):
			rule = rule[0]
		local_range = (_naive(start.astimezone(tz)), _naive(end.astimezone(tz)))
		starts.update(expand(local_first, _local_rule(rule, tz), *local_range, duration))
	starts = {_attach(s, tz) for s in starts} | {_aware(d, site_tz) for d in extra}

	skipped = replaced | {_utc(d, site_tz) for d in _dates(event, "EXDATE")}
	periods = []
	for occurrence in sorted(starts):
		if occurrence.astimezone(pytz.UTC) in skipped:
			continue
		if all_day:
			finish = _attach(_naive(occurrence) + duration, tz)
		else:
			finish = occurrence.astimezone(pytz.UTC) + duration
		periods.append((occurrence, finish))
	return periods


def _local_rule(rule, tz) -> str:
	"""The RRULE with UNTIL in local time. dateutil wants it in the same form as the start; in the
	file it is usually UTC, for an all-day entry a date (that whole day still counts)."""
	parts = []
	for part in rule.to_ical().decode().split(";"):
		if part.upper().startswith("UNTIL="):
			until = rule["UNTIL"][0]
			if _is_date(until):
				until = datetime.combine(until, time(23, 59, 59))
			elif until.tzinfo is not None:
				until = _naive(until.astimezone(tz))
			part = f"UNTIL={until.strftime('%Y%m%dT%H%M%S')}"
		parts.append(part)
	return ";".join(parts)


def _period(event, site_tz) -> tuple[datetime, datetime]:
	"""Start and end from DTSTART with DTEND or DURATION; without both, an all-day entry lasts one
	day and a timed one has no length (RFC 5545, 3.6.1)."""
	raw = event["DTSTART"].dt
	first = _aware(raw, site_tz)
	if event.get("DTEND"):
		last = _aware(event["DTEND"].dt, site_tz)
	elif event.get("DURATION"):
		last = first + event["DURATION"].dt
	elif _is_date(raw):
		last = _aware(raw + timedelta(days=1), site_tz)
	else:
		last = first
	return first, max(first, last)


def _slot(event, first, last, site_tz) -> dict:
	all_day = _is_date(event["DTSTART"].dt)
	# SOGo's mark for "date and time only": its neutral title ("(Public event)") is no title (#2480)
	busy_only = _text(event, "X-SOGO-SECURE").upper() == "YES"
	first_utc, last_utc = first.astimezone(pytz.UTC), last.astimezone(pytz.UTC)
	start, end = first_utc.isoformat(), last_utc.isoformat()
	slot = {
		"uid": _text(event, "UID"),
		"subject": "" if busy_only else _text(event, "SUMMARY"),
		"start": start,
		"end": end,
		"duration_minutes": int((last_utc - first_utc).total_seconds() / 60),
		"slot": {"start": start, "end": end},
		"description": "" if busy_only else _text(event, "DESCRIPTION"),
		"location": "" if busy_only else _text(event, "LOCATION"),
		"all_day": all_day,
		"start_date": None,
		"end_date": None,
		"private": _text(event, "CLASS").upper() in ("PRIVATE", "CONFIDENTIAL"),
		"free": _text(event, "TRANSP").upper() == "TRANSPARENT",
		"cancelled": _text(event, "STATUS").upper() == "CANCELLED",
		"busy_only": busy_only,
		"organizer": _address(event.get("ORGANIZER")),
		"attendees": _attendees(event),
		"sequence": int(event.get("SEQUENCE") or 0),
	}
	if all_day:
		# DTEND is exclusive in iCalendar; people expect the last day itself
		first_day = first.astimezone(site_tz).date()
		last_day = last.astimezone(site_tz).date() - timedelta(days=1)
		slot["start_date"] = first_day.isoformat()
		slot["end_date"] = max(first_day, last_day).isoformat()
	return slot


def _attendees(event) -> list[dict]:
	"""Everyone invited, each address once: `email`, `name` (empty when the file has none)."""
	lines = event.get("ATTENDEE") or []
	people = {}
	for line in lines if isinstance(lines, list) else [lines]:
		email = _address(line)
		if email:
			people.setdefault(email, {"email": email, "name": str(line.params.get("CN") or "")})
	return list(people.values())


def _address(value) -> str:
	return re.sub(r"^mailto:", "", str(value or "").strip(), flags=re.I).lower()


def _dates(event, name: str) -> list:
	"""Values of EXDATE or RDATE, which can stand in one line or several. A PERIOD value (start and
	end in one, not used by SOGo) is left out."""
	lines = event.get(name) or []
	if not isinstance(lines, list):
		lines = [lines]
	return [item.dt for line in lines for item in line.dts if isinstance(item.dt, date)]


def _text(event, name: str) -> str:
	return str(event.get(name) or "")


def _is_date(value) -> bool:
	return isinstance(value, date) and not isinstance(value, datetime)


def _naive(value) -> datetime:
	if _is_date(value):
		return datetime.combine(value, time.min)
	return value.replace(tzinfo=None)


def _attach(naive: datetime, tz) -> datetime:
	# pytz needs localize() to pick summer or winter time; zoneinfo does it on its own
	return tz.localize(naive) if hasattr(tz, "localize") else naive.replace(tzinfo=tz)


def _aware(value, site_tz) -> datetime:
	"""A date, or a time without time zone, is meant in the site's time zone."""
	if _is_date(value) or value.tzinfo is None:
		return _attach(_naive(value), site_tz)
	return value


def _utc(value, site_tz) -> datetime:
	return _aware(value, site_tz).astimezone(pytz.UTC)
