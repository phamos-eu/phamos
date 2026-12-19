# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Typed Value Add and Percent Billable with the steps from Phamos Settings (#2407)."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.patches.v1_0 import seed_timesheet_percent_steps, timesheet_record_percent_to_int
from phamos.phamos.doctype.timesheet_record.timesheet_record import largest_percent_billable_that_fits
from phamos.phamos.timesheet_utils import DEFAULT_PERCENT_STEPS, get_percent_steps, parse_percent

SETTINGS = "phamos Settings"  # the DocType's real name


class TestParsePercent(FrappeTestCase):
	def test_whole_numbers_from_0_to_100(self):
		for value, expected in ((0, 0), ("0", 0), (" 35 ", 35), (50.0, 50), ("100", 100)):
			self.assertEqual(parse_percent(value), expected)

	def test_everything_else_is_refused(self):
		for value in (None, "", "  ", "abc", "12.5", 12.5, -1, "101", True, "Internal", "nan", "inf", float("inf")):
			self.assertIsNone(parse_percent(value), value)


class PercentStepsTestCase(FrappeTestCase):
	def setUp(self):
		patcher = patch("frappe.db.commit")
		patcher.start()
		self.addCleanup(patcher.stop)
		frappe.set_user("Administrator")
		# Rolled back in tearDown: the site's own steps are back afterwards.
		frappe.db.delete("Timesheet Percent Step", {"parentfield": "timesheet_percent_steps"})

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _set_steps(self, *percents):
		settings = frappe.get_single(SETTINGS)
		for idx, percent in enumerate(percents, start=1):
			row = settings.append("timesheet_percent_steps", {"percent": percent})
			row.idx = idx
			row.db_insert()


class TestGetPercentSteps(PercentStepsTestCase):
	def test_empty_table_gives_the_default_steps(self):
		self.assertEqual(get_percent_steps(), [0, 25, 50, 75, 100])

	def test_configured_steps_come_sorted_and_once(self):
		self._set_steps(100, 20, 10, 20, 30)
		self.assertEqual(get_percent_steps(), [10, 20, 30, 100])

	def test_steps_outside_0_to_100_are_left_out(self):
		self._set_steps(150, 40)
		self.assertEqual(get_percent_steps(), [40])

	def test_guests_may_not_read_them(self):
		from frappe.handler import is_whitelisted

		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			is_whitelisted(get_percent_steps)


class TestSeedPercentStepsPatch(PercentStepsTestCase):
	def test_empty_table_is_seeded_once(self):
		seed_timesheet_percent_steps.execute()
		seed_timesheet_percent_steps.execute()
		rows = frappe.get_all(
			"Timesheet Percent Step",
			filters={"parentfield": "timesheet_percent_steps"},
			pluck="percent",
			order_by="idx asc",
		)
		self.assertEqual(rows, list(DEFAULT_PERCENT_STEPS))
		self.assertEqual(
			[row.percent for row in frappe.get_single(SETTINGS).timesheet_percent_steps], list(DEFAULT_PERCENT_STEPS)
		)

	def test_configured_steps_are_kept(self):
		self._set_steps(10, 20)
		seed_timesheet_percent_steps.execute()
		self.assertEqual(get_percent_steps(), [10, 20])


class TestPercentToIntPatch(FrappeTestCase):
	"""The pre-model-sync patch, on a temporary copy shaped like the old varchar columns."""

	def setUp(self):
		# CREATE/DROP TEMPORARY TABLE don't commit in MariaDB, but frappe.db.sql refuses any DDL once
		# the transaction has writes, so they go through the cursor directly.
		self.TABLE = f"tmp_timesheet_percent_{frappe.generate_hash(length=8)}"
		frappe.db._cursor.execute(
			f"""CREATE TEMPORARY TABLE `{self.TABLE}` (
				name VARCHAR(20), value_add VARCHAR(140), percent_billable VARCHAR(140))"""
		)
		self.addCleanup(frappe.db._cursor.execute, f"DROP TEMPORARY TABLE IF EXISTS `{self.TABLE}`")
		rows = {
			"plain": ("50", "75"),
			"empty": ("", ""),
			"null": (None, None),
			"text": ("abc", "Internal"),
			"decimal": ("12.5", "33.4"),
			"too_big": ("150", "101"),
			"negative": ("-3", "-0.4"),
			"spaces": (" 75 ", "100 "),
			"zero": ("0", "0"),
		}
		for name, (value_add, percent_billable) in rows.items():
			frappe.db.sql(
				f"INSERT INTO `{self.TABLE}` VALUES (%s, %s, %s)", (name, value_add, percent_billable)
			)

	def _values(self):
		return {
			row[0]: (row[1], row[2])
			for row in frappe.db.sql(f"SELECT name, value_add, percent_billable FROM `{self.TABLE}`")
		}

	def test_every_value_becomes_a_whole_number_from_0_to_100(self):
		timesheet_record_percent_to_int.normalize_percent_columns(self.TABLE, ["value_add", "percent_billable"])
		expected = {
			"plain": ("50", "75"),
			"empty": ("100", "0"),
			"null": ("100", "0"),
			"text": ("100", "0"),
			"decimal": ("13", "33"),
			"too_big": ("100", "100"),
			"negative": ("0", "0"),
			"spaces": ("75", "100"),
			"zero": ("0", "0"),
		}
		self.assertEqual(self._values(), expected)

	def test_running_twice_changes_nothing_more(self):
		columns = ["value_add", "percent_billable"]
		timesheet_record_percent_to_int.normalize_percent_columns(self.TABLE, columns)
		first = self._values()
		timesheet_record_percent_to_int.normalize_percent_columns(self.TABLE, columns)
		self.assertEqual(self._values(), first)

	def test_runs_on_the_converted_site(self):
		# After the model sync the columns are int; running the patch again must not fail.
		timesheet_record_percent_to_int.execute()


class TestLargestPercentBillableThatFits(FrappeTestCase):
	def _with_switch(self, on):
		return patch("phamos.phamos.timesheet_utils.value_add_in_billing", return_value=on)

	def test_largest_whole_percentage_not_the_largest_step(self):
		with self._with_switch(False):
			# 2 h, 1.3 h still free: 65 % = 1.3 h fits, 66 % does not; the old steps gave 50 %.
			self.assertEqual(largest_percent_billable_that_fits(7200, 100, 8.7, 10), 65)

	def test_value_add_counts_when_the_switch_is_on(self):
		with self._with_switch(True):
			# 2 h × p × 50 % ≤ 0.5 h → p = 50.
			self.assertEqual(largest_percent_billable_that_fits(7200, 50, 0, 0.5), 50)

	def test_everything_fits_or_nothing_does(self):
		with self._with_switch(False):
			self.assertEqual(largest_percent_billable_that_fits(3600, 100, 0, 10), 100)
			self.assertEqual(largest_percent_billable_that_fits(3600, 100, 10, 10), 0)
			self.assertEqual(largest_percent_billable_that_fits(3600, 100, 12, 10), 0)
