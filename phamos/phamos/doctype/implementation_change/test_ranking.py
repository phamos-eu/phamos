# Copyright (c) 2027, phamos.eu and Contributors
# See license.txt

"""The order of chapters and of a chapter's milestones (#2552, part of #2549)."""

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api.implementation_cockpit import get_changes, get_milestones
from phamos.phamos.doctype.implementation_change.implementation_change import (
	AWAITING,
	agree_change,
	confirm_change,
	dispute_change,
	propose_change,
)
from phamos.phamos.doctype.implementation_change.ranking import order_of, save_ranking
from phamos.phamos.doctype.implementation_change.test_implementation_change import (
	CUSTOMER_USER,
	OUTSIDER_USER,
	_website_user,
)
from phamos.phamos.doctype.stakeholder_meeting.test_stakeholder_meeting import make_implementation, make_meeting
from phamos.tests.test_implementation_cockpit_milestones import make_milestone, make_project, put_on, titles
from phamos.tests.test_implementation_cockpit_roadmap import hide_cancelled_and_confidential, make_chapter


class TestRanking(FrappeTestCase):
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
		self.a = make_chapter(self.implementation, "A", "2026-01-01", "2026-02-01")
		self.b = make_chapter(self.implementation, "B", "2026-02-02", "2026-03-01")
		self.draft = make_chapter(self.implementation, "Draft", "2026-03-02", "2026-04-01", plan=False)
		self.c = make_chapter(self.implementation, "C", "2026-04-02", "2026-05-01")

	def tearDown(self):
		frappe.set_user("Administrator")

	def rank(self, *names, target=None, reason="Quote first"):
		doctype = "Implementation Chapter" if target else "Implementation"
		return save_ranking(self.implementation, doctype, target or self.implementation, list(names), reason)

	def chapters(self):
		return titles(get_milestones(self.implementation)["chapters"])

	def orders(self, **filters):
		return frappe.get_all(
			"Implementation Change",
			filters={"implementation": self.implementation, "change_type": "Rank", **filters},
			fields=["name", "status", "decision_reason"],
			order_by="creation asc",
		)

	def test_phamos_order_applies_at_once_and_the_customer_confirms(self):
		self.assertEqual(self.chapters(), ["A", "B", "Draft", "C"])
		dates = frappe.db.get_value("Implementation Chapter", self.c, ["planned_start", "target_date", "modified"])
		self.assertEqual(self.rank(self.c, self.a, self.b, self.draft), AWAITING)
		self.assertEqual(self.chapters(), ["C", "A", "B", "Draft"])
		# no dates move, nothing is written to the chapter
		self.assertEqual(
			frappe.db.get_value("Implementation Chapter", self.c, ["planned_start", "target_date", "modified"]), dates
		)

		frappe.set_user(CUSTOMER_USER)
		self.assertEqual(self.chapters(), ["C", "A", "B", "Draft"])
		changes = get_changes(self.implementation)
		self.assertEqual(changes["waiting_count"], 1)
		row = changes["changes"][0]
		self.assertEqual([(v["label"], v["old"], v["new"]) for v in row["values"]], [("C", 4, 1), ("A", 1, 2), ("B", 2, 3), ("Draft", 3, 4)])
		confirm_change(row["name"])
		self.assertEqual(self.orders()[0].status, "Applied")
		self.assertEqual(self.chapters(), ["C", "A", "B", "Draft"])

	def test_an_order_that_moves_nothing_the_customer_sees_asks_nobody(self):
		project = make_project(self.implementation)
		one, other, more = make_milestone(project, "One"), *(make_milestone(make_project(), t) for t in ("Internal", "More"))
		put_on(self.a, one, other, more)
		self.assertEqual(self.rank(one, more, other, target=self.a, reason="Secret plan"), "Applied")
		frappe.set_user(CUSTOMER_USER)
		self.assertEqual(get_changes(self.implementation)["changes"], [])
		self.assertNotIn("Secret plan", frappe.as_json(get_milestones(self.implementation)))

	def test_a_newer_order_replaces_one_not_confirmed_yet(self):
		self.rank(self.c, self.a, self.b, self.draft)
		self.rank(self.b, self.c, self.a, self.draft)
		self.assertEqual([o.status for o in self.orders()], ["Applied", AWAITING])
		self.assertTrue(self.orders()[0].decision_reason)
		self.assertEqual(self.chapters(), ["B", "C", "A", "Draft"])

	def test_a_disputed_order_stays_until_the_next_one(self):
		self.rank(self.c, self.a, self.b, self.draft)
		frappe.set_user(CUSTOMER_USER)
		dispute_change(self.orders()[0].name, "B is urgent")
		self.assertEqual(self.chapters(), ["C", "A", "B", "Draft"])
		frappe.set_user("Administrator")
		self.rank(self.b, self.c, self.a, self.draft)
		self.assertEqual(self.orders(status="Disputed"), [])

	@hide_cancelled_and_confidential
	def test_a_cancelled_chapter_leaves_the_orders_a_customer_sees(self):
		self.rank(self.draft, self.a, self.b, self.c)
		frappe.db.set_value("Implementation Chapter", self.draft, "status", "Cancelled")
		frappe.set_user(CUSTOMER_USER)
		self.assertNotIn(self.draft, frappe.as_json(get_changes(self.implementation)))

	def test_what_a_customer_does_not_see_keeps_its_place(self):
		project = make_project(self.implementation)
		one, two, other = (make_milestone(p, t) for p, t in ((project, "One"), (project, "Two"), (make_project(), "Internal")))
		put_on(self.a, one, other, two)
		frappe.set_user(CUSTOMER_USER)
		self.assertRaises(frappe.ValidationError, self.rank, two, other, one, target=self.a)
		self.assertEqual(self.rank(two, one, target=self.a), "Proposed")
		frappe.set_user("Administrator")
		self.assertEqual(agree_change(self.orders()[0].name), "Applied")
		self.assertEqual(order_of(self.implementation, "Implementation Chapter", self.a), [two, other, one])

	def test_a_customer_proposes_an_order_with_drafts(self):
		frappe.set_user(CUSTOMER_USER)
		self.assertRaises(frappe.ValidationError, self.rank, self.c, self.b, self.a)
		self.assertEqual(self.rank(self.c, self.b, self.draft, self.a), "Proposed")
		self.assertEqual(self.chapters(), ["A", "B", "Draft", "C"])

		frappe.set_user("Administrator")
		# one open proposal at a time, also against a direct order
		self.assertRaises(frappe.ValidationError, self.rank, self.b, self.a, self.c, self.draft)
		self.assertEqual(agree_change(self.orders()[0].name), "Applied")
		self.assertEqual(self.chapters(), ["C", "B", "Draft", "A"])

	def test_chapters_added_or_finished_later(self):
		self.rank(self.c, self.a, self.b, self.draft)
		make_chapter(self.implementation, "New", "2025-01-01", "2025-02-01")
		frappe.db.set_value("Implementation Chapter", self.c, "status", "Completed")
		# the new one comes last of the open ones, the finished one after them
		self.assertEqual(self.chapters(), ["A", "B", "Draft", "New", "C"])

	def test_milestones_of_a_chapter(self):
		project = make_project(self.implementation)
		one, two, other = (make_milestone(p, t) for p, t in ((project, "One"), (project, "Two"), (make_project(), "Internal")))
		closed = make_milestone(project, "Closed", state="closed")
		put_on(self.a, closed, one, two, other)
		self.assertEqual(order_of(self.implementation, "Implementation Chapter", self.a), [one, two, other])
		self.assertEqual(self.rank(two, one, other, target=self.a), AWAITING)
		rows = get_milestones(self.implementation)["chapters"][0]["milestones"]
		self.assertEqual(titles(rows), ["Two", "One", "Internal", "Closed"])
		frappe.set_user(CUSTOMER_USER)
		self.assertNotIn("Internal", frappe.as_json(get_changes(self.implementation)))
		rows = get_milestones(self.implementation)["chapters"][0]["milestones"]
		self.assertEqual(titles(rows), ["Two", "One", "Closed"])

	def test_new_dates_name_the_order_they_follow_from(self):
		self.rank(self.c, self.a, self.b, self.draft)
		order = self.orders()[0].name
		args = (self.implementation, "Implementation Chapter")
		name = propose_change(
			*args, "Dates", {"target_date": "2026-02-10"}, target_name=self.a, reason="C first", follows_from=order
		)
		row = next(r for r in get_changes(self.implementation)["changes"] if r["name"] == name)
		self.assertEqual(row["follows_from"]["name"], order)
		# only dates, and only from an order of the same implementation
		for change_type, values, cause in (
			("Target level", {"target_level": 3}, order),
			("Dates", {"target_date": "2026-03-10"}, name),
		):
			with self.assertRaises(frappe.ValidationError):
				propose_change(*args, change_type, values, target_name=self.b, reason="x", follows_from=cause)

	def test_an_order_can_name_its_meeting(self):
		meeting = make_meeting(self.implementation).name
		self.assertEqual([m["name"] for m in get_milestones(self.implementation)["meetings"]], [meeting])
		order = (self.implementation, "Implementation", self.implementation, [self.c, self.a, self.b, self.draft], "x")
		elsewhere = make_meeting(make_implementation().name).name
		self.assertRaises(frappe.ValidationError, save_ranking, *order, stakeholder_meeting=elsewhere)
		save_ranking(*order, stakeholder_meeting=meeting)
		self.assertEqual(frappe.db.get_value("Implementation Change", self.orders()[0].name, "stakeholder_meeting"), meeting)
		frappe.set_user(CUSTOMER_USER)
		self.assertEqual(get_milestones(self.implementation)["meetings"], [])

	def test_refused(self):
		for ranking in ([self.a, self.b], [self.a] * 4, "x", [self.a, self.b, self.c, 1]):
			self.assertRaises(frappe.ValidationError, self.rank, *ranking)
		self.assertRaises(frappe.ValidationError, self.rank, self.a, self.b, self.draft, self.c)
		self.assertRaises(frappe.ValidationError, self.rank, self.c, self.a, self.b, self.draft, reason=" ")
		frappe.set_user(OUTSIDER_USER)
		self.assertRaises(frappe.PermissionError, self.rank, self.c, self.a, self.b, self.draft)
