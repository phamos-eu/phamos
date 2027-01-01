# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Burn-up of a chapter and how its scope changed (#2554, part of #2549).

Pure functions without database access. All times are naive UTC, as GitLab's are stored; `day_of`
turns one into a calendar day.

- An issue counts from the moment it entered the chapter, not from the day it was opened.
- A move between two milestones of the same chapter changes nothing.
- GitLab Issue keeps only the latest closing date, so a reopened issue counts as open for its
  whole past.
"""

from datetime import timedelta

PACE_DAYS = (7, 30)


def chapter_stays(history, milestones):
	"""The times an issue was in the chapter, as (start, end, milestone it went to); end is None
	while it is in. `history`: its (milestone, added_at, removed_at) rows in order of time."""
	stays = []
	for index, (milestone, start, end) in enumerate(history):
		if milestone not in milestones:
			continue
		following = history[index + 1] if index + 1 < len(history) else None
		moved_to = following[0] if end and following and following[1] == end else None
		if stays and stays[-1][1] == start:
			stays[-1] = (stays[-1][0], end, moved_to)
		else:
			stays.append((start, end, moved_to))
	return stays


def _closed_during(stay, closed_at):
	"""When the issue started to count as closed in this stay; None if it did not."""
	start, end, _moved_to = stay
	if not closed_at or (end and closed_at >= end):
		return None
	return max(closed_at, start)


def burn_up_points(issues, day_of):
	"""[{date, total, closed}] at the end of each day on which one of them changed.

	`issues`: [(stays, closed_at)], closed_at None for open ones."""
	changes = {}

	def change(moment, total=0, closed=0):
		entry = changes.setdefault(day_of(moment), [0, 0])
		entry[0] += total
		entry[1] += closed

	for stays, closed_at in issues:
		for stay in stays:
			closed = _closed_during(stay, closed_at)
			change(stay[0], total=1)
			if closed:
				change(closed, closed=1)
			if stay[1]:
				change(stay[1], total=-1, closed=-1 if closed else 0)

	points, total, closed = [], 0, 0
	for day in sorted(changes):
		total += changes[day][0]
		closed += changes[day][1]
		points.append({"date": day, "total": total, "closed": closed})
	return points


def pace(issues, day_of, today):
	"""[{days, added, closed}]: issues added to the chapter and closed in it over the last 7 and 30
	days, today included."""
	rows = []
	for days in PACE_DAYS:
		first = today - timedelta(days=days - 1)
		added = closed = 0
		for stays, closed_at in issues:
			added += any(day_of(stay[0]) >= first for stay in stays)
			ends = [_closed_during(stay, closed_at) for stay in stays]
			closed += any(moment and moment == closed_at and day_of(moment) >= first for moment in ends)
		rows.append({"days": days, "added": added, "closed": closed})
	return rows


def scope_since(issues, moment):
	"""What changed since `moment`: {before, added, closed, moved_out, moved_to: {milestone: n}}.

	before + added − moved_out is the number of issues now. An issue that came and left again
	counts as both; one that left and came back as neither."""
	before = added = closed = moved_out = 0
	moved_to = {}
	for stays, closed_at in issues:
		was_in = any(start <= moment and (not end or end > moment) for start, end, _milestone in stays)
		came_later = any(start > moment for start, _end, _milestone in stays)
		is_in = bool(stays) and stays[-1][1] is None
		before += was_in
		added += not was_in and came_later
		closed += is_in and bool(closed_at) and closed_at > moment
		if not is_in and (was_in or came_later):
			moved_out += 1
			moved_to[stays[-1][2]] = moved_to.get(stays[-1][2], 0) + 1
	return {"before": before, "added": added, "closed": closed, "moved_out": moved_out, "moved_to": moved_to}
