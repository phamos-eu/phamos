# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Values from a request reach the queries of the timesheet portal and the Timesheet Record report as
values only, and customers comment on their own Timesheets only (phamos/phamos#2522)."""

from unittest.mock import MagicMock, patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos import api
from phamos.phamos.report.timesheet_record.timesheet_record import get_data

# Closes the string it would be pasted into; harmless as a value.
QUOTED = "x' OR '1'='1"


class TestPortalTimesheets(FrappeTestCase):
	def _query(self, method, **kwargs):
		"""Run with a customer's user and return (query, values) of the last query."""
		with patch.object(api, "get_customer_for_user", return_value=QUOTED), patch.object(
			api.frappe.db, "sql", return_value=[[0]]
		) as sql:
			method(**kwargs)
		return sql.call_args.args[0], sql.call_args.args[1]

	def test_graph_passes_every_filter_as_a_value(self):
		query, values = self._query(
			api.get_graph_data, from_date="2026-01-01", to_date="2026-01-31", project=QUOTED
		)
		self.assertNotIn("OR '1'", query)
		self.assertEqual(values.count(QUOTED), 2)  # customer and project
		self.assertEqual(query.count("%s"), len(values))

	def test_graph_refuses_a_date_that_is_none(self):
		with patch.object(api, "get_customer_for_user", return_value="C"):
			self.assertRaises(frappe.ValidationError, api.get_graph_data, from_date=QUOTED)

	def test_graph_runs_on_the_database(self):
		with patch.object(api, "get_customer_for_user", return_value="does-not-exist"):
			result = api.get_graph_data(from_date="2026-01-01", to_date="2026-01-31", project=QUOTED)
		self.assertEqual(result, {"timesheets": []})

	def test_page_size_is_a_number(self):
		query, values = self._query(api.get_timesheets, limit=f"1 {QUOTED}", offset="-5")
		self.assertNotIn("OR '1'", query)
		self.assertTrue(all(isinstance(value, int) and value >= 0 for value in values[-2:]))

	def test_list_runs_on_the_database(self):
		with patch.object(api, "get_customer_for_user", return_value="does-not-exist"):
			self.assertEqual(api.get_timesheets(limit="20", offset="0"), {"timesheets": [], "total": 0})

	def test_report_passes_every_filter_as_a_value(self):
		filters = frappe._dict(from_date="2026-01-01", to_date="2026-01-31", customer=QUOTED, employee=QUOTED)
		self.assertEqual(list(get_data(filters)), [])
		with patch.object(frappe.db, "sql", return_value=[]) as sql:
			get_data(filters)
		query, values = sql.call_args.args
		self.assertNotIn("OR '1'", query)
		self.assertEqual(values.count(QUOTED), 2)  # customer and employee

	def _comment(self, own_customer):
		# now_datetime reads the time zone through frappe.get_doc when nothing has cached it yet
		frappe.get_system_settings("time_zone")
		timesheet = MagicMock(customer="Customer A")
		timesheet.check_permission.side_effect = frappe.PermissionError
		with patch.object(api.frappe, "get_doc", return_value=timesheet), patch.object(
			api, "get_customer_for_user", return_value=own_customer
		), patch.object(api.frappe.db, "commit"):
			api.update_customer_comment("TS-1", comment="Good")
		return timesheet

	def test_customer_comments_on_the_own_timesheet(self):
		self._comment("Customer A").db_set.assert_any_call("customer_comment", "Good")

	def test_comment_on_another_customers_timesheet_is_refused(self):
		self.assertRaises(frappe.PermissionError, self._comment, "Customer B")
		self.assertRaises(frappe.PermissionError, self._comment, None)
