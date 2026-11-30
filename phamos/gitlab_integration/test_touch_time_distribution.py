# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt
from frappe.tests.utils import FrappeTestCase

from phamos.gitlab_integration.touch_time_distribution import (
	build_distribution,
	empty_distribution,
	get_bucket_index,
	get_bucket_labels,
)

H = 3600


class TestTouchTimeDistribution(FrappeTestCase):
	def test_labels_are_the_fixed_buckets(self):
		self.assertEqual(
			get_bucket_labels(),
			[
				"0\u20131 h",
				"1\u20132 h",
				"2\u20134 h",
				"4\u20138 h",
				"8\u201316 h",
				"16\u201332 h",
				"32+ h",
			],
		)

	def test_exactly_one_hour_falls_in_one_to_two_hours(self):
		self.assertEqual(get_bucket_index(1 * H - 1), 0)
		self.assertEqual(get_bucket_index(1 * H), 1)

	def test_exactly_32_hours_falls_in_open_ended_bucket(self):
		self.assertEqual(get_bucket_index(32 * H - 1), 5)
		self.assertEqual(get_bucket_index(32 * H), 6)
		self.assertEqual(get_bucket_index(500 * H), 6)

	def test_zero_seconds_falls_in_lowest_bucket(self):
		self.assertEqual(get_bucket_index(0), 0)

	def test_counts_per_bucket(self):
		result = build_distribution(
			{"a": 0.5 * H, "b": 1 * H, "c": 3 * H, "d": 32 * H, "e": 40 * H, "f": 1.5 * H}
		)
		self.assertEqual(result["counts"], [1, 2, 1, 0, 0, 0, 2])
		self.assertEqual(sum(result["counts"]), result["ticket_count"])
		self.assertEqual(result["ticket_count"], 6)

	def test_median_of_odd_ticket_count(self):
		result = build_distribution({"a": 1 * H, "b": 2 * H, "c": 10 * H})
		self.assertEqual(result["median_hours"], 2)

	def test_median_of_even_ticket_count(self):
		result = build_distribution({"a": 1 * H, "b": 2 * H, "c": 4 * H, "d": 10 * H})
		self.assertEqual(result["median_hours"], 3)

	def test_average_uses_ticket_totals_not_bucket_counts(self):
		result = build_distribution({"a": 1 * H, "b": 2 * H, "c": 60 * H})
		self.assertAlmostEqual(result["average_hours"], 21.0)

	def test_ticket_without_counted_time_is_left_out(self):
		result = build_distribution({"a": None, "b": 2 * H})
		self.assertEqual(result["ticket_count"], 1)
		self.assertEqual(result["counts"][0], 0)
		self.assertEqual(result["counts"][1], 1)

	def test_empty_result_has_no_median_or_average(self):
		for result in (build_distribution({}), build_distribution(None), empty_distribution()):
			self.assertEqual(result["ticket_count"], 0)
			self.assertEqual(result["counts"], [0] * 7)
			self.assertIsNone(result["median_hours"])
			self.assertIsNone(result["average_hours"])
			self.assertEqual(len(result["labels"]), 7)
