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


def _implementation_lookup(implementation):
	"""frappe.db.get_value that answers the Implementation lookup and leaves every other one
	(System Settings for the time zone, ...) to the database."""
	original = frappe.db.get_value

	def get_value(doctype, *args, **kwargs):
		if doctype == "Implementation":
			return implementation
		return original(doctype, *args, **kwargs)

	return patch.object(frappe.db, "get_value", side_effect=get_value)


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
		with patch.dict(frappe.session, {"user": "am@example.com"}):
			status = self._status(_Record(requested_hours=3), _details(limit_hours=10, account_manager="am@example.com"), used_hours=8)
		self.assertFalse(status["exceeds"])


class _Draft(_Record):
	"""A Timesheet Record as the dialog's server calls load it."""

	def __init__(self, hours=4.0, percent_billable="100", docstatus=0):
		super().__init__()
		self.name = "TR-TEST"
		self.project = "PROJ-TEST"
		self.employee = None
		self.to_time = None
		self.actual_time = hours * 3600
		self.percent_billable = percent_billable
		# 100 %: the billable hours are the same with Value Add in billing on or off (#1746).
		self.value_add = 100
		self.docstatus = docstatus
		self.flags = frappe._dict()
		self.submitted = False

	def get_billable_hours(self):
		return self.actual_time / 3600 * float(self.percent_billable) / 100

	def add_comment(self, *args, **kwargs):
		pass

	def save(self):
		pass

	def submit(self):
		self.submitted = True


class TestTimeLimitDialogActions(FrappeTestCase):
	def _call(self, method, record, used_hours, limit_hours=10):
		with patch.object(frappe, "get_doc", return_value=record), patch.object(
			tr, "check_record_access"
		), patch.object(tr, "get_enforced_time_limit_details", return_value=_details(limit_hours=limit_hours, account_manager="am@example.com")), patch.object(
			tr, "get_billable_hours_in_period_for_implementation", return_value=used_hours
		), patch.object(tr, "notify_account_manager_of_time_limit"):
			return method(record.name)

	def test_available_hours_lowers_the_billable_share(self):
		record = _Draft(hours=4, percent_billable="100")
		self._call(tr.submit_at_available_hours, record, used_hours=7)
		self.assertEqual((record.percent_billable, record.submitted), (75, True))

	def test_available_hours_never_raises_a_record_within_the_limit(self):
		record = _Draft(hours=4, percent_billable="50")
		with self.assertRaises(frappe.ValidationError):
			self._call(tr.submit_at_available_hours, record, used_hours=0)
		self.assertEqual((record.percent_billable, record.submitted), ("50", False))

	def test_available_hours_refuses_a_submitted_record(self):
		record = _Draft(hours=4, percent_billable="100", docstatus=1)
		with self.assertRaises(frappe.ValidationError):
			self._call(tr.submit_at_available_hours, record, used_hours=7)
		self.assertFalse(record.submitted)

	def test_notify_refuses_a_record_within_the_limit(self):
		with self.assertRaises(frappe.ValidationError):
			self._call(tr.notify_pm_of_time_limit, _Draft(hours=1), used_hours=0)


class TestTimeLimitSummary(FrappeTestCase):
	def test_summary_leaves_modified_alone(self):
		implementation = frappe._dict(
			enable_time_limit=1, recurring_monthly=1, time_limit_from_date=None, time_limit_to_date=None, limit_hours=10
		)
		with _implementation_lookup(implementation), patch.object(
			tr, "get_billable_hours_in_period_for_implementation", return_value=4
		), patch.object(frappe.db, "set_value") as set_value:
			values = tr.update_implementation_time_limit_summary("IMP-1")
		self.assertEqual(values["remaining_hours"], 6)
		self.assertFalse(set_value.call_args.kwargs["update_modified"])


class TestThresholdWarning(FrappeTestCase):
	def _submit(self, used_hours, requested_hours):
		implementation = frappe._dict(
			enable_time_limit=1, recurring_monthly=1, limit_hours=10, enforce_limit=0,
			warning_threshold_percent=80, account_manager="am@example.com",
		)
		with _implementation_lookup(implementation), patch.object(
			tr, "get_billable_hours_in_period_for_implementation", return_value=used_hours
		), patch.object(frappe, "msgprint"), patch.object(tr, "notify_account_manager_of_time_limit") as notify:
			tr.TimesheetRecord.check_implementation_time_limit(_Record(requested_hours=requested_hours))
		return notify.call_count

	def test_mail_when_the_record_crosses_the_threshold(self):
		self.assertEqual(self._submit(used_hours=7, requested_hours=2), 1)

	def test_no_mail_for_records_after_the_threshold(self):
		self.assertEqual(self._submit(used_hours=8.5, requested_hours=1), 0)


class TestRecordWithoutBillableHours(FrappeTestCase):
	"""Once the account manager has overshot the limit, 0 % records must still go through."""

	def test_status_does_not_exceed(self):
		with patch.object(tr, "get_enforced_time_limit_details", return_value=_details(limit_hours=10)), patch.object(
			tr, "get_billable_hours_in_period_for_implementation", return_value=12
		):
			status = tr.compute_time_limit_status(_Record(requested_hours=0))
		self.assertFalse(status["exceeds"])

	def test_submit_check_does_not_throw(self):
		implementation = frappe._dict(
			enable_time_limit=1, recurring_monthly=1, limit_hours=10, enforce_limit=1,
			warning_threshold_percent=0, account_manager="am@example.com",
		)
		with _implementation_lookup(implementation), patch.object(
			tr, "get_billable_hours_in_period_for_implementation", return_value=12
		):
			tr.TimesheetRecord.check_implementation_time_limit(_Record(requested_hours=0))


class TestNotifyOnce(FrappeTestCase):
	def test_second_notification_is_refused(self):
		record = _Draft(hours=4)
		original_exists = frappe.db.exists

		def exists(doctype, *args, **kwargs):
			return doctype == "Comment" or original_exists(doctype, *args, **kwargs)

		with patch.object(frappe, "get_doc", return_value=record), patch.object(tr, "check_record_access"), patch.object(
			tr, "get_enforced_time_limit_details", return_value=_details(account_manager="am@example.com")
		), patch.object(tr, "get_billable_hours_in_period_for_implementation", return_value=7), patch.object(
			frappe.db, "exists", side_effect=exists
		), patch.object(tr, "notify_account_manager_of_time_limit") as notify:
			with self.assertRaises(frappe.ValidationError):
				tr.notify_pm_of_time_limit(record.name)
		notify.assert_not_called()


class TestMonthlyRefresh(FrappeTestCase):
	def test_refreshes_every_monthly_implementation(self):
		with patch.object(frappe, "get_all", return_value=["IMP-1", "IMP-2"]), patch.object(
			tr, "update_implementation_time_limit_summary"
		) as update:
			tr.refresh_monthly_time_limit_summaries()
		self.assertEqual([c.args[0] for c in update.call_args_list], ["IMP-1", "IMP-2"])
