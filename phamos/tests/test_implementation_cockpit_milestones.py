# Copyright (c) 2027, phamos.eu and Contributors
# See license.txt

"""The Milestones page of the Implementation Cockpit (#2551, part of #2549)."""

import random

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api.implementation_cockpit import get_chapter_burn_up, get_milestones, get_roadmap
from phamos.phamos.doctype.implementation_change.test_implementation_change import (
	CUSTOMER_USER,
	OUTSIDER_USER,
	_website_user,
)
from phamos.phamos.doctype.stakeholder_meeting.test_stakeholder_meeting import make_implementation
from phamos.tests.test_implementation_cockpit_roadmap import bars, hide_cancelled_and_confidential, make_chapter


def make_project(implementation=None):
	project = str(random.randint(10**8, 10**9))
	return (
		frappe.get_doc(
			{"doctype": "GitLab Project", "project_id": project, "title": "_Test MS", "implementation": implementation}
		)
		.insert(ignore_permissions=True)
		.name
	)


def make_milestone(project, title, **values):
	milestone = frappe.new_doc("GitLab Milestones")
	milestone.update({"title": title, "milestone_id": random.randint(10**8, 10**9), "gitlab_project": project, **values})
	return milestone.insert(ignore_permissions=True).name


def make_issue(project, milestone, state="opened", **values):
	frappe.get_doc(
		{
			"doctype": "GitLab Issue",
			"gitlab_project": project,
			"issue_id": str(random.randint(10**6, 10**9)),
			"title": "Issue",
			"state": state,
			"gitlab_milestone": milestone,
			**values,
		}
	).insert(ignore_permissions=True)


def put_on(chapter, *milestones):
	doc = frappe.get_doc("Implementation Chapter", chapter)
	for milestone in milestones:
		doc.append("gitlab_milestones", {"gitlab_milestone": milestone})
	doc.save(ignore_permissions=True)


def titles(rows):
	return [row["title"] for row in rows]


class TestCockpitMilestones(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.contact = _website_user(CUSTOMER_USER)
		_website_user(OUTSIDER_USER)

	def setUp(self):
		frappe.set_user("Administrator")
		implementation = frappe.get_doc("Implementation", make_implementation().name)
		implementation.show_on_customer_portal = 1
		implementation.append(
			"stakeholders", {"contact": self.contact, "full_name": "IC Customer", "stakeholder_organisation": "Customer"}
		)
		implementation.save()
		self.implementation = implementation.name
		self.project = make_project(self.implementation)

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_milestones_by_chapter_with_counts_and_the_rest_last(self):
		catalog, ranges, loose = (make_milestone(self.project, title) for title in ("Catalog", "Ranges", "Loose"))
		chapter = make_chapter(self.implementation, "Lead to Quote", "2026-01-01", "2026-03-01")
		put_on(chapter, ranges, catalog)
		for state in ("opened", "opened", "closed"):
			make_issue(self.project, catalog, state)
		make_issue(self.project, catalog, deleted_in_gitlab=1)

		data = get_milestones(self.implementation)
		self.assertEqual(titles(data["chapters"]), ["Lead to Quote"])
		rows = data["chapters"][0]["milestones"]
		# in the order of the chapter's list
		self.assertEqual(titles(rows), ["Ranges", "Catalog"])
		self.assertEqual([(row["open"], row["closed"]) for row in rows], [(0, 0), (2, 1)])
		self.assertEqual([row["name"] for row in data["others"]], [loose])
		self.assertEqual([p["name"] for p in data["projects"]], [self.project])

	@hide_cancelled_and_confidential
	def test_customers_see_drafts_linked_projects_and_no_confidential_or_cancelled_work(self):
		elsewhere = make_project()
		agreed_one = make_milestone(self.project, "Agreed one")
		internal_app = make_milestone(elsewhere, "Internal app")
		draft_one = make_milestone(self.project, "Draft one")
		gone_one = make_milestone(self.project, "Gone one")
		make_milestone(self.project, "Loose")
		agreed = make_chapter(self.implementation, "Agreed", "2026-01-01", "2026-03-01")
		draft = make_chapter(self.implementation, "Draft", "2026-03-02", "2026-04-01", plan=False)
		put_on(agreed, agreed_one, internal_app)
		cancelled = make_chapter(self.implementation, "Gone", "2026-04-02", "2026-05-01", plan=False)
		put_on(draft, draft_one)
		put_on(cancelled, gone_one)
		frappe.db.set_value("Implementation Chapter", cancelled, "status", "Cancelled")
		make_issue(self.project, agreed_one)
		make_issue(self.project, agreed_one, confidential=1)

		staff = get_milestones(self.implementation)
		self.assertEqual(titles(staff["chapters"]), ["Agreed", "Draft", "Gone"])
		rows = staff["chapters"][0]["milestones"]
		self.assertEqual([(r["title"], r["open"], r["hidden_from_customer"]) for r in rows], [("Agreed one", 2, False), ("Internal app", 0, True)])

		frappe.set_user(CUSTOMER_USER)
		customer = get_milestones(self.implementation)
		self.assertEqual([(c["title"], c["status"]) for c in customer["chapters"]], [("Agreed", "Planned"), ("Draft", "Draft")])
		self.assertEqual(titles(customer["chapters"][1]["milestones"]), ["Draft one"])
		rows = customer["chapters"][0]["milestones"]
		self.assertEqual([(r["title"], r["open"]) for r in rows], [("Agreed one", 1)])
		# the milestone of the Cancelled chapter does not turn up as "not in a chapter" either
		self.assertEqual(titles(customer["others"]), ["Loose"])
		self.assertEqual([p["name"] for p in customer["projects"]], [self.project])

	def test_customers_see_cancelled_chapters_and_count_confidential_issues(self):
		milestone = make_milestone(self.project, "Import")
		chapter = make_chapter(self.implementation, "Gone", "2026-01-01", "2026-03-01")
		put_on(chapter, milestone)
		make_issue(self.project, milestone, title="Open to all")
		make_issue(self.project, milestone, title="Hush", confidential=1)
		frappe.db.set_value("Implementation Chapter", chapter, "status", "Cancelled")

		frappe.set_user(CUSTOMER_USER)
		data = get_milestones(self.implementation)
		self.assertEqual([(c["title"], c["status"]) for c in data["chapters"]], [("Gone", "Cancelled")])
		self.assertEqual([(m["title"], m["open"]) for m in data["chapters"][0]["milestones"]], [("Import", 2)])
		burn_up = get_chapter_burn_up(self.implementation, chapter)
		self.assertEqual(burn_up["points"][-1]["total"], 2)
		self.assertEqual(set(bars(get_roadmap(self.implementation))), {chapter})
		# numbers only
		self.assertNotIn("Hush", frappe.as_json([data, burn_up]))

	def test_only_people_with_access(self):
		frappe.set_user(OUTSIDER_USER)
		self.assertRaises(frappe.PermissionError, get_milestones, self.implementation)
