# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt
"""Time-spent buckets for the GitLab Issue Dashboard (#1855).

Pure functions: they take the booked hours per closed ticket and return the
chart data and the figures shown next to the chart. They do not read the
database, so the hours must come from the same calculation as the Touch Time
card.
"""

from bisect import bisect_right
from statistics import median

# Lower edges (in hours) of every bucket except the first. A value on an edge
# goes into the bucket that starts at that edge: exactly 2 h is in 2-4 h.
BUCKET_EDGES = [2, 4, 8, 16, 32, 64]

BUCKET_LABELS = ["0-2 h", "2-4 h", "4-8 h", "8-16 h", "16-32 h", "32-64 h", "64+ h"]


def get_bucket_index(hours):
	"""Return the index of the bucket for the given hours."""
	return bisect_right(BUCKET_EDGES, hours)


def summarize_hours(hours_per_ticket):
	"""Sort tickets into time buckets and work out median and average.

	`hours_per_ticket` has one entry per closed ticket. A ticket with no booked
	time (None) or a negative value counts as 0 hours, so it lands in the first
	bucket and still counts in the median, the average and the ticket count.

	Returns a dict with `labels`, `values`, `median`, `average` and `count`.
	For an empty list the median and average are None.
	"""
	hours = [max(float(h or 0), 0.0) for h in hours_per_ticket]

	values = [0] * len(BUCKET_LABELS)
	for h in hours:
		values[get_bucket_index(h)] += 1

	count = len(hours)
	if not count:
		return {
			"labels": list(BUCKET_LABELS),
			"values": values,
			"median": None,
			"average": None,
			"count": 0,
		}

	return {
		"labels": list(BUCKET_LABELS),
		"values": values,
		"median": round(median(hours), 2),
		"average": round(sum(hours) / count, 2),
		"count": count,
	}
