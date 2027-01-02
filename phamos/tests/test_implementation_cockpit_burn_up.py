# Copyright (c) 2027, phamos.eu and Contributors
# See license.txt

"""Burn-up of a chapter and its scope since the baseline (#2554, part of #2549)."""

from datetime import date, datetime, timedelta

import frappe
from phamos.tests.compat import FrappeTestCase
from frappe.utils import add_days, getdate, now_datetime, today

from phamos.api.implementation_cockpit import get_burn_ups, get_chapter_burn_up, get_milestone_burn_up, get_milestones
from phamos.gitlab_integration.gitlab_utils import _system_to_utc
from phamos.phamos.doctype.implementation_baseline.implementation_baseline import create_baseline
from phamos.phamos.doctype.implementation_chapter.burn_up import burn_up_points, chapter_stays, pace, scope_since
from phamos.phamos.doctype.implementation_change.test_implementation_change import CUSTOMER_USER, _website_user
from phamos.phamos.doctype.stakeholder_meeting.test_stakeholder_meeting import make_implementation
from phamos.tests.test_implementation_cockpit_milestones import make_milestone, make_project, put_on
from phamos.tests.test_implementation_cockpit_roadmap import hide_cancelled_and_confidential, make_chapter


def at(day, hour=10):
	return datetime(2026, 1, day, hour)


class TestBurnUp(FrappeTestCase):
	"""The chapter has the milestones A and B; C is another chapter's."""

	def issue(self, *history, closed=None):
		return (chapter_stays(history, {"A", "B"}), closed)

	def points(self, *issues):
		return [(p["date"].day, p["total"], p["closed"]) for p in burn_up_points(issues, lambda m: m.date())]

	def test_an_issue_counts_from_the_day_it_enters_the_chapter(self):
		issue = self.issue(("C", at(1), at(5)), ("A", at(5), None), closed=at(8))
		self.assertEqual(self.points(issue), [(5, 1, 0), (8, 1, 1)])

	def test_a_move_inside_the_chapter_changes_nothing(self):
		issue = self.issue(("A", at(1), at(5)), ("B", at(5), None))
		self.assertEqual(self.points(issue), [(1, 1, 0)])
		self.assertEqual(scope_since([issue], at(3))["added"], 0)

	def test_a_closed_issue_that_leaves_takes_both_lines_down(self):
		issue = self.issue(("A", at(1), at(9)), ("C", at(9), None), closed=at(4))
		self.assertEqual(self.points(issue), [(1, 1, 0), (4, 1, 1), (9, 0, 0)])

	def test_scope_since(self):
		issues = [
			self.issue(("A", at(1), None), closed=at(12)),
			self.issue(("A", at(1), None), closed=at(3)),
			self.issue(("A", at(1), at(11)), ("C", at(11), None)),
			self.issue(("A", at(12), None)),
			# came and left
			self.issue(("A", at(12), at(13))),
			# left and came back
			self.issue(("A", at(1), at(11)), ("C", at(11), at(12)), ("A", at(12), None)),
			# gone before
			self.issue(("A", at(1), at(5)), ("C", at(5), None)),
		]
		self.assertEqual(
			scope_since(issues, at(10)),
			{"before": 4, "added": 2, "closed": 1, "moved_out": 2, "moved_to": {"C": 1, None: 1}},
		)

	def test_pace_counts_today_and_the_days_before(self):
		issues = [self.issue(("A", at(3), None), closed=at(10)), self.issue(("A", at(4), None))]
		rows = pace(issues, lambda m: m.date(), date(2026, 1, 10))
		self.assertEqual(rows, [{"days": 7, "added": 1, "closed": 1}, {"days": 30, "added": 2, "closed": 1}])

	def test_closed_before_it_came_is_no_pace(self):
		issue = self.issue(("A", at(9), None), closed=at(1))
		self.assertEqual(self.points(issue), [(9, 1, 1)])
		self.assertEqual(pace([issue], lambda m: m.date(), date(2026, 1, 10))[0], {"days": 7, "added": 1, "closed": 0})


class TestCockpitBurnUp(FrappeTestCase):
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
		self.implementation = implementation.name
		self.project = make_project(self.implementation)
		self.milestone, self.other = (make_milestone(self.project, title) for title in ("Catalog", "Later"))
		self.chapter = make_chapter(self.implementation, "Lead to Quote", "2026-01-01", "2026-03-01")
		self.later = make_chapter(self.implementation, "Phase 2", "2026-04-01", "2026-06-01", plan=False)
		put_on(self.chapter, self.milestone)
		put_on(self.later, self.other)

	def tearDown(self):
		frappe.set_user("Administrator")

	def issue(self, opened, moved=None, **values):
		"""An issue opened in the chapter's milestone and, at `moved`, put into the later chapter's."""
		issue = frappe.get_doc(
			{
				"doctype": "GitLab Issue",
				"gitlab_project": self.project,
				"issue_id": str(int(frappe.generate_hash(length=7), 16)),
				"title": "Issue",
				"state": "opened",
				"created_at": opened,
				"gitlab_milestone": self.other if moved else self.milestone,
				**values,
			}
		).insert(ignore_permissions=True)
		self.ledger(issue.name, self.milestone, opened, moved)
		if moved:
			self.ledger(issue.name, self.other, moved)
		return issue.name

	def ledger(self, issue, milestone, added, removed=None):
		frappe.get_doc(
			{
				"doctype": "GitLab Issue Milestone Ledger",
				"gitlab_issue": issue,
				"milestone_id": milestone,
				"added_at": added,
				"removed_at": removed,
				"gitlab_event_id": frappe.generate_hash(length=12),
			}
		).insert(ignore_permissions=True)

	@hide_cancelled_and_confidential
	def test_issues_opened_after_the_baseline_on_the_same_day_are_added(self):
		now = _system_to_utc(now_datetime())
		for _i in range(4):
			self.issue(now - timedelta(days=40))
		baseline = create_baseline(self.implementation)
		frappe.db.set_value("Implementation Baseline", baseline.name, "creation", now_datetime() - timedelta(seconds=30))
		for _i in range(2):
			self.issue(now)
		self.issue(now, moved=now + timedelta(seconds=5))

		data = get_chapter_burn_up(self.implementation, self.chapter)
		self.assertEqual((data["points"][-1]["total"], data["points"][-1]["closed"]), (6, 0))
		since = data["since"]
		self.assertEqual((since["kind"], since["before"], since["added"], since["moved_out"]), ("baseline", 4, 3, 1))
		self.assertEqual(since["moved_to"], [{"chapter": "Phase 2", "issues": 1}])

		# the later chapter is a Draft, which the customer sees
		frappe.set_user(CUSTOMER_USER)
		self.assertEqual(get_chapter_burn_up(self.implementation, self.chapter)["since"]["moved_to"], since["moved_to"])
		self.assertEqual(get_chapter_burn_up(self.implementation, self.later)["points"][-1]["total"], 1)

		# once it is cancelled, the customer learns that an issue left, not where it went
		frappe.db.set_value("Implementation Chapter", self.later, "status", "Cancelled")
		since = get_chapter_burn_up(self.implementation, self.chapter)["since"]
		self.assertEqual(since["moved_to"], [{"chapter": None, "issues": 1}])
		self.assertRaises(frappe.PermissionError, get_chapter_burn_up, self.implementation, self.later)

	def test_a_baseline_saved_later_counts_from_its_date(self):
		create_baseline(self.implementation, baseline_date=add_days(today(), -5))
		self.issue(_system_to_utc(now_datetime()) - timedelta(days=2))
		since = get_chapter_burn_up(self.implementation, self.chapter)["since"]
		self.assertEqual((since["date"], since["added"]), (getdate(add_days(today(), -5)), 1))

	def test_a_chapter_outside_the_baseline_counts_from_its_planned_date(self):
		create_baseline(self.implementation)
		added = make_chapter(self.implementation, "Added later", "2026-05-01", "2026-06-01")
		self.assertEqual(get_chapter_burn_up(self.implementation, added)["since"]["kind"], "planned")
		self.assertEqual(get_chapter_burn_up(self.implementation, self.chapter)["since"]["kind"], "baseline")

	@hide_cancelled_and_confidential
	def test_who_sees_which_issues(self):
		opened = datetime(2026, 1, 5, 23, 30)
		self.issue(opened)
		self.issue(opened, confidential=1)
		self.issue(opened, deleted_in_gitlab=1)
		unlinked = make_project()
		internal = make_milestone(unlinked, "phamos only")
		put_on(self.chapter, internal)
		# not synced yet: counts from the day it was opened
		frappe.get_doc(
			{
				"doctype": "GitLab Issue",
				"gitlab_project": unlinked,
				"issue_id": "1",
				"title": "Issue",
				"state": "opened",
				"created_at": opened,
				"gitlab_milestone": internal,
			}
		).insert(ignore_permissions=True)

		data = get_chapter_burn_up(self.implementation, self.chapter)
		self.assertEqual((data["points"][-1]["total"], data["without_history"]), (3, 1))
		frappe.set_user(CUSTOMER_USER)
		data = get_chapter_burn_up(self.implementation, self.chapter)
		self.assertEqual((data["points"][-1]["total"], data["without_history"]), (1, 0))

	def test_every_line_has_its_own_curve(self):
		second = make_milestone(self.project, "Prices")
		put_on(self.chapter, second)
		loose = make_milestone(self.project, "Loose")
		now = _system_to_utc(now_datetime())
		self.issue(now - timedelta(days=9), state="closed", closed_at=now - timedelta(days=2))
		self.issue(now - timedelta(days=9), moved=now - timedelta(days=3))
		for milestone in (second, loose):
			issue = self.issue(now - timedelta(days=5), gitlab_milestone=milestone)
			frappe.db.set_value("GitLab Issue Milestone Ledger", {"gitlab_issue": issue}, "milestone_id", milestone)

		for user in ("Administrator", CUSTOMER_USER):
			frappe.set_user(user)
			curves = get_burn_ups(self.implementation)
			page = get_milestones(self.implementation)
			# the curve ends at the counts beside it, and opens as the same curve
			rows = [(m, curves["milestones"][m["name"]]) for c in page["chapters"] for m in c["milestones"]]
			rows += [(m, curves["milestones"][m["name"]]) for m in page["others"]]
			self.assertEqual(len(rows), 4)
			for row, points in rows:
				self.assertEqual((points[-1]["total"], points[-1]["closed"]), (row["open"] + row["closed"], row["closed"]))
				self.assertEqual(points, get_milestone_burn_up(self.implementation, row["name"])["points"])
			for chapter in page["chapters"]:
				detail = get_chapter_burn_up(self.implementation, chapter["name"])
				self.assertEqual(curves["chapters"][chapter["name"]], detail["points"])
			self.assertEqual(curves["chapters"][self.chapter][-1]["total"], 2)

	def test_scope_of_a_milestone_counts_from_the_baseline_of_its_chapter(self):
		second = make_milestone(self.project, "Prices")
		put_on(self.chapter, second)
		create_baseline(self.implementation, baseline_date=add_days(today(), -5))
		now = _system_to_utc(now_datetime())
		self.issue(now - timedelta(days=9))
		issue = self.issue(now - timedelta(days=9), gitlab_milestone=second)
		moved = now - timedelta(days=1)
		frappe.db.set_value("GitLab Issue Milestone Ledger", {"gitlab_issue": issue}, "removed_at", moved)
		self.ledger(issue, second, moved)

		since = get_milestone_burn_up(self.implementation, self.milestone)["since"]
		self.assertEqual((since["kind"], since["before"], since["moved_out"]), ("baseline", 2, 1))
		self.assertEqual(since["moved_to"], [{"milestone": "Prices", "issues": 1}])
		# a move inside the chapter changes nothing for the chapter
		self.assertEqual(get_chapter_burn_up(self.implementation, self.chapter)["since"]["moved_out"], 0)
		loose = make_milestone(self.project, "Loose")
		self.assertIsNone(get_milestone_burn_up(self.implementation, loose)["since"])

	def test_customers_get_no_curve_of_a_milestone_they_dont_see(self):
		internal = make_milestone(make_project(), "phamos only")
		put_on(self.chapter, internal)
		issue = self.issue(datetime(2026, 1, 5), gitlab_milestone=internal)
		frappe.db.set_value("GitLab Issue Milestone Ledger", {"gitlab_issue": issue}, "milestone_id", internal)
		self.assertIn(internal, get_burn_ups(self.implementation)["milestones"])
		foreign = make_milestone(make_project(make_implementation().name), "Another customer's")
		self.assertRaises(frappe.PermissionError, get_milestone_burn_up, self.implementation, foreign)

		frappe.set_user(CUSTOMER_USER)
		curves = get_burn_ups(self.implementation)
		self.assertEqual((curves["milestones"], curves["chapters"]), ({}, {}))
		self.assertRaises(frappe.PermissionError, get_milestone_burn_up, self.implementation, internal)
		with hide_cancelled_and_confidential:
			frappe.db.set_value("Implementation Chapter", self.later, "status", "Cancelled")
			self.assertRaises(frappe.PermissionError, get_milestone_burn_up, self.implementation, self.other)
