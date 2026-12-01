# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt
from frappe.tests.utils import FrappeTestCase

from phamos.gitlab_integration.time_spent_buckets import (
	BUCKET_LABELS,
	summarize_hours,
)


class TestTimeSpentBuckets(FrappeTestCase):
	def test_edges_are_lower_inclusive(self):
		result = summarize_hours([1, 2, 3.9, 70, None])

		self.assertEqual(result["labels"], BUCKET_LABELS)
		# 1 h and no time -> 0-2 h; 2 h and 3.9 h -> 2-4 h; 70 h -> 64+ h
		self.assertEqual(result["values"], [2, 2, 0, 0, 0, 0, 1])
		self.assertEqual(result["count"], 5)

	def test_every_upper_edge_moves_to_next_bucket(self):
		result = summarize_hours([2, 4, 8, 16, 32, 64])

		self.assertEqual(result["values"], [0, 1, 1, 1, 1, 1, 1])

	def test_median_and_average_odd_count(self):
		result = summarize_hours([1, 3, 20])

		self.assertEqual(result["median"], 3)
		self.assertEqual(result["average"], 8)
		self.assertEqual(result["count"], 3)

	def test_median_and_average_even_count(self):
		result = summarize_hours([1, 3, 5, 11])

		self.assertEqual(result["median"], 4)
		self.assertEqual(result["average"], 5)
		self.assertEqual(result["count"], 4)

	def test_ticket_without_time_counts_in_first_bucket_and_figures(self):
		result = summarize_hours([None, 4])

		self.assertEqual(result["values"][0], 1)
		self.assertEqual(result["count"], 2)
		self.assertEqual(result["median"], 2)
		self.assertEqual(result["average"], 2)

	def test_empty_period(self):
		result = summarize_hours([])

		self.assertEqual(result["count"], 0)
		self.assertIsNone(result["median"])
		self.assertIsNone(result["average"])
		self.assertEqual(result["values"], [0] * len(BUCKET_LABELS))
