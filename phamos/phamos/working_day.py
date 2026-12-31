# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Which work lies outside the working day (phamos/phamos#371).

The working day is one start and one end for everyone, set in phamos Settings. The result is worked
out when a person opens their own entries and is stored nowhere: who works when is personal data, and
this is a hint for the person, not a report about them.
"""

import datetime

import frappe
from frappe.utils import convert_utc_to_timezone, get_datetime, get_system_timezone, to_timedelta
from pytz import timezone

# Used while a field is empty in phamos Settings; the patch and the field defaults have the same values.
DEFAULT_START = datetime.timedelta(hours=8)
DEFAULT_END = datetime.timedelta(hours=18)


def get_working_day():
	"""(start, end) of the working day as timedeltas since midnight."""
	# The raw values: get_single_value turns an empty Time into 00:00, which is a valid time here.
	stored = (
		frappe.db.get_value("phamos Settings", None, ["working_day_start", "working_day_end"], as_dict=True)
		or {}
	)
	start, end = stored.get("working_day_start"), stored.get("working_day_end")
	return (to_timedelta(start) if start else DEFAULT_START, to_timedelta(end) if end else DEFAULT_END)


def working_day_label():
	"""The working day as HH:MM for the client: {"start": "08:00", "end": "18:00"}."""
	start, end = get_working_day()
	return {"start": _hh_mm(start), "end": _hh_mm(end)}


def outside_working_day(from_time, to_time, working_day=None, user_timezone=None):
	"""True when any part of the entry lies before the start or after the end of the working day.

	The stored times are in the site's time zone; the working day counts in the time zone of the
	session user. Compared by the minute, as the times are shown: an end at 18:00:40 is still 18:00.
	A running entry (no `to_time`) counts by its start. `working_day` and `user_timezone` save the
	lookups when many entries are checked."""
	if not from_time:
		return False
	start, end = working_day or get_working_day()
	user_timezone = user_timezone or get_user_timezone()

	begins = _local_minute(from_time, user_timezone)
	midnight = begins.replace(hour=0, minute=0)
	if begins < midnight + start or begins >= midnight + end:
		return True
	return bool(to_time) and _local_minute(to_time, user_timezone) > midnight + end


def outside_share(entries):
	"""Percent of `entries` (dicts with from_time and to_time) with time outside the working day."""
	if not entries:
		return 0
	working_day, user_timezone = get_working_day(), get_user_timezone()
	outside = sum(
		outside_working_day(e["from_time"], e["to_time"], working_day, user_timezone) for e in entries
	)
	return round(outside / len(entries) * 100, 2)


def get_user_timezone():
	"""Name of the session user's time zone, or the site's when the user has none."""
	return frappe.db.get_value("User", frappe.session.user, "time_zone") or get_system_timezone()


def _local_minute(value, user_timezone):
	"""A stored site time as naive local time of the user, without the seconds."""
	moment = timezone(get_system_timezone()).localize(get_datetime(value))
	return convert_utc_to_timezone(moment, user_timezone).replace(second=0, microsecond=0, tzinfo=None)


def _hh_mm(value):
	hours, minutes = divmod(value.seconds // 60, 60)
	return f"{hours:02}:{minutes:02}"
