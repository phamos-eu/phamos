# Copyright (c) 2025, phamos.eu and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.gitlab_integration import generate_weekly_report, gitlab_utils, label_ledger
from phamos.gitlab_integration.doctype.gitlab_settings.gitlab_settings import count_gitlab_projects

# what the buttons in the tab "Danger Zone" start, and the same work without the background job
DANGEROUS = [
	gitlab_utils.register_webhooks_for_all_projects,
	gitlab_utils.sync_all_issues,
	gitlab_utils.backfill_issue_comments,
	gitlab_utils.backfill_issue_comments_background,
	label_ledger.backfill_label_ledger_background,
	generate_weekly_report.send_weekly_reports_for_all_implementations,
	generate_weekly_report.send_weekly_reports_for_all_implementations_background,
]
# the menu "GitLab Sync", and the full sync that runs two of them
SYNCS = [
	gitlab_utils.sync_groups_only,
	gitlab_utils.sync_projects_only,
	gitlab_utils.sync_gitlab_milestones,
	gitlab_utils.sync_gitlab_labels,
	gitlab_utils.sync_gitlab_data,
	gitlab_utils.sync_gitlab_data_background,
]
USER = "gitlab-settings-reader@example.com"


class TestDangerZone(FrappeTestCase):
	"""GitLab Settings, tab "Danger Zone" (#2512). Nothing is sent or queued in these tests."""

	def setUp(self):
		if not frappe.db.exists("User", USER):
			user = frappe.get_doc({"doctype": "User", "email": USER, "first_name": "Reader", "send_welcome_email": 0})
			user.insert(ignore_permissions=True)
		frappe.get_doc("User", USER).add_roles("Projects User")

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_who_may_not_change_the_settings_starts_nothing(self):
		frappe.set_user(USER)
		with patch("frappe.enqueue") as enqueue, patch("frappe.sendmail") as sendmail, patch(
			"requests.api.request"
		) as request, patch.object(generate_weekly_report, "generate_and_send_weekly_report") as report:
			for action in DANGEROUS:
				with self.subTest(action.__name__), self.assertRaises(frappe.PermissionError):
					action()
		for mock in (enqueue, sendmail, request, report):
			mock.assert_not_called()

	def test_who_may_not_change_the_settings_starts_no_sync(self):
		frappe.set_user(USER)
		with patch("frappe.enqueue") as enqueue, patch(
			"requests.api.request", side_effect=ConnectionError
		) as request, patch.object(frappe.db, "commit") as commit, patch.object(
			gitlab_utils, "_warn_sync_failed"
		) as warning:
			for action in SYNCS:
				with self.subTest(action.__name__), self.assertRaises(frappe.PermissionError):
					action()
		for mock in (enqueue, request, commit, warning):
			mock.assert_not_called()

	def test_the_projects_are_counted_without_read_access_to_them(self):
		"""The question before "Set Webhooks" names the number of projects."""
		frappe.set_user(USER)
		self.assertRaises(frappe.PermissionError, count_gitlab_projects)
		with patch("frappe.has_permission", side_effect=lambda doctype, *a, **kw: doctype == "GitLab Settings"):
			self.assertEqual(count_gitlab_projects(), frappe.db.count("GitLab Project"))

	def test_the_scheduler_still_sends_the_weekly_reports(self):
		frappe.set_user("Administrator")
		with patch.object(generate_weekly_report, "generate_and_send_weekly_report") as report, patch.object(
			frappe.db, "sql_list", return_value=["Implementation A"]
		):
			result = generate_weekly_report.send_weekly_reports_for_all_implementations()
		report.assert_called_once()
		self.assertEqual(result, {"sent": ["Implementation A"], "failed": []})

	def test_every_button_says_why_it_is_dangerous(self):
		fields = frappe.get_meta("GitLab Settings").fields
		start = next(i for i, field in enumerate(fields) if field.fieldname == "danger_zone_tab")
		zone = fields[start + 1 :]
		self.assertFalse([f.fieldname for f in fields[:start] if f.fieldtype == "Button"])
		buttons = [i for i, field in enumerate(zone) if field.fieldtype == "Button"]
		self.assertEqual(len(buttons), 5)
		for i in buttons:
			with self.subTest(zone[i].fieldname):
				self.assertEqual(zone[i - 1].fieldtype, "Section Break")
				self.assertIn("Why it is dangerous:", zone[i - 1].description)

	def test_the_reasons_are_translated(self):
		german = frappe.translate.get_translations_from_csv("de", "phamos")
		for field in frappe.get_meta("GitLab Settings").fields:
			if field.fieldname.endswith("_section") and "dangerous" in (field.description or ""):
				self.assertIn(field.description, german)
