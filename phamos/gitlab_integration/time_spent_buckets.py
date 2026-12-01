"""Time-spent buckets for the GitLab Issue Dashboard.

Pure helper: it takes the booked hours of each closed ticket and returns the
chart groups plus median, average and ticket count. The hours themselves must
come from the existing Touch Time calculation, so both cards agree.
"""

from frappe.utils import flt

# Lower edge is included, upper edge is not. The last group has no upper edge.
BUCKET_EDGES = [0, 2, 4, 8, 16, 32, 64]


def get_bucket_labels():
	labels = []
	for index, lower in enumerate(BUCKET_EDGES):
		if index + 1 < len(BUCKET_EDGES):
			labels.append(f"{lower}\u2013{BUCKET_EDGES[index + 1]}h")
		else:
			labels.append(f"{lower}h+")
	return labels


def get_bucket_index(hours):
	"""Return the group index for a number of hours. 2 h goes to 2-4, not 0-2."""
	hours = flt(hours)
	for index, upper in enumerate(BUCKET_EDGES[1:]):
		if hours < upper:
			return index
	return len(BUCKET_EDGES) - 1


def _median(sorted_values):
	count = len(sorted_values)
	middle = count // 2
	if count % 2:
		return sorted_values[middle]
	return (sorted_values[middle - 1] + sorted_values[middle]) / 2


def build_time_spent_distribution(hours_per_ticket):
	"""Group closed tickets by booked hours.

	:param hours_per_ticket: one value per closed ticket. None means no booked
		time and counts as 0 hours.
	:return: dict with buckets, count, median and average. Median and average
		are None when there are no tickets.
	"""
	values = sorted(flt(hours) for hours in (hours_per_ticket or []))

	labels = get_bucket_labels()
	counts = [0] * len(labels)
	for value in values:
		counts[get_bucket_index(value)] += 1

	buckets = []
	for index, label in enumerate(labels):
		is_last = index + 1 >= len(BUCKET_EDGES)
		buckets.append(
			{
				"label": label,
				"from_hours": BUCKET_EDGES[index],
				"to_hours": None if is_last else BUCKET_EDGES[index + 1],
				"count": counts[index],
			}
		)

	count = len(values)
	if not count:
		return {"buckets": buckets, "count": 0, "median": None, "average": None}

	return {
		"buckets": buckets,
		"count": count,
		"median": round(_median(values), 2),
		"average": round(sum(values) / count, 2),
	}
