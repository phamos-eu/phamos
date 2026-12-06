import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now

from phamos.gitlab_integration.page.gitlab_issue_dashboard.time_per_ticket_chart import (
	bucket_hours,
	get_time_per_ticket,
	summarize_hours,
)

BUCKET_COUNT = 7


def _buckets(hours):
	result = bucket_hours(hours)
	if isinstance(result, dict):
		return list(result['labels']), list(result['counts'])
	labels, counts = result
	return list(labels), list(counts)


def _summary(hours):
	result = summarize_hours(hours)
	if isinstance(result, dict):
		return result['median'], result['average'], result['count']
	median, average, count = result
	return median, average, count


def _stamp(doc):
	doc.owner = 'Administrator'
	doc.modified_by = 'Administrator'
	doc.creation = doc.modified = now()


def _make_issue(project, closed_at):
	# db_insert skips validation, so only the fields the chart reads are set.
	name = 'TPT-' + frappe.generate_hash(length=10)
	doc = frappe.get_doc(
		{
			'doctype': 'GitLab Issue',
			'name': name,
			'title': name,
			'state': 'closed',
			'gitlab_project': project,
			'created_at': '2026-01-05 09:00:00',
			'closed_at': closed_at,
		}
	)
	_stamp(doc)
	doc.db_insert()
	return name


def _make_timesheet(issue, hours, docstatus):
	table_fields = frappe.get_meta('Timesheet').get_table_fields()
	fieldname = next((df.fieldname for df in table_fields if df.options == 'Timesheet Record'), None)
	assert fieldname, 'Timesheet has no table field for Timesheet Record'

	timesheet = frappe.get_doc(
		{
			'doctype': 'Timesheet',
			'name': 'TPT-TS-' + frappe.generate_hash(length=10),
			'docstatus': docstatus,
		}
	)
	_stamp(timesheet)
	timesheet.db_insert()

	record = frappe.get_doc(
		{
			'doctype': 'Timesheet Record',
			'name': frappe.generate_hash(length=10),
			'parent': timesheet.name,
			'parenttype': 'Timesheet',
			'parentfield': fieldname,
			'idx': 1,
			'gitlab_issue': issue,
			'actual_time': hours * 3600,
		}
	)
	_stamp(record)
	record.db_insert()


class TestTimePerTicketChart(FrappeTestCase):
	def setUp(self):
		frappe.set_user('Administrator')

	def tearDown(self):
		frappe.set_user('Administrator')
		frappe.db.rollback()

	def _assert_only_bucket(self, hours, index):
		_labels, counts = _buckets([hours])
		expected = [0] * BUCKET_COUNT
		expected[index] = 1
		self.assertEqual(counts, expected)

	# bucket_hours

	def test_bucket_hours_has_seven_buckets_ending_in_32_plus(self):
		labels, counts = _buckets([])
		self.assertEqual(len(labels), BUCKET_COUNT)
		self.assertEqual(len(counts), BUCKET_COUNT)
		self.assertEqual(labels[-1], '32+')

	def test_bucket_hours_below_one_goes_to_first_bucket(self):
		self._assert_only_bucket(0.99, 0)

	def test_bucket_hours_exactly_one_goes_to_second_bucket(self):
		self._assert_only_bucket(1.0, 1)

	def test_bucket_hours_just_below_32_goes_to_16_32(self):
		self._assert_only_bucket(31.99, 5)

	def test_bucket_hours_exactly_32_goes_to_last_bucket(self):
		self._assert_only_bucket(32.0, 6)

	def test_bucket_hours_counts_add_up(self):
		_labels, counts = _buckets([0.5, 1.0, 1.5, 3, 7.99, 8, 20, 40, 100])
		self.assertEqual(counts, [1, 2, 1, 1, 1, 1, 2])
		self.assertEqual(sum(counts), 9)

	def test_bucket_hours_empty_list_gives_all_zero(self):
		_labels, counts = _buckets([])
		self.assertEqual(counts, [0] * BUCKET_COUNT)

	# summarize_hours

	def test_summarize_hours_even_count_median_is_mean_of_middle_two(self):
		median, average, count = _summary([1, 2, 3, 10])
		self.assertEqual(median, 2.5)
		self.assertEqual(average, 4.0)
		self.assertEqual(count, 4)

	def test_summarize_hours_odd_count_median_is_middle_value(self):
		median, average, count = _summary([9, 1, 5])
		self.assertEqual(median, 5)
		self.assertEqual(average, 5)
		self.assertEqual(count, 3)

	def test_summarize_hours_empty_list_has_no_median_or_average(self):
		median, average, count = _summary([])
		self.assertIsNone(median)
		self.assertIsNone(average)
		self.assertEqual(count, 0)

	# get_time_per_ticket

	def test_cancelled_timesheet_ticket_is_not_counted(self):
		project = 'TPT-PROJECT-' + frappe.generate_hash(length=8)
		cancelled_only = _make_issue(project, '2026-03-10 12:00:00')
		_make_timesheet(cancelled_only, 5, 2)

		draft_issue = _make_issue(project, '2026-03-11 12:00:00')
		_make_timesheet(draft_issue, 2, 0)

		submitted_issue = _make_issue(project, '2026-03-12 12:00:00')
		_make_timesheet(submitted_issue, 3, 1)

		result = get_time_per_ticket([project], 'both', '2026-03-01', '2026-03-31')

		# The cancelled ticket would make this 3 and put one ticket in 4-8.
		self.assertEqual(result['count'], 2)
		self.assertEqual(result['counts'], [0, 0, 2, 0, 0, 0, 0])
		self.assertEqual(result['median'], 2.5)
		self.assertEqual(result['average'], 2.5)

	def test_ticket_without_timesheet_is_not_counted(self):
		project = 'TPT-PROJECT-' + frappe.generate_hash(length=8)
		_make_issue(project, '2026-03-10 12:00:00')

		result = get_time_per_ticket([project], 'both', '2026-03-01', '2026-03-31')

		self.assertEqual(result['count'], 0)
		self.assertEqual(result['counts'], [0] * BUCKET_COUNT)
		self.assertIsNone(result['median'])
		self.assertIsNone(result['average'])

	def test_ticket_closed_late_on_to_date_is_counted(self):
		project = 'TPT-PROJECT-' + frappe.generate_hash(length=8)
		issue = _make_issue(project, '2026-03-31 23:30:00')
		_make_timesheet(issue, 1, 1)

		result = get_time_per_ticket([project], 'both', '2026-03-01', '2026-03-31')

		self.assertEqual(result['count'], 1)
		self.assertEqual(result['counts'][1], 1)
