from datetime import date

import frappe
from phamos.tests.compat import FrappeTestCase
from frappe.utils import now

from phamos.gitlab_integration.gitlab_utils import mark_issues_deleted_in_gitlab
from phamos.gitlab_integration.page.gitlab_issue_dashboard.gitlab_issue_dashboard import (
	_build_lifetime_ticket_rows,
	get_lifetime_ticket_drilldown,
)


def _make_issue(project, iid, deleted=0):
	# db_insert skips validation, so the project doesn't have to exist
	doc = frappe.get_doc(
		{
			"doctype": "GitLab Issue",
			"name": f"DEL-{project}-{iid}",
			"title": f"Issue {iid}",
			"issue_id": str(iid),
			"state": "opened",
			"gitlab_project": project,
			"created_at": "2026-11-05 09:00:00",
			"deleted_in_gitlab": deleted,
		}
	)
	doc.owner = doc.modified_by = "Administrator"
	doc.creation = doc.modified = now()
	doc.db_insert()
	return doc.name


def _flag(name):
	return frappe.db.get_value("GitLab Issue", name, "deleted_in_gitlab")


class TestDeletedInGitLab(FrappeTestCase):
	def setUp(self):
		self.project = "DEL-" + frappe.generate_hash(length=8)

	def test_flags_issues_missing_from_gitlab(self):
		kept = [_make_issue(self.project, iid) for iid in (1, 2, 3)]
		gone = _make_issue(self.project, 4)

		mark_issues_deleted_in_gitlab(self.project, {"1", "2", "3"})

		self.assertEqual(_flag(gone), 1)
		for name in kept:
			self.assertEqual(_flag(name), 0)

	def test_clears_flag_when_issue_comes_back(self):
		_make_issue(self.project, 1)
		back = _make_issue(self.project, 2, deleted=1)

		mark_issues_deleted_in_gitlab(self.project, {"1", "2"})

		self.assertEqual(_flag(back), 0)

	def test_empty_fetch_flags_nothing(self):
		name = _make_issue(self.project, 1)

		mark_issues_deleted_in_gitlab(self.project, set())

		self.assertEqual(_flag(name), 0)

	def test_skips_when_most_issues_are_missing(self):
		names = [_make_issue(self.project, iid) for iid in (1, 2, 3)]

		mark_issues_deleted_in_gitlab(self.project, {"1"})

		for name in names:
			self.assertEqual(_flag(name), 0)

	def test_other_projects_are_untouched(self):
		other = "DEL-" + frappe.generate_hash(length=8)
		_make_issue(self.project, 1)
		other_issue = _make_issue(other, 99)

		mark_issues_deleted_in_gitlab(self.project, {"1"})

		self.assertEqual(_flag(other_issue), 0)

	def test_lifetime_tickets_leave_out_deleted_issues(self):
		_make_issue(self.project, 1)
		_make_issue(self.project, 2)
		_make_issue(self.project, 3, deleted=1)

		rows = _build_lifetime_ticket_rows(date(2026, 11, 1), date(2026, 11, 30), [self.project])
		self.assertEqual(rows[-1]["open_total"], 2)

		drilldown = get_lifetime_ticket_drilldown(projects=[self.project], year=2026, month=11)
		self.assertEqual(drilldown["total"], 2)
