# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Change one appointment inside its own calendar object (#2483).

Only the lines that change are written new. Everything else stays as it came from SOGo: alarms,
attendees and their answers, time zones, and fields this app doesn't know.

No request, no database. Repeating appointments are refused; see `ics_read` for reading.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from icalendar import Calendar

from .ics import _escape_ics_text


LINE_BYTES = 75
NEWLINE = "\r\n"
HIDDEN_CLASSES = ("PRIVATE", "CONFIDENTIAL")


def change_appointment(text: str, changes: dict) -> str:
	"""The calendar object with these changes:

	- `title`, `location`, `description`: plain text
	- `private`: True keeps a "confidential" mark, False makes the appointment public
	- `start` and `end` (always both): timezone-aware datetimes, or for whole days dates, both days
	  included. Times are written in the time zone the appointment already uses.
	"""
	vevent = _the_only_vevent(text)
	lines = _EventLines(text)
	for key, name in (("title", "SUMMARY"), ("location", "LOCATION"), ("description", "DESCRIPTION")):
		if key in changes:
			value = changes[key] if key == "description" else " ".join(changes[key].split())
			lines.set(name, f"{name}:{_escape_ics_text(value)}")
	if "description" in changes:
		lines.remove("X-ALT-DESC")  # the same text as HTML, which some programs prefer
	if "private" in changes:
		mark = str(vevent.get("CLASS") or "").upper()
		if not changes["private"]:
			lines.set("CLASS", "CLASS:PUBLIC")
		elif mark not in HIDDEN_CLASSES:
			lines.set("CLASS", "CLASS:PRIVATE")
	if "start" in changes:
		_set_times(lines, vevent, changes["start"], changes["end"])

	now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
	lines.set("DTSTAMP", f"DTSTAMP:{now}")
	lines.set("LAST-MODIFIED", f"LAST-MODIFIED:{now}")
	lines.set("SEQUENCE", f"SEQUENCE:{int(vevent.get('SEQUENCE') or 0) + 1}")
	return lines.text()


def visibility(text: str) -> str | None:
	"""The mark that hides an appointment from colleagues, "PRIVATE" or "CONFIDENTIAL", if it has one."""
	marks = {str(event.get("CLASS") or "").upper() for event in Calendar.from_ical(text).walk("VEVENT")}
	return next((mark for mark in reversed(HIDDEN_CLASSES) if mark in marks), None)


def place(text: str) -> str:
	"""Where the appointment is. Of a repeating one: where it usually is."""
	events = [event for event in Calendar.from_ical(text).walk("VEVENT") if not event.get("RECURRENCE-ID")]
	return str(events[0].get("LOCATION") or "").strip() if events else ""


def _the_only_vevent(text: str):
	events = Calendar.from_ical(text).walk("VEVENT")
	if len(events) != 1 or any(events[0].get(name) for name in ("RRULE", "RDATE", "RECURRENCE-ID")):
		raise ValueError("Only a single appointment can be changed")
	return events[0]


def _set_times(lines: _EventLines, vevent, start, end):
	if not isinstance(start, datetime):
		lines.set("DTSTART", f"DTSTART;VALUE=DATE:{start:%Y%m%d}")
		lines.set("DTEND", f"DTEND;VALUE=DATE:{end + timedelta(days=1):%Y%m%d}")
	else:
		lines.set("DTSTART", _moment(lines, vevent, "DTSTART", "DTSTART", start))
		# an appointment with a DURATION, or without any end, gets its end like its start
		source = "DTEND" if vevent.get("DTEND") else "DTSTART"
		lines.set("DTEND", _moment(lines, vevent, source, "DTEND", end))
	lines.remove("DURATION")


def _moment(lines: _EventLines, vevent, source: str, name: str, moment: datetime) -> str:
	"""A DTSTART or DTEND line in the time zone that `source` has now, else in UTC."""
	old = vevent[source].dt
	line = lines.get(source)
	if isinstance(old, datetime) and old.tzinfo and "TZID=" in line.upper():
		parameters = _name_and_parameters(line)[len(source) :]
		return f"{name}{parameters}:{moment.astimezone(old.tzinfo):%Y%m%dT%H%M%S}"
	return f"{name}:{moment.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}"


def _name_and_parameters(line: str) -> str:
	"""Everything before the value; a colon inside a quoted parameter doesn't end it."""
	return re.match(r'(?:"[^"]*"|[^":])*', line)[0]


class _EventLines:
	"""The lines of a calendar object, with the VEVENT's own properties open to change.

	A folded line is one item. Properties of an alarm inside the VEVENT are not the VEVENT's own.
	"""

	def __init__(self, text: str):
		# CalDAV answers are XML, which turns every CRLF into LF; the file wants CRLF
		text = re.sub(r"\r?\n", NEWLINE, text)
		self.items: list[tuple[str, str]] = []  # (name of an own property or "", the line as it came)
		path = []
		for line in re.findall(r"[^\r\n]+(?:\r\n[ \t][^\r\n]*)*", text):
			kind, _colon, component = line.strip().upper().partition(":")
			name = ""
			if kind == "BEGIN":
				path.append(component)
			elif kind == "END":
				path.pop()
			elif path == ["VCALENDAR", "VEVENT"]:
				name = re.split("[;:]", line)[0].strip().upper()
			self.items.append((name, line))

	def get(self, name: str) -> str:
		line = next((line for own, line in self.items if own == name), "")
		return re.sub(r"\r\n[ \t]", "", line)

	def set(self, name: str, line: str):
		"""Put the line where the property is now, or right after BEGIN:VEVENT when it is new."""
		place = next((i for i, (own, _line) in enumerate(self.items) if own == name), None)
		if place is None:
			begin = (i for i, (_own, old) in enumerate(self.items) if old.strip().upper() == "BEGIN:VEVENT")
			place = next(begin) + 1
		self.remove(name)
		self.items.insert(place, (name, self._fold(line)))

	def remove(self, name: str):
		self.items = [item for item in self.items if item[0] != name]

	def text(self) -> str:
		return "".join(line + NEWLINE for _own, line in self.items)

	def _fold(self, line: str) -> str:
		"""Lines of at most 75 bytes, never cut inside a character (RFC 5545, 3.1)."""
		parts, size = [""], 0
		for char in line:
			width = len(char.encode())
			if size + width > LINE_BYTES:
				parts.append(" ")
				size = 1
			parts[-1] += char
			size += width
		return NEWLINE.join(parts)
