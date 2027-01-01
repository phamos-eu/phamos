# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""AI Assistant Playbook (#2314): assistants only suggest, trainers activate, one call reads the manual."""

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.ai_agents import playbook
from phamos.setup import issue_assistant as setup

AI_USER = "playbook-ai@example.com"
TRAINER = "playbook-trainer@example.com"
SUPPORT = "playbook-support@example.com"
OUTSIDER = "playbook-outsider@example.com"


def ensure_user(email, roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc({"doctype": "User", "email": email, "first_name": email.split("@")[0],
			"user_type": "System User", "send_welcome_email": 0}).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	user.remove_roles(*[r.role for r in user.roles if r.role not in roles])
	user.add_roles(*roles)


class TestAIAssistantPlaybook(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		setup.after_migrate()

	def setUp(self):
		# for each test, not once per class: tearDown rolls the users back, and a commit would keep them for good
		ensure_user(AI_USER, [playbook.AI_ROLE])
		ensure_user(TRAINER, ["Issue Assistant Trainer"])
		ensure_user(SUPPORT, ["Support Team"])
		ensure_user(OUTSIDER, ["Website Manager"])

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def entry(self, title, **values):
		return frappe.get_doc({"doctype": playbook.DOCTYPE, "title": title, "category": "Workflow",
			"content": f"Rule {title}", **values})

	def test_assistant_entry_is_an_inactive_suggestion(self):
		frappe.set_user(AI_USER)
		doc = self.entry("PB test suggestion", active=1, origin="Manual").insert()
		self.assertEqual((doc.active, doc.origin, doc.suggested_by), (0, "Suggested", AI_USER))

	def test_assistant_cannot_change_or_activate(self):
		frappe.set_user(AI_USER)
		doc = self.entry("PB test locked").insert()
		doc.active = 1
		with self.assertRaises(frappe.PermissionError):
			doc.save()
		frappe.set_user("Administrator")
		doc = frappe.get_doc(playbook.DOCTYPE, doc.name)
		doc.content = "changed"
		frappe.set_user(AI_USER)
		with self.assertRaises(frappe.PermissionError):
			doc.save(ignore_permissions=True)  # the controller refuses even when DocPerms are skipped

	def test_trainer_activates_a_suggestion(self):
		frappe.set_user(AI_USER)
		name = self.entry("PB test activate").insert().name
		frappe.set_user(TRAINER)
		doc = frappe.get_doc(playbook.DOCTYPE, name)
		doc.active = 1
		doc.save()
		self.assertEqual((doc.active, doc.origin, doc.suggested_by), (1, "Suggested", AI_USER))
		own = self.entry("PB test by trainer", active=1, origin="Suggested", suggested_by=AI_USER).insert()
		self.assertEqual((own.active, own.origin, own.suggested_by), (1, "Manual", None))

	def test_manual_in_reading_order_for_the_agent_or_all(self):
		agent = setup.ASSISTANT_NAME
		other = frappe.get_doc({"doctype": "AI Agent", "agent_name": "PB test other agent", "applies_to_doctype": "ToDo",
			"user": TRAINER, "handler_module": setup.HANDLERS}).insert(ignore_permissions=True)
		self.entry("PB test second", active=1, reading_order=20).insert()
		self.entry("PB test first", active=1, reading_order=5, ai_agent=agent).insert()
		self.entry("PB test inactive", active=0, reading_order=1).insert()
		self.entry("PB test other", active=1, reading_order=1, ai_agent=other.name).insert()
		titles = [e["title"] for e in playbook.get_playbook(agent) if e["title"].startswith("PB test")]
		self.assertEqual(titles, ["PB test first", "PB test second"])
		# without an agent: the caller's own agent, here none, so only the entries for every assistant
		titles = [e["title"] for e in playbook.get_playbook() if e["title"].startswith("PB test")]
		self.assertEqual(titles, ["PB test second"])

	def test_caller_agent_is_found_from_its_user(self):
		assistant_user = frappe.db.get_value("AI Agent", setup.ASSISTANT_NAME, "user")
		self.assertEqual(playbook.agent_of(assistant_user), setup.ASSISTANT_NAME)
		self.assertIn(playbook.AI_ROLE, frappe.get_roles(assistant_user))

	def test_who_reads(self):
		self.entry("PB test readable", active=1).insert()
		for user in (SUPPORT, AI_USER, TRAINER):
			frappe.set_user(user)
			self.assertTrue(any(e["title"] == "PB test readable" for e in playbook.get_playbook()), user)
		frappe.set_user(OUTSIDER)
		with self.assertRaises(frappe.PermissionError):
			playbook.get_playbook()
