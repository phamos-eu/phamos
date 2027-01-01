# Copyright (c) 2025, phamos.eu and Contributors
# See license.txt

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.gitlab_integration import generate_weekly_report, gitlab_utils, label_ledger, milestone_ledger
from phamos.gitlab_integration.doctype.gitlab_settings.gitlab_settings import count_gitlab_projects
from phamos.phamos.doctype.implementation.implementation import generate_weekly_customer_report

# what the buttons in the tab "Danger Zone" start, and the same work without the background job
DANGEROUS = [
	gitlab_utils.register_webhooks_for_all_projects,
	gitlab_utils.sync_all_issues,
	gitlab_utils.sync_all_issues_background,
	gitlab_utils.backfill_issue_comments,
	gitlab_utils.backfill_issue_comments_background,
	label_ledger.backfill_label_ledger_background,
	milestone_ledger.backfill_milestone_ledger_background,
	generate_weekly_report.send_weekly_reports_for_all_implementations,
	generate_weekly_report.send_weekly_reports_for_all_implementations_background,
]
# the menu "GitLab Sync", and the full sync that runs two of them
SYNCS = [
	gitlab_utils.sync_groups_only,
	gitlab_utils.sync_projects_only,
	gitlab_utils.sync_gitlab_milestones,
	gitlab_utils.sync_gitlab_milestones_background,
	gitlab_utils.sync_gitlab_labels,
	gitlab_utils.sync_gitlab_labels_background,
	gitlab_utils.sync_gitlab_data,
	gitlab_utils.sync_gitlab_data_background,
]
# catching up issues that are already here; no button starts them
BACKFILLS = [
	gitlab_utils.backfill_issue_timestamps,
	gitlab_utils.backfill_cycle_start_labels,
	gitlab_utils.backfill_cycle_start_labels_background,
]
# the report of one Implementation: the function, and what the button on the Implementation calls
REPORTS = [generate_weekly_report.generate_and_send_weekly_report, generate_weekly_customer_report]
USER = "gitlab-settings-reader@example.com"


def _ensure_user():
	if not frappe.db.exists("User", USER):
		user = frappe.get_doc({"doctype": "User", "email": USER, "first_name": "Reader", "send_welcome_email": 0})
		user.insert(ignore_permissions=True)
	frappe.get_doc("User", USER).add_roles("Projects User")


class TestDangerZone(FrappeTestCase):
	"""GitLab Settings, tab "Danger Zone" (#2512). Nothing is sent or queued in these tests."""

	def setUp(self):
		_ensure_user()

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

	def test_the_long_syncs_run_in_the_background(self):
		"""Going through all projects takes longer than a page request may (#2585)."""
		projects = frappe.get_all("GitLab Project", pluck="name") + ["999999901", "999999902"]
		buttons = {
			gitlab_utils.sync_all_issues_background: [f"gitlab_issue_sync_{name}" for name in projects],
			gitlab_utils.sync_gitlab_milestones_background: ["gitlab_milestone_sync"],
			gitlab_utils.sync_gitlab_labels_background: ["gitlab_label_sync"],
		}
		for name in projects[-2:]:
			frappe.get_doc({"doctype": "GitLab Project", "name": name, "project_id": name, "title": name}).db_insert()
		for button, job_ids in buttons.items():
			with self.subTest(button.__name__), patch("frappe.enqueue") as enqueue, patch(
				"requests.api.request", side_effect=ConnectionError
			) as request:
				self.assertEqual(button()["status"], "queued")
				request.assert_not_called()
				self.assertCountEqual([call.kwargs["job_id"] for call in enqueue.call_args_list], job_ids)
				for call in enqueue.call_args_list:
					self.assertEqual((call.kwargs["queue"], call.kwargs["deduplicate"]), ("long", True))
					self.assertTrue(callable(frappe.get_attr(call.args[0])))

	def test_the_page_can_not_start_the_long_syncs_directly(self):
		for sync in (
			gitlab_utils.sync_all_issues,
			gitlab_utils.sync_gitlab_milestones,
			gitlab_utils.sync_gitlab_labels,
		):
			self.assertNotIn(sync, frappe.whitelisted)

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
		self.assertEqual(len(buttons), 6)
		for i in buttons:
			with self.subTest(zone[i].fieldname):
				self.assertEqual(zone[i - 1].fieldtype, "Section Break")
				self.assertIn("Why it is dangerous:", zone[i - 1].description)

	def test_the_reasons_are_translated(self):
		german = frappe.translate.get_translations_from_csv("de", "phamos")
		for field in frappe.get_meta("GitLab Settings").fields:
			if field.fieldname.endswith("_section") and "dangerous" in (field.description or ""):
				self.assertIn(field.description, german)


class TestOneProjectOrImplementation(FrappeTestCase):
	"""The functions outside the Danger Zone: the report of one Implementation, the sync of one project
	and the backfills without a button. Nothing is sent, queued, requested or committed in these tests."""

	def setUp(self):
		_ensure_user()
		self.implementations = [self._insert("Implementation", f"_Test Rights {i}") for i in (1, 2)]
		self.projects = [
			self._insert("GitLab Project", f"99999990{i}", project_id=f"99999990{i}", title=f"Rights {i}")
			for i in (1, 2)
		]
		patches = {
			"commit": patch.object(frappe.db, "commit"),
			"enqueue": patch("frappe.enqueue"),
			"sendmail": patch("frappe.sendmail"),
			"request": patch("requests.api.request", side_effect=ConnectionError),
			"sync": patch.object(gitlab_utils, "_sync_project_issues"),
			"text": patch.object(generate_weekly_report, "_call_mistral", return_value="Report"),
			"prompt": patch.object(
				generate_weekly_report, "_get_report_settings", return_value=("Prompt", "English")
			),
			"recipients": patch.object(
				generate_weekly_report, "_get_stakeholder_emails", return_value=["customer@example.com"]
			),
		}
		self.mocks = {}
		for name, patcher in patches.items():
			self.mocks[name] = patcher.start()
			self.addCleanup(patcher.stop)

	def tearDown(self):
		frappe.set_user("Administrator")
		# Frappe rolls back after the class only; each test starts without the shares and roles of the last
		frappe.db.rollback()
		frappe.clear_cache(user=USER)

	def _insert(self, doctype, name, **values):
		# db_insert skips the calculations of Implementation.before_save
		frappe.get_doc({"doctype": doctype, "name": name, **values}).db_insert()
		return name

	def _share(self, doctype, name, **rights):
		frappe.share.add(doctype, name, USER, read=1, **rights)

	def _assert_nothing_happened(self):
		for name in ("commit", "enqueue", "sendmail", "request", "sync", "text"):
			self.mocks[name].assert_not_called()

	def test_reading_an_implementation_is_not_enough_to_send_its_report(self):
		implementation = self.implementations[0]
		self._share("Implementation", implementation)
		frappe.set_user(USER)
		self.assertTrue(frappe.has_permission("Implementation", "read", doc=implementation))
		for report in REPORTS:
			with self.subTest(report.__name__), self.assertRaises(frappe.PermissionError):
				report(implementation)
		self._assert_nothing_happened()

	def test_who_may_change_an_implementation_sends_its_report_only(self):
		own, other = self.implementations
		self._share("Implementation", own, write=1)
		frappe.set_user(USER)
		for report in REPORTS:
			with self.subTest(report.__name__):
				self.mocks["sendmail"].reset_mock()
				self.assertEqual(report(own)["status"], "sent")
				self.mocks["sendmail"].assert_called_once()
				self.assertEqual(
					self.mocks["sendmail"].call_args.kwargs["recipients"], ["customer@example.com"]
				)
				self.assertRaises(frappe.PermissionError, report, other)
				self.mocks["sendmail"].assert_called_once()

	def test_the_scheduler_still_sends_the_report_of_each_implementation(self):
		frappe.set_user("Administrator")
		with patch.object(frappe.db, "sql_list", return_value=self.implementations):
			result = generate_weekly_report.send_weekly_reports_for_all_implementations()
		self.assertEqual(result, {"sent": self.implementations, "failed": []})
		self.assertEqual(self.mocks["sendmail"].call_count, 2)

	def test_reading_a_project_is_not_enough_to_sync_it(self):
		project = self.projects[0]
		self._share("GitLab Project", project)
		frappe.set_user(USER)
		self.assertTrue(frappe.has_permission("GitLab Project", "read", doc=project))
		self.assertRaises(frappe.PermissionError, gitlab_utils.sync_issues_for_project, project)
		self._assert_nothing_happened()

	def test_who_may_change_a_project_syncs_it_only(self):
		own, other = self.projects
		self._share("GitLab Project", own, write=1)
		frappe.set_user(USER)
		self.assertIn("Rights 1", gitlab_utils.sync_issues_for_project(own))
		self.assertRaises(frappe.PermissionError, gitlab_utils.sync_issues_for_project, other)
		self.mocks["sync"].assert_called_once()
		self.assertEqual(self.mocks["sync"].call_args.args[0].name, own)

	def test_who_may_not_change_the_settings_starts_no_backfill(self):
		# not even for a project that this user may change
		self._share("GitLab Project", self.projects[0], write=1)
		frappe.set_user(USER)
		for backfill in BACKFILLS:
			with self.subTest(backfill.__name__), self.assertRaises(frappe.PermissionError):
				backfill(self.projects[0])
		self._assert_nothing_happened()

	def test_system_managers_and_patches_start_the_backfills(self):
		"""The patch backfill_gitlab_cycle_start_label queues one of them, as Administrator."""
		frappe.get_doc("User", USER).add_roles("System Manager")
		for user in (USER, "Administrator"):
			with self.subTest(user):
				frappe.set_user(user)
				self.mocks["enqueue"].reset_mock()
				# the project has no issues, so there is nothing to ask GitLab for
				self.assertEqual(
					gitlab_utils.backfill_issue_timestamps(self.projects[0]), "0 issue timestamps synced"
				)
				self.assertEqual(
					gitlab_utils.backfill_cycle_start_labels(self.projects[0]),
					"0 issues backfilled with cycle start label",
				)
				gitlab_utils.backfill_cycle_start_labels_background(self.projects[0])
				self.mocks["enqueue"].assert_called_once()
