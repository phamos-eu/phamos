# Copyright (c) 2027, phamos.eu and Contributors
# See license.txt

"""Hour estimates on chapters and milestones, and the hours spent on them (#2553, part of #2549)."""

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api.implementation_cockpit import get_changes, get_milestones, get_roadmap
from phamos.phamos.doctype.implementation_change.implementation_change import agree_change, propose_change
from phamos.phamos.doctype.implementation_change.test_implementation_change import CUSTOMER_USER, _website_user
from phamos.phamos.doctype.stakeholder_meeting.test_stakeholder_meeting import make_implementation
from phamos.tests.test_implementation_cockpit import _project, _timesheet
from phamos.tests.test_implementation_cockpit_milestones import make_milestone, make_project, put_on
from phamos.tests.test_implementation_cockpit_roadmap import bars, hide_cancelled_and_confidential, make_chapter


class TestCockpitHours(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.contact = _website_user(CUSTOMER_USER)

	def setUp(self):
		frappe.set_user("Administrator")
		implementation = frappe.get_doc("Implementation", make_implementation().name)
		implementation.show_on_customer_portal = 1
		implementation.append(
			"stakeholders", {"contact": self.contact, "full_name": "IC Customer", "stakeholder_organisation": "Customer"}
		)
		implementation.save()
		self.implementation, self.customer = implementation.name, implementation.customer
		self.gitlab_project = make_project(self.implementation)
		self.project = _project(frappe.generate_hash(length=10), self.implementation, self.customer)
		self.milestone = make_milestone(self.gitlab_project, "Catalog")
		self.chapter = make_chapter(self.implementation, "Lead to Quote", "2026-01-01", "2026-03-01", plan=False)
		put_on(self.chapter, self.milestone)

	def tearDown(self):
		frappe.set_user("Administrator")

	def issue(self, milestone=None, parent=None):
		return (
			frappe.get_doc(
				{
					"doctype": "GitLab Issue",
					"gitlab_project": self.gitlab_project,
					"issue_id": str(int(frappe.generate_hash(length=7), 16)),
					"title": "Issue",
					"state": "opened",
					"gitlab_milestone": milestone,
					"parent_issue": parent,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def book(self, hours, issue=None, parent=None, billable=0, project=None, docstatus=1):
		"""A timesheet as submitting a Timesheet Record leaves it."""
		timesheet = _timesheet(
			frappe.generate_hash(length=10), project or self.project, self.customer, "2026-01-10", hours, billable
		)
		frappe.get_doc(
			{
				"doctype": "Timesheet Record",
				"name": frappe.generate_hash(length=10),
				"timesheet": timesheet,
				"gitlab_issue": issue,
				"gitlab_parent_issue": parent,
				"docstatus": docstatus,
			}
		).db_insert()

	def set_estimate(self, low, high, milestone=None):
		doc = frappe.get_doc("Implementation Chapter", self.chapter)
		row = doc.gitlab_milestones[0] if milestone else doc
		row.estimate_from, row.estimate_to = low, high
		doc.save(ignore_permissions=True)

	def figures(self):
		data = get_milestones(self.implementation)
		chapter = next(c for c in data["chapters"] if c["name"] == self.chapter)
		return chapter["hours_spent"], data["hours"]["not_attributable"], data["hours"]["total"]

	def test_hours_by_the_milestone_of_the_issue(self):
		parent = self.issue(self.milestone)
		child_without_milestone = self.issue(parent=parent)
		loose = self.issue(make_milestone(self.gitlab_project, "Loose"))
		# an issue without a parent is stored in gitlab_parent_issue (issue_refs.py)
		self.book(2, parent=parent)
		self.assertEqual(self.figures(), (2, 0, 2))
		# all hours count, billable or not; a child without a milestone counts for its parent's
		self.book(3, issue=child_without_milestone, parent=parent, billable=3)
		self.assertEqual(self.figures(), (5, 0, 5))
		# no issue, and an issue in a milestone of no chapter
		self.book(1)
		self.book(4, parent=loose)
		self.assertEqual(self.figures(), (5, 5, 10))
		# timesheets of another implementation stay out, whatever issue they name
		other = make_implementation().name
		self.book(7, parent=parent, project=_project(frappe.generate_hash(length=10), other, self.customer))
		self.assertEqual(self.figures(), (5, 5, 10))

		chapter = bars(get_roadmap(self.implementation))[self.chapter]
		self.assertEqual((chapter["estimate_to"], chapter["hours_spent"]), (None, 5))

	@hide_cancelled_and_confidential
	def test_customers_get_the_chapter_figures_but_not_the_split_by_milestone(self):
		self.set_estimate(40, 60)
		self.set_estimate(10, 20, milestone=True)
		self.book(2, parent=self.issue(self.milestone))
		chapter = frappe.get_doc("Implementation Chapter", self.chapter)
		chapter.run_method("validate")

		staff = get_milestones(self.implementation)["chapters"][0]
		row = staff["milestones"][0]
		self.assertEqual((row["estimate_from"], row["estimate_to"], row["hours_spent"]), (10, 20, 2))

		# on a Draft chapter too
		frappe.set_user(CUSTOMER_USER)
		seen = get_milestones(self.implementation)["chapters"][0]
		self.assertEqual(seen["status"], "Draft")
		self.assertEqual((seen["estimate_from"], seen["estimate_to"], seen["hours_spent"]), (40, 60, 2))
		self.assertFalse({"estimate_from", "estimate_to", "hours_spent"} & set(seen["milestones"][0]))

		# a Cancelled chapter is not shown to the customer; its hours are no chapter's for them
		frappe.db.set_value("Implementation Chapter", self.chapter, "status", "Cancelled")
		data = get_milestones(self.implementation)
		self.assertEqual((data["chapters"], data["hours"]), ([], {"total": 2, "not_attributable": 2}))

	def test_an_agreed_estimate_changes_by_proposal_only(self):
		self.set_estimate(40, 60)
		from phamos.phamos.doctype.implementation_chapter.implementation_chapter import set_as_planned

		set_as_planned(self.chapter)
		self.assertRaises(frappe.ValidationError, self.set_estimate, 50, 80)
		# the split by milestone stays phamos' own
		self.set_estimate(10, 20, milestone=True)

		def propose(low, high):
			return propose_change(
				self.implementation,
				"Implementation Chapter",
				"Estimate",
				{"estimate_from": low, "estimate_to": high},
				self.chapter,
				reason="More imports than expected",
			)

		for low, high in ((90, 80), (-5, 80), (50, float("inf")), (50, "many")):
			with self.subTest(low=low, high=high):
				self.assertRaises(frappe.ValidationError, propose, low, high)
		name = propose(50, 80)
		self.assertRaises(frappe.ValidationError, propose, 55, 85)  # one open proposal at a time

		frappe.set_user(CUSTOMER_USER)
		change = next(row for row in get_changes(self.implementation)["changes"] if row["name"] == name)
		self.assertEqual({v["field"]: (v["old"], v["new"]) for v in change["values"]}, {"estimate_from": (40, 50), "estimate_to": (60, 80)})
		agree_change(name)
		frappe.set_user("Administrator")
		self.assertEqual(
			frappe.db.get_value("Implementation Chapter", self.chapter, ["estimate_from", "estimate_to"]), (50, 80)
		)
