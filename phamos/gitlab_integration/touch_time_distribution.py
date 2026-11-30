# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt
"""Bucketing and statistics for the "Touch time distribution per ticket" section
of the GitLab Issue Dashboard.

The input is the touch time in seconds per ticket, as the Touch Time card
computes it. Nothing here decides which tickets or timesheets count.
"""
from bisect import bisect_right
from statistics import mean, median

from frappe import _

SECONDS_PER_HOUR = 3600

# The one place where the bucket limits are defined (lower bounds in hours).
# A bucket includes its lower bound and excludes the next one; the last bucket
# is open-ended.
BUCKET_LOWER_BOUNDS_HOURS = (0, 1, 2, 4, 8, 16, 32)

_UPPER_LIMITS_SECONDS = [h * SECONDS_PER_HOUR for h in BUCKET_LOWER_BOUNDS_HOURS[1:]]


def get_bucket_labels():
	labels = []
	last = len(BUCKET_LOWER_BOUNDS_HOURS) - 1
	for index, lower in enumerate(BUCKET_LOWER_BOUNDS_HOURS):
		if index == last:
			labels.append(_("{0}+ h").format(lower))
		else:
			upper = BUCKET_LOWER_BOUNDS_HOURS[index + 1]
			labels.append(_("{0}\u2013{1} h").format(lower, upper))
	return labels


def get_bucket_index(seconds):
	"""Index of the bucket for a touch time in seconds (compared unrounded)."""
	return bisect_right(_UPPER_LIMITS_SECONDS, seconds)


def empty_distribution():
	return {
		"labels": get_bucket_labels(),
		"counts": [0] * len(BUCKET_LOWER_BOUNDS_HOURS),
		"median_hours": None,
		"average_hours": None,
		"ticket_count": 0,
	}


def build_distribution(seconds_by_ticket):
	"""Return buckets and statistics for `{ticket: touch_time_seconds}`.

	Tickets whose value is None (no counted timesheet) are left out.
	Median and average are in hours, computed from the per-ticket totals, and
	are None when no ticket is left.
	"""
	result = empty_distribution()
	seconds_list = [s for s in (seconds_by_ticket or {}).values() if s is not None]
	if not seconds_list:
		return result

	for seconds in seconds_list:
		result["counts"][get_bucket_index(seconds)] += 1

	result["ticket_count"] = len(seconds_list)
	result["median_hours"] = median(seconds_list) / SECONDS_PER_HOUR
	result["average_hours"] = mean(seconds_list) / SECONDS_PER_HOUR
	return result
