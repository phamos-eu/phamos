from frappe.tests.utils import FrappeTestCase

from phamos.gitlab_integration.time_spent_buckets import (
	build_time_spent_distribution,
	get_bucket_index,
)


class TestTimeSpentBuckets(FrappeTestCase):
	def test_edges_and_last_group(self):
		self.assertEqual(get_bucket_index(1), 0)
		self.assertEqual(get_bucket_index(1.99), 0)
		# Exactly 2 hours goes to 2-4, not 0-2.
		self.assertEqual(get_bucket_index(2), 1)
		self.assertEqual(get_bucket_index(3.9), 1)
		self.assertEqual(get_bucket_index(63.9), 5)
		self.assertEqual(get_bucket_index(64), 6)
		self.assertEqual(get_bucket_index(70), 6)

	def test_tickets_land_in_right_groups(self):
		result = build_time_spent_distribution([1, 2, 3.9, 70, None])
		self.assertEqual([b["count"] for b in result["buckets"]], [2, 2, 0, 0, 0, 0, 1])
		self.assertEqual(len(result["buckets"]), 7)
		self.assertEqual(result["count"], 5)

	def test_ticket_without_time_counts_in_figures(self):
		result = build_time_spent_distribution([None, 4])
		self.assertEqual(result["buckets"][0]["count"], 1)
		self.assertEqual(result["count"], 2)
		# values are 0 and 4
		self.assertEqual(result["median"], 2)
		self.assertEqual(result["average"], 2)

	def test_median_and_average_odd_count(self):
		result = build_time_spent_distribution([9, 1, 2])
		self.assertEqual(result["median"], 2)
		self.assertEqual(result["average"], 4)

	def test_median_and_average_even_count(self):
		result = build_time_spent_distribution([10, 1, 3, 2])
		self.assertEqual(result["median"], 2.5)
		self.assertEqual(result["average"], 4)

	def test_average_with_outlier(self):
		result = build_time_spent_distribution([1, 2, 3.9, 70, None])
		self.assertEqual(result["median"], 2)
		self.assertEqual(result["average"], 15.38)

	def test_empty_period(self):
		result = build_time_spent_distribution([])
		self.assertEqual(result["count"], 0)
		self.assertIsNone(result["median"])
		self.assertIsNone(result["average"])
		self.assertEqual([b["count"] for b in result["buckets"]], [0] * 7)
