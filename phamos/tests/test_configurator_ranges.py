# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Size classes of the configurator's ranges (phamos/phamos#2569).

bench --site <site> run-tests --app phamos --module phamos.tests.test_configurator_ranges
"""

from frappe.tests.utils import FrappeTestCase

from phamos.configurator.ranges import size_class


class TestSizeClass(FrappeTestCase):
	def test_borders(self):
		for number, expected in ((1, "up to 10"), (10, "up to 10"), (11, "11 to 50"), (50, "11 to 50"), (51, "over 50"),
				(100_000, "over 50")):
			self.assertEqual(size_class(number), expected, number)

	def test_no_class_without_a_number(self):
		for number in (None, "", 0, -3):
			self.assertIsNone(size_class(number), number)
