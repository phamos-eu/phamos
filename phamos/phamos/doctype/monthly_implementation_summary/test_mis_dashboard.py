# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt
"""The MIS Connections section: every internal link points at a real table and Link field (#1629)."""

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary_dashboard import (
	get_data,
)

MIS = "Monthly Implementation Summary"


class TestMisDashboard(FrappeTestCase):
	def test_timesheets_are_shown_under_connections(self):
		data = get_data()
		self.assertEqual(data["internal_links"]["Timesheet"], ["timesheets_table", "timesheet"])
		items = [i for group in data["transactions"] for i in group["items"]]
		self.assertIn("Timesheet", items)

	def test_internal_links_match_the_doctypes(self):
		# a wrong table or field name would only show no count, so check them against the meta
		mis_meta = frappe.get_meta(MIS)
		for doctype, (table_field, link_field) in get_data()["internal_links"].items():
			table = mis_meta.get_field(table_field)
			self.assertIsNotNone(table, f"{MIS} has no field {table_field}")
			self.assertEqual(table.fieldtype, "Table")
			link = frappe.get_meta(table.options).get_field(link_field)
			self.assertIsNotNone(link, f"{table.options} has no field {link_field}")
			self.assertEqual((link.fieldtype, link.options), ("Link", doctype))
