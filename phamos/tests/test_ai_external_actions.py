# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""AI users log their own actions on an Issue as AI Agent Runs with the trigger External (#2317)."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.ai_agents import feedback, runner
from phamos.ai_agents.agents import issue as assistant
from phamos.setup import issue_assistant as setup

SUPPORT_USER = "external-actions-support@example.com"


class TestExternalActions(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		setup.after_migrate()
		cls.ai_user = frappe.db.get_value("AI Agent", setup.ASSISTANT_NAME, "user")
		if not frappe.db.exists("User", SUPPORT_USER):
			frappe.get_doc({"doctype": "User", "email": SUPPORT_USER, "first_name": "Support",
				"user_type": "System User", "send_welcome_email": 0}).insert(ignore_permissions=True)
		frappe.get_doc("User", SUPPORT_USER).add_roles("Support Team")
		# kept for every test: tearDown rolls back what a test does, not the setup all of them need
		frappe.db.commit()  # nosemgrep

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def issue(self):
		with patch("phamos.ai_agents.runner.enqueue_run"):
			return frappe.get_doc({"doctype": "Issue", "subject": "External action test"}).insert(ignore_permissions=True)

	def test_ai_user_logs_an_action(self):
		doc = self.issue()
		frappe.set_user(self.ai_user)
		name = runner.log_external_action(doc.name, "Closed after 10 days resolved", decision="close",
			asked_by=SUPPORT_USER)
		frappe.set_user("Administrator")
		run = frappe.get_doc(runner.RUN_DOCTYPE, name)
		self.assertEqual((run.trigger, run.status, run.summary, run.decision, run.triggered_by, run.agent),
			("External", "Completed", "Closed after 10 days resolved", "close", SUPPORT_USER, setup.ASSISTANT_NAME))
		self.assertTrue(run.finished_at)

	def test_only_ai_users(self):
		doc = self.issue()
		frappe.set_user(SUPPORT_USER)  # reads the Issue, but is no AI user
		with self.assertRaises(frappe.PermissionError):
			runner.log_external_action(doc.name, "anything")

	def test_needs_read_access_to_the_issue(self):
		doc = self.issue()
		with patch.object(frappe.model.document.Document, "check_permission", side_effect=frappe.PermissionError):
			frappe.set_user(self.ai_user)
			with self.assertRaises(frappe.PermissionError):
				runner.log_external_action(doc.name, "anything")

	def test_action_and_references_are_checked(self):
		doc = self.issue()
		frappe.set_user(self.ai_user)
		with self.assertRaises(frappe.ValidationError):
			runner.log_external_action(doc.name, "  ")
		with self.assertRaises(frappe.ValidationError):
			runner.log_external_action(doc.name, "x", chat_message="no-such-message")
		with self.assertRaises(frappe.ValidationError):
			runner.log_external_action(doc.name, "x", asked_by="nobody@example.com")

	def test_status_line_shows_it_to_staff(self):
		doc = self.issue()
		frappe.set_user(self.ai_user)
		runner.log_external_action(doc.name, "Marked as duplicate of ISS-1")
		frappe.set_user(SUPPORT_USER)
		status = assistant.get_assistant_status(doc.name)
		self.assertEqual((status["trigger"], status["status"], status["action"]),
			("External", "Completed", "Marked as duplicate of ISS-1"))
		with patch.object(assistant, "is_desk_user", return_value=False):  # e.g. the reporter on the portal
			self.assertEqual(assistant.get_assistant_status(doc.name)["action"], "")

	def test_agent_run_in_progress_or_failed_stays_visible(self):
		doc = self.issue()
		frappe.get_doc({"doctype": runner.RUN_DOCTYPE, "agent": setup.ASSISTANT_NAME, "reference_doctype": "Issue",
			"reference_name": doc.name, "trigger": "Manual", "status": "Failed", "error": "boom"}).insert(
			ignore_permissions=True)
		frappe.set_user(self.ai_user)
		name = runner.log_external_action(doc.name, "Set the project")
		frappe.set_user("Administrator")
		status = assistant.get_assistant_status(doc.name)
		self.assertEqual((status["status"], status["trigger"]), ("Failed", "Manual"))
		self.assertEqual(frappe.db.get_value(runner.RUN_DOCTYPE, name, "owner"), self.ai_user)

	def test_learning_leaves_it_out(self):
		doc = self.issue()
		frappe.set_user(self.ai_user)
		runner.log_external_action(doc.name, "Set the project")
		frappe.set_user("Administrator")
		self.assertIsNone(feedback.latest_run(setup.ASSISTANT_NAME, "Issue", doc.name))
