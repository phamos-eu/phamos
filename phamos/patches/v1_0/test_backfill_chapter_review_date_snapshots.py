import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import getdate

from phamos.patches.v1_0.backfill_chapter_review_date_snapshots import execute

REVIEW = "Stakeholder Meeting Chapter Review"


class TestBackfillChapterReviewDateSnapshots(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _make_review(self, suffix, docstatus, start_before=None, target_before=None):
		meeting_name = f"SM-PATCH-TEST-{suffix}"
		frappe.get_doc(
			{"doctype": "Stakeholder Meeting", "name": meeting_name, "docstatus": docstatus}
		).db_insert()
		review_name = f"SMCR-PATCH-TEST-{suffix}"
		frappe.get_doc(
			{
				"doctype": REVIEW,
				"name": review_name,
				"parent": meeting_name,
				"parenttype": "Stakeholder Meeting",
				"parentfield": "chapter_reviews",
				"idx": 1,
				"planned_start": "2026-03-01",
				"target_date": "2026-06-30",
				"planned_start_before": start_before,
				"target_date_before": target_before,
			}
		).db_insert()
		return review_name

	def _before_dates(self, review_name):
		start, target = frappe.db.get_value(
			REVIEW, review_name, ["planned_start_before", "target_date_before"]
		)
		return (
			getdate(start) if start else None,
			getdate(target) if target else None,
		)

	def test_draft_row_without_snapshot_gets_the_seeded_dates(self):
		review = self._make_review("A", 0)

		execute()

		self.assertEqual(
			self._before_dates(review), (getdate("2026-03-01"), getdate("2026-06-30"))
		)

	def test_draft_row_with_snapshot_keeps_its_dates(self):
		review = self._make_review("B", 0, "2026-01-15", "2026-02-15")

		execute()

		self.assertEqual(
			self._before_dates(review), (getdate("2026-01-15"), getdate("2026-02-15"))
		)

	def test_row_on_submitted_meeting_is_not_touched(self):
		review = self._make_review("C", 1)

		execute()

		self.assertEqual(self._before_dates(review), (None, None))
