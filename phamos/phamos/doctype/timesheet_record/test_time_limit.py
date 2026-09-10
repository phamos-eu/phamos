# Copyright (c) 2026, Phamos GmbH and Contributors
# See license.txt

"""Booking limits per Implementation (phamos/phamos#798): when a stop runs into the time limit."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.phamos.doctype.timesheet_record import timesheet_record as tr


class _Record:
	def __init__(self, implementation="IMP-1", requested_hours=2.0):
		self.implementation = implementation
		self.requested_hours = requested_hours

	def get_implementation(self):
		return self.implementation

	def get_billable_hours(self):
		return self.requested_hours


def _details(limit_hours=10, account_manager=None):
	return frappe._dict(
		limit_hours=limit_hours, account_manager=account_manager, from_date="2026-12-01", to_date="2026-12-31"
	)


class TestComputeTimeLimitStatus(FrappeTestCase):
	def _status(self, record, details, used_hours=0):
		with patch.object(tr, "get_enforced_time_limit_details", return_value=details), patch.object(
			tr, "get_billable_hours_in_period_for_implementation", return_value=used_hours
		):
			return tr.compute_time_limit_status(record)

	def test_no_implementation_never_exceeds(self):
		self.assertEqual(self._status(_Record(implementation=None), _details()), {"exceeds": False})

	def test_limit_not_enforced_never_exceeds(self):
		self.assertEqual(self._status(_Record(), None, used_hours=50), {"exceeds": False})

	def test_within_the_limit(self):
		status = self._status(_Record(requested_hours=2), _details(limit_hours=10), used_hours=8)
		self.assertFalse(status["exceeds"])
		self.assertEqual(status["remaining_hours"], 2)

	def test_over_the_limit(self):
		status = self._status(_Record(requested_hours=3), _details(limit_hours=10), used_hours=8)
		self.assertTrue(status["exceeds"])
		self.assertEqual((status["remaining_hours"], status["requested_hours"]), (2, 3))

	def test_account_manager_may_book_over_the_limit(self):
		with patch.object(frappe.session, "user", "am@example.com"):
			status = self._status(_Record(requested_hours=3), _details(limit_hours=10, account_manager="am@example.com"), used_hours=8)
		self.assertFalse(status["exceeds"])
