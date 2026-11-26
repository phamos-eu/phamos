# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Unit tests for the GitLab Issue Dashboard date ranges: charts snap to full months,
Lead / Cycle Time cards use the exact picked dates."""

from datetime import date
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import getdate

from phamos.gitlab_integration.page.gitlab_issue_dashboard import gitlab_issue_dashboard as dashboard
from phamos.gitlab_integration.page.gitlab_issue_dashboard.gitlab_issue_dashboard import (
	_resolve_date_range,
)


class TestResolveDateRange(FrappeTestCase):
	def test_mid_month_range_snaps_to_full_months(self):
		self.assertEqual(
			_resolve_date_range("2026-03-15", "2026-05-10", None),
			(date(2026, 3, 1), date(2026, 5, 31)),
		)

	def test_reversed_dates_are_swapped(self):
		self.assertEqual(
			_resolve_date_range("2026-05-10", "2026-03-15", None),
			(date(2026, 3, 1), date(2026, 5, 31)),
		)

	def test_february_end_of_month(self):
		self.assertEqual(_resolve_date_range("2026-02-03", "2026-02-10", None)[1], date(2026, 2, 28))
		self.assertEqual(_resolve_date_range("2028-02-03", "2028-02-10", None)[1], date(2028, 2, 29))

	def test_year_covers_whole_year(self):
		self.assertEqual(_resolve_date_range(None, None, "2025"), (date(2025, 1, 1), date(2025, 12, 31)))

	@patch(
		"phamos.gitlab_integration.page.gitlab_issue_dashboard.gitlab_issue_dashboard.nowdate",
		return_value="2026-10-20",
	)
	def test_default_is_last_six_months(self, _nowdate):
		self.assertEqual(_resolve_date_range(None, None, None), (date(2026, 4, 1), date(2026, 10, 31)))


PROJECT = "_Test GitLab Dashboard Project"


class TestGitLabIssueDashboardDateRange(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		# Closed on 10.11 (lead 9 days, cycle 2 days) and on 20.11 (lead 19 days, cycle 4 days).
		self._closed_issue("Inside range", "2026-11-01", "2026-11-08", "2026-11-10")
		self._closed_issue("Outside range", "2026-11-01", "2026-11-16", "2026-11-20")

	def tearDown(self):
		frappe.db.rollback()

	def _closed_issue(self, title, created_at, cycle_started_at, closed_at):
		name = frappe.get_doc({"doctype": "GitLab Issue", "title": title}).insert(ignore_permissions=True).name
		# set_value skips the Link check, so the test project needs no GitLab Project record.
		frappe.db.set_value(
			"GitLab Issue",
			name,
			{
				"gitlab_project": PROJECT,
				"state": "closed",
				"created_at": f"{created_at} 09:00:00",
				"cycle_time_started_at": f"{cycle_started_at} 09:00:00",
				"closed_at": f"{closed_at} 09:00:00",
			},
			update_modified=False,
		)
		return name

	def test_exact_range_keeps_the_picked_days(self):
		self.assertEqual(
			dashboard._resolve_exact_date_range("2026-11-09", "2026-11-11", None),
			(getdate("2026-11-09"), getdate("2026-11-11")),
		)

	def test_chart_range_still_snaps_to_full_months(self):
		self.assertEqual(
			dashboard._resolve_date_range("2026-11-09", "2026-11-11", None),
			(getdate("2026-11-01"), getdate("2026-11-30")),
		)

	def test_reversed_dates_are_swapped(self):
		self.assertEqual(
			dashboard._resolve_exact_date_range("2026-11-11", "2026-11-09", None),
			(getdate("2026-11-09"), getdate("2026-11-11")),
		)

	def test_cards_count_only_issues_closed_in_the_picked_days(self):
		data = dashboard.get_gitlab_issue_dashboard_data(
			projects=[PROJECT], from_date="2026-11-09", to_date="2026-11-11"
		)

		# With the whole month these would be 14 and 3 (both issues averaged).
		self.assertEqual(data["lead_time"]["filtered"], 9)
		self.assertEqual(data["cycle_time"]["filtered"], 2)
		self.assertEqual((data["kpi_from_date"], data["kpi_to_date"]), ("2026-11-09", "2026-11-11"))
		self.assertEqual((data["from_date"], data["to_date"]), ("2026-11-01", "2026-11-30"))

	def test_whole_month_range_counts_both_issues(self):
		data = dashboard.get_gitlab_issue_dashboard_data(
			projects=[PROJECT], from_date="2026-11-01", to_date="2026-11-30"
		)

		self.assertEqual(data["lead_time"]["filtered"], 14)
		self.assertEqual(data["cycle_time"]["filtered"], 3)
