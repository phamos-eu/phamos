# Copyright (c) 2027, phamos.eu and Contributors
# See license.txt

"""The report "Module Coverage of Timesheets" (#2564): which path a record's hours take to a module."""

import frappe
from frappe.desk.query_report import run
from phamos.tests.compat import FrappeTestCase

from phamos.phamos.doctype.stakeholder_meeting.test_stakeholder_meeting import make_implementation
from phamos.phamos.report.module_coverage_of_timesheets.module_coverage_of_timesheets import PATHS, execute
from phamos.setup.implementation_cockpit import IMPLEMENTATION_ROLE
from phamos.tests.test_implementation_cockpit import _project
from phamos.tests.test_implementation_cockpit_milestones import make_milestone, make_project, put_on
from phamos.tests.test_implementation_cockpit_roadmap import make_chapter

REPORT = "Module Coverage of Timesheets"


def make_user(*roles):
	return (
		frappe.get_doc(
			{
				"doctype": "User",
				"email": f"{frappe.generate_hash(length=10)}@example.com",
				"first_name": "Coverage",
				"send_welcome_email": 0,
				"user_type": "System User",
				"roles": [{"role": role} for role in roles],
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


class TestModuleCoverageOfTimesheets(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		implementation = make_implementation()
		self.implementation, self.customer = implementation.name, implementation.customer
		self.project = _project(frappe.generate_hash(length=10), self.implementation, self.customer)
		self.gitlab_project = make_project(self.implementation)
		self.selling, self.stock = (self.make_module(title) for title in ("Selling", "Stock"))

	def tearDown(self):
		frappe.set_user("Administrator")

	def make_module(self, title):
		name = f"_Test {title} {frappe.generate_hash(length=6)}"
		doc = frappe.get_doc({"doctype": "Implementation Module", "module_name": name, "name": name})
		doc.db_insert()
		return doc.name

	def feature(self, module):
		doc = frappe.get_doc(
			{
				"doctype": "Implementation Feature",
				"name": frappe.generate_hash(length=10),
				"implementation": self.implementation,
				"module": module,
			}
		)
		doc.db_insert()
		return doc.name

	def issue(self, **values):
		doc = frappe.get_doc(
			{
				"doctype": "GitLab Issue",
				"name": frappe.generate_hash(length=10),
				"gitlab_project": self.gitlab_project,
				"title": "Issue",
				"state": "opened",
				**values,
			}
		)
		doc.db_insert()
		return doc.name

	def milestone_of(self, module):
		milestone = make_milestone(self.gitlab_project, "Catalog")
		chapter = make_chapter(self.implementation, f"Chapter {milestone}", "2026-01-01", "2026-03-01", module=module, plan=False)
		put_on(chapter, milestone)
		return milestone

	def project_row(self, module, project=None):
		frappe.get_doc(
			{
				"doctype": "Implementation Item",
				"name": frappe.generate_hash(length=10),
				"parent": self.implementation,
				"parenttype": "Implementation",
				"parentfield": "modules",
				"idx": 99,
				"module": module,
				"project": project or self.project,
			}
		).db_insert()

	def book(self, hours, billable=0, project=None, docstatus=1, day="2026-01-10", **values):
		frappe.get_doc(
			{
				"doctype": "Timesheet Record",
				"name": frappe.generate_hash(length=10),
				"project": self.project if project is None else project,
				"from_time": f"{day} 09:00:00",
				"actual_time": hours * 3600,
				"billable_hours": billable,
				"docstatus": docstatus,
				**values,
			}
		).db_insert()

	def rows(self, **filters):
		return execute(filters)[1]

	def row(self, **filters):
		"""The row of the test's Implementation."""
		rows = self.rows(implementation=self.implementation, **filters)
		return frappe._dict(rows[0]) if rows else None

	def assertHours(self, **expected):
		row = self.row()
		self.assertEqual({field: row[field] for field in (*PATHS, "several", "none") if row[field]}, expected)
		self.assertEqual(row.booked, sum(expected.values()))

	def test_each_path(self):
		self.book(1, gitlab_parent_issue=self.issue(gitlab_milestone=self.milestone_of(self.selling)))
		self.assertHours(chapter=1)
		self.book(2, gitlab_parent_issue=self.issue(implementation_feature=self.feature(self.selling)))
		self.assertHours(chapter=1, feature=2)
		self.book(4)
		self.assertHours(chapter=1, feature=2, none=4)
		self.project_row(self.selling)
		self.assertHours(chapter=1, feature=2, project_row=4)

	def test_the_chapter_wins_over_feature_and_project_row(self):
		self.project_row(self.stock)
		issue = self.issue(
			gitlab_milestone=self.milestone_of(self.selling), implementation_feature=self.feature(self.stock)
		)
		self.book(3, gitlab_parent_issue=issue)
		self.assertHours(chapter=3)

	def test_an_issue_without_a_milestone_counts_for_its_parent(self):
		parent = self.issue(gitlab_milestone=self.milestone_of(self.selling))
		self.book(2, gitlab_issue=self.issue(parent_issue=parent), gitlab_parent_issue=parent)
		self.assertHours(chapter=2)

	def test_several_modules_and_a_later_path_that_is_exact(self):
		self.project_row(self.selling)
		self.project_row(self.stock)
		self.book(5)
		self.assertHours(several=5)
		# two modules on the first path, but one on the next
		milestone = self.milestone_of(self.selling)
		chapter = make_chapter(self.implementation, "Second", "2026-01-01", "2026-03-01", module=self.stock, plan=False)
		frappe.get_doc(
			{
				"doctype": "Implementation Chapter Milestone",
				"name": frappe.generate_hash(length=10),
				"parent": chapter,
				"parenttype": "Implementation Chapter",
				"parentfield": "gitlab_milestones",
				"gitlab_milestone": milestone,
			}
		).db_insert()
		issue = self.issue(gitlab_milestone=milestone, implementation_feature=self.feature(self.stock))
		self.book(1, gitlab_parent_issue=issue)
		self.assertHours(several=5, feature=1)

	def test_only_submitted_records_in_the_period(self):
		self.book(1, billable=0.5)
		self.book(2, docstatus=0)
		self.book(4, docstatus=2)
		self.book(8, day="2026-02-28")
		self.assertEqual((self.row().booked, self.row().billable), (9, 0.5))
		self.assertEqual(self.row(to_date="2026-01-31").booked, 1)
		# the last day counts in full
		self.assertEqual(self.row(from_date="2026-02-01", to_date="2026-02-28").booked, 8)
		self.assertIsNone(self.row(from_date="2026-03-01"))
		self.assertRaises(frappe.ValidationError, self.row, from_date="2026-02-01", to_date="2026-01-01")

	def test_hours_without_an_implementation_and_the_total(self):
		def last_two():
			rows = self.rows(from_date="1999-05-01", to_date="1999-05-31")
			return [(row["implementation"], row["booked"], row["none"], row["none_percent"]) for row in rows[-2:]]

		self.project_row(self.selling)
		self.book(3, day="1999-05-03")
		self.book(1, day="1999-05-03", project=_project(frappe.generate_hash(length=10), None, self.customer))
		self.book(2, day="1999-05-04", project="")
		self.assertEqual(last_two(), [("Without Implementation", 3, 3, 100), ("Total", 6, 3, 50)])
		# a filter on the customer leaves them out
		rows = self.rows(from_date="1999-05-01", to_date="1999-05-31", customer=self.customer)
		self.assertEqual([row["implementation"] for row in rows], [self.implementation, "Total"])

	def test_who_may_run_it_and_what_they_see(self):
		self.book(1)
		other = make_implementation().name
		self.book(2, project=_project(frappe.generate_hash(length=10), other, self.customer))
		member, colleague = make_user(IMPLEMENTATION_ROLE), make_user("Employee", "Projects User")
		frappe.get_doc(
			{"doctype": "User Permission", "user": member, "allow": "Implementation", "for_value": self.implementation}
		).insert(ignore_permissions=True)

		frappe.set_user(member)
		rows = run(REPORT, filters={})["result"]
		self.assertEqual([row["implementation"] for row in rows], [self.implementation, "Total"])
		self.assertEqual(rows[-1]["booked"], 1)
		self.assertFalse(frappe.has_permission("Timesheet Record", "read"))

		frappe.set_user(colleague)
		self.assertRaises(frappe.PermissionError, run, REPORT, filters={})
