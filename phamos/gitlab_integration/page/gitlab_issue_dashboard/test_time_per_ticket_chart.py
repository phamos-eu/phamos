import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.gitlab_integration.page.gitlab_issue_dashboard.time_per_ticket_chart import (
	bucket_hours,
	get_time_per_ticket,
	summarize_hours,
)

PROJECT = "TPT-TEST-PROJECT"
FROM_DATE = "2001-03-01"
TO_DATE = "2001-03-31"
IN_PERIOD = "2001-03-10 12:00:00"
LAST_DAY_OF_PERIOD = "2001-03-31 23:30:00"
AFTER_PERIOD = "2001-04-02 09:00:00"


def _unpack_buckets(result):
	if isinstance(result, dict):
		return result["labels"], result["counts"]
	return result[0], result[1]


def _unpack_summary(result):
	if isinstance(result, dict):
		return result["median"], result["average"], result["count"]
	return result[0], result[1], result[2]


def _make_issue(name, state="closed", closed_at=IN_PERIOD):
	issue = frappe.get_doc(
		{
			"doctype": "GitLab Issue",
			"name": name,
			"title": name,
			"gitlab_project": PROJECT,
			"state": state,
			"created_at": "2001-03-01 08:00:00",
			"closed_at": closed_at,
		}
	)
	issue.set_user_and_timestamp()
	issue.db_insert()
	return issue


def _timesheet_table_field():
	fields = [
		df.fieldname
		for df in frappe.get_meta("Timesheet").get_table_fields()
		if df.options == "Timesheet Record"
	]
	if not fields:
		raise AssertionError("Timesheet has no table field for Timesheet Record")
	return fields[0]


def _make_timesheet(issue_name, seconds, docstatus):
	timesheet = frappe.new_doc("Timesheet")
	timesheet.name = frappe.generate_hash(length=10)
	row = timesheet.append(
		_timesheet_table_field(),
		{"gitlab_issue": issue_name, "actual_time": seconds},
	)
	row.name = frappe.generate_hash(length=10)
	row.parent = timesheet.name
	timesheet.docstatus = docstatus
	row.docstatus = docstatus
	timesheet.set_user_and_timestamp()
	timesheet.db_insert()
	row.db_insert()
	return timesheet


class TestBucketHours(FrappeTestCase):
	def test_bucket_edges_include_lower_and_exclude_upper(self):
		labels, counts = _unpack_buckets(bucket_hours([0.99, 1.0, 31.99, 32.0]))

		self.assertEqual(len(labels), 7)
		self.assertEqual(list(counts), [1, 1, 0, 0, 0, 1, 1])

	def test_bucket_hours_empty_list_gives_seven_zero_buckets(self):
		labels, counts = _unpack_buckets(bucket_hours([]))

		self.assertEqual(len(labels), 7)
		self.assertEqual(list(counts), [0] * 7)


class TestSummarizeHours(FrappeTestCase):
	def test_median_with_even_count_is_mean_of_two_middle_values(self):
		median, average, count = _unpack_summary(summarize_hours([1, 2, 3, 10]))

		self.assertEqual(count, 4)
		self.assertAlmostEqual(median, 2.5)
		self.assertAlmostEqual(average, 4.0)

	def test_median_does_not_depend_on_input_order(self):
		median, average, count = _unpack_summary(summarize_hours([10, 1, 3, 2]))

		self.assertEqual(count, 4)
		self.assertAlmostEqual(median, 2.5)

	def test_median_with_odd_count_is_the_middle_value(self):
		median, average, count = _unpack_summary(summarize_hours([5, 1, 2]))

		self.assertEqual(count, 3)
		self.assertAlmostEqual(median, 2)

	def test_empty_list_has_no_median_or_average(self):
		median, average, count = _unpack_summary(summarize_hours([]))

		self.assertIsNone(median)
		self.assertIsNone(average)
		self.assertEqual(count, 0)


class TestGetTimePerTicket(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _run(self, projects=None):
		return get_time_per_ticket(
			projects=[PROJECT] if projects is None else projects,
			issue_scope="both",
			from_date=FROM_DATE,
			to_date=TO_DATE,
		)

	def test_ticket_with_only_cancelled_timesheet_is_not_counted(self):
		_make_issue("TPT-CANCELLED")
		_make_timesheet("TPT-CANCELLED", 10 * 3600, docstatus=2)

		result = self._run()

		self.assertEqual(result["count"], 0)
		self.assertEqual(sum(result["counts"]), 0)
		self.assertEqual(result["counts"][4], 0)

	def test_draft_and_submitted_timesheets_are_counted(self):
		_make_issue("TPT-CANCELLED")
		_make_timesheet("TPT-CANCELLED", 10 * 3600, docstatus=2)
		_make_issue("TPT-DRAFT")
		_make_timesheet("TPT-DRAFT", 7200, docstatus=0)
		_make_issue("TPT-SUBMITTED")
		_make_timesheet("TPT-SUBMITTED", 5400, docstatus=1)

		result = self._run()

		self.assertEqual(result["count"], 2)
		self.assertEqual(result["counts"][1], 1)
		self.assertEqual(result["counts"][2], 1)
		self.assertEqual(result["counts"][4], 0)
		self.assertAlmostEqual(result["median"], 1.75)
		self.assertAlmostEqual(result["average"], 1.75)

	def test_whole_to_day_is_included(self):
		_make_issue("TPT-LAST-DAY", closed_at=LAST_DAY_OF_PERIOD)
		_make_timesheet("TPT-LAST-DAY", 3600, docstatus=1)

		result = self._run()

		self.assertEqual(result["count"], 1)

	def test_ticket_closed_after_period_is_not_counted(self):
		_make_issue("TPT-LATE", closed_at=AFTER_PERIOD)
		_make_timesheet("TPT-LATE", 3600, docstatus=1)

		result = self._run()

		self.assertEqual(result["count"], 0)

	def test_open_ticket_is_not_counted(self):
		_make_issue("TPT-OPEN", state="opened", closed_at=None)
		_make_timesheet("TPT-OPEN", 3600, docstatus=1)

		result = self._run()

		self.assertEqual(result["count"], 0)

	def test_ticket_without_timesheet_is_not_counted(self):
		_make_issue("TPT-NO-TIME")

		result = self._run()

		self.assertEqual(result["count"], 0)
		self.assertIsNone(result["median"])
		self.assertIsNone(result["average"])

	def test_projects_can_be_sent_as_json_text(self):
		_make_issue("TPT-JSON")
		_make_timesheet("TPT-JSON", 3600, docstatus=0)

		result = self._run(projects=frappe.as_json([PROJECT]))

		self.assertEqual(result["count"], 1)
