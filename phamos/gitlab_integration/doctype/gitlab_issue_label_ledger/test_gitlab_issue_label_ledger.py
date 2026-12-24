# Copyright (c) 2026, phamos.eu and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now

from phamos.gitlab_integration import label_ledger


def _event(event_id, action="add", label="Working", created_at="2026-12-16T10:00:00.000Z"):
	"""A resource label event the way GitLab's REST API returns it."""
	return {
		"id": event_id,
		"action": action,
		"label": {"name": label},
		"user": {"username": "dev"},
		"created_at": created_at,
	}


class TestGitLabIssueLabelLedger(FrappeTestCase):
	def setUp(self):
		self.project_id = str(frappe.db.sql("select floor(900000000 + rand() * 99999999)")[0][0])
		project = frappe.get_doc(
			{
				"doctype": "GitLab Project",
				"name": self.project_id,
				"project_id": self.project_id,
				"title": "Ledger Test",
			}
		)
		project.owner = project.modified_by = "Administrator"
		project.creation = project.modified = now()
		project.db_insert()

		issue = frappe.new_doc("GitLab Issue")
		issue.update({"issue_id": "1", "gitlab_project": self.project_id, "title": "Ledger", "state": "opened"})
		issue.save(ignore_permissions=True)
		self.issue = issue.name
		self.event_id = int(float(self.project_id))

	def ledger_rows(self):
		return frappe.get_all(
			label_ledger.LEDGER_DOCTYPE, filters={"gitlab_event_id": str(self.event_id)}, pluck="name"
		)

	def test_event_stored_by_another_job_meanwhile_counts_as_stored(self):
		"""Backfill and sync job store the same event at the same time: the second insert hits the
		unique gitlab_event_id, which raises UniqueValidationError, not DuplicateEntryError (#2451)."""
		events = [_event(self.event_id)]
		with patch.object(label_ledger, "get_label_events_for_project_issue", return_value=events):
			self.assertEqual(label_ledger.sync_issue_label_ledger(self.issue), 1)

			# the other job's read happened before this row was there
			real_get_all = frappe.get_all

			def get_all(doctype, *args, **kwargs):
				if doctype == label_ledger.LEDGER_DOCTYPE:
					return []
				return real_get_all(doctype, *args, **kwargs)

			with patch.object(label_ledger.frappe, "get_all", side_effect=get_all):
				self.assertEqual(label_ledger.sync_issue_label_ledger(self.issue), 0)

		self.assertEqual(len(self.ledger_rows()), 1)
