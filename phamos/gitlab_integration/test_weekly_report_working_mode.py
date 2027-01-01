# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The weekly report's time summary groups hours by Working Mode (phamos/phamos#2408)."""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.gitlab_integration import generate_weekly_report as report

MODES = ["Working Alone", "Working in the Team", "Working with Customer", "Working with other External Party"]


def _fake_get_all(doctype, **kwargs):
	return {"Project": ["PROJ-1"], "Working Mode": MODES}[doctype]


class TestWeeklyReportByWorkingMode(FrappeTestCase):
	def _breakdown(self, rows):
		rows = [frappe._dict(row) for row in rows]
		with patch.object(report.frappe, "get_all", side_effect=_fake_get_all), patch.object(
			report.frappe.db, "sql", return_value=rows
		):
			return report.get_timesheet_breakdown("IMPL-1", "2026-12-07", "2026-12-13")

	def test_hours_are_grouped_by_working_mode_in_sort_order(self):
		result = self._breakdown(
			[
				{"working_mode": "Working with Customer", "activity_type": "Execution", "hours": 2},
				{"working_mode": "Working Alone", "activity_type": "Execution", "hours": 3},
				{"working_mode": "Working with other External Party", "activity_type": "Execution", "hours": 1},
			]
		)
		self.assertEqual(result["total"], 6.0)
		self.assertEqual(
			result["by_mode"],
			[("Working Alone", 3.0), ("Working with Customer", 2.0), ("Working with other External Party", 1.0)],
		)

	def test_old_rows_are_read_from_their_activity_type(self):
		# Before #2408 the panels stored the working mode as Activity Type, in two spellings.
		result = self._breakdown(
			[
				{"working_mode": None, "activity_type": "Working alone", "hours": 1},
				{"working_mode": None, "activity_type": "Working With Team", "hours": 2},
				{"working_mode": None, "activity_type": "Working with Customer", "hours": 0.5},
				{"working_mode": "Working Alone", "activity_type": "Execution", "hours": 1},
				{"working_mode": None, "activity_type": "Execution", "hours": 4},
			]
		)
		self.assertEqual(
			result["by_mode"],
			[
				("Working Alone", 2.0),
				("Working in the Team", 2.0),
				("Working with Customer", 0.5),
				(report.UNSPECIFIED_MODE, 4.0),
			],
		)

	def test_summary_lists_one_line_per_mode(self):
		text = report.format_timesheet_breakdown({"total": 5.0, "by_mode": [("Working Alone", 3.0), ("Working with Customer", 2.0)]})
		self.assertEqual(
			text, "Total hours this week: 5.0h\n  - Working Alone: 3.0h\n  - Working with Customer: 2.0h"
		)
