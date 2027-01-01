# Copyright (c) 2027, phamos.eu and Contributors
# See license.txt

from datetime import datetime
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.gitlab_integration import gitlab_utils, milestone_ledger
from phamos.gitlab_integration.milestone_ledger import _build_milestone_intervals, milestone_ledger_needs_sync
from phamos.tests.test_implementation_cockpit_milestones import make_project


def event(event_id, action, milestone, day):
	return {
		"id": event_id,
		"action": action,
		"milestone": milestone and {"id": milestone},
		"created_at": f"2026-01-{day:02}T10:00:00.000Z",
	}


class TestMilestoneIntervals(FrappeTestCase):
	def intervals(self, *events):
		return [
			(i["milestone_id"], i["added_at"].day, i["removed_at"] and i["removed_at"].day)
			for i in _build_milestone_intervals(events)
		]

	def test_a_move_has_no_remove_event(self):
		"""GitLab records a direct move as a second "add"."""
		self.assertEqual(self.intervals(event(1, "add", 7, 1), event(2, "add", 8, 5)), [("7", 1, 5), ("8", 5, None)])

	def test_removed_and_added_again(self):
		self.assertEqual(
			self.intervals(event(3, "add", 7, 9), event(1, "add", 7, 1), event(2, "remove", 7, 5)),
			[("7", 1, 5), ("7", 9, None)],
		)

	def test_a_milestone_deleted_in_gitlab_ends_the_one_before(self):
		self.assertEqual(self.intervals(event(1, "add", 7, 1), event(2, "add", None, 5)), [("7", 1, 5)])


class TestSyncMilestoneLedger(FrappeTestCase):
	def setUp(self):
		self.issue = (
			frappe.get_doc(
				{"doctype": "GitLab Issue", "issue_id": "1", "gitlab_project": make_project(), "title": "Issue"}
			)
			.insert(ignore_permissions=True)
			.name
		)
		self.id = int(frappe.generate_hash(length=10), 16)

	def sync(self, *events):
		with patch.object(milestone_ledger, "get_milestone_events_for_project_issue", return_value=list(events)):
			return milestone_ledger.sync_issue_milestone_ledger(self.issue)

	def rows(self):
		return [
			(row.milestone_id, row.removed_at)
			for row in frappe.get_all(
				milestone_ledger.LEDGER_DOCTYPE,
				filters={"gitlab_issue": self.issue},
				fields=["milestone_id", "removed_at"],
				order_by="added_at asc",
			)
		]

	def test_a_move_closes_the_row_and_opens_one(self):
		first = event(self.id, "add", 7, 1)
		self.sync(first)
		self.assertEqual(self.rows(), [("7", None)])
		self.assertFalse(milestone_ledger_needs_sync(self.issue, 7))
		self.assertTrue(milestone_ledger_needs_sync(self.issue, 8))

		moved = event(self.id + 1, "add", 8, 5)
		self.assertEqual(self.sync(first, moved), 2)
		self.assertEqual(self.rows(), [("7", datetime(2026, 1, 5, 10)), ("8", None)])
		self.assertEqual(self.sync(first, moved), 0)

	def test_a_milestone_deleted_in_gitlab_keeps_its_row(self):
		self.sync(event(self.id, "add", 7, 1))
		self.sync(event(self.id, "add", None, 1), event(self.id + 1, "add", 8, 5))
		self.assertEqual(self.rows(), [("7", datetime(2026, 1, 5, 10)), ("8", None)])

	def test_a_webhook_about_the_milestone_asks_for_the_history(self):
		project = frappe.db.get_value("GitLab Issue", self.issue, "gitlab_project")
		payload = {
			"project": {"id": project},
			"object_attributes": {"iid": 1, "action": "update", "title": "Issue", "state": "opened"},
		}
		with (
			patch.object(milestone_ledger, "enqueue_issue_milestone_ledger_sync") as enqueue,
			patch.object(frappe.db, "commit"),
		):
			gitlab_utils._handle_issue_webhook({**payload, "changes": {"title": {}}})
			enqueue.assert_not_called()
			gitlab_utils._handle_issue_webhook({**payload, "changes": {"milestone_id": {"previous": 7, "current": 8}}})
			enqueue.assert_called_once_with(self.issue)

	def test_the_issue_can_be_deleted(self):
		self.sync(event(self.id, "add", 7, 1))
		frappe.delete_doc("GitLab Issue", self.issue, ignore_permissions=True)
		self.assertEqual(self.rows(), [])
