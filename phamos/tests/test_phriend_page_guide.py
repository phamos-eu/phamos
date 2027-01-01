# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Phriend Page Guide: what a Desk page is, written once from its code, sent with every report from it."""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.phriend import clarify, page_guide

PAGE = "sales-action-panel"
CHAT = "phamos.phriend.page_guide.llm.chat_json"
MISTRAL = {"api_key": "test", "model": "mistral-test", "base_url": "https://mistral.example.com"}
PLAIN_USER = "phriend-guide-plain@example.com"


class TestPhriendPageGuide(FrappeTestCase):
	def setUp(self):
		self.addCleanup(patch.stopall)
		# refresh_all commits after each page; here everything goes back after the test
		patch.object(frappe.db, "commit").start()
		frappe.set_user("Administrator")
		frappe.db.savepoint("phriend_page_guide")
		frappe.db.delete(page_guide.DOCTYPE)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="phriend_page_guide")

	def write(self, guide="The Sales Action Panel lists leads with a status badge."):
		with patch(CHAT, return_value=({"guide": guide}, "mistral-test")) as chat:
			doc = page_guide.write(PAGE)
		return doc, chat

	def test_the_model_reads_the_code_once_and_the_guide_is_kept(self):
		doc, chat = self.write()
		prompt = chat.call_args.args[0]
		self.assertIn("Sales Action Panel", prompt)
		self.assertIn("=== ", prompt)  # the page's files, each under its name
		self.assertEqual(doc.name, PAGE)
		self.assertEqual(doc.title, "Sales Action Panel")
		self.assertEqual(doc.code_hash, page_guide.code_hash(PAGE))
		self.assertTrue(doc.generated_on)
		self.assertFalse(doc.reviewed)

	def test_code_comes_ui_first_and_never_tests(self):
		files = page_guide.code_files("dev-action-panel")
		self.assertTrue(files)
		self.assertFalse([f for f in files if "/test_" in f or f.endswith("__init__.py")])
		kinds = [f.rsplit(".", 1)[1] for f in files]
		self.assertEqual(kinds, sorted(kinds, key=lambda k: page_guide.CODE_EXTENSIONS.index("." + k)))

	def test_the_guide_goes_with_every_report_from_the_page(self):
		self.write()
		for route in (PAGE, f"app/{PAGE}", f"/{PAGE}/"):
			self.assertEqual(page_guide.guide_for(route), "The Sales Action Panel lists leads with a status badge.")
		prompt = clarify._prompt("Leads gone", "", "Bug", PAGE, None)
		self.assertIn("About this page: The Sales Action Panel lists leads", prompt)
		# a form has its DocType as page; a route without a guide has none
		self.assertNotIn("About this page", clarify._prompt("x", "", "Bug", "Form/Lead/L-1", "Lead"))
		self.assertEqual(page_guide.guide_for("List/Lead/List"), "")
		frappe.db.set_value(page_guide.DOCTYPE, PAGE, "enabled", 0)
		self.assertEqual(page_guide.guide_for(PAGE), "")

	def test_a_person_changes_the_text_it_is_theirs(self):
		doc, _chat = self.write()
		doc.guide = "Leads, with a status badge to click."
		doc.save()
		self.assertTrue(doc.reviewed)
		self.assertFalse(doc.out_of_date)

	def test_after_a_migrate_only_new_and_changed_pages_are_written(self):
		patch.object(page_guide, "pages", return_value={PAGE: "Sales Action Panel"}).start()
		patch.object(page_guide.llm, "get_mistral_settings", return_value=MISTRAL).start()
		self.write()
		# the code is the same: the model is not asked again
		with patch(CHAT) as chat:
			page_guide.refresh_all()
		chat.assert_not_called()
		# the code changed: written anew
		frappe.db.set_value(page_guide.DOCTYPE, PAGE, "code_hash", "old")
		with patch(CHAT, return_value=({"guide": "New text."}, "mistral-test")):
			page_guide.refresh_all()
		self.assertEqual(frappe.db.get_value(page_guide.DOCTYPE, PAGE, "guide"), "New text.")
		# a person checked it: kept, only marked as out of date
		frappe.db.set_value(page_guide.DOCTYPE, PAGE, {"code_hash": "old", "reviewed": 1})
		with patch(CHAT) as chat:
			page_guide.refresh_all()
		chat.assert_not_called()
		row = frappe.db.get_value(page_guide.DOCTYPE, PAGE, ["guide", "out_of_date"], as_dict=True)
		self.assertEqual((row.guide, row.out_of_date), ("New text.", 1))

	def test_without_mistral_nothing_is_written(self):
		with patch.object(page_guide.llm, "get_mistral_settings", return_value=None), patch(CHAT) as chat:
			page_guide.refresh_all()
		chat.assert_not_called()
		self.assertFalse(frappe.db.count(page_guide.DOCTYPE))

	def test_generate_again_needs_write_permission(self):
		self.write()
		if not frappe.db.exists("User", PLAIN_USER):
			frappe.get_doc({"doctype": "User", "email": PLAIN_USER, "first_name": "Plain", "user_type": "System User",
				"send_welcome_email": 0}).insert(ignore_permissions=True)
		frappe.set_user(PLAIN_USER)
		with patch(CHAT) as chat, self.assertRaises(frappe.PermissionError):
			page_guide.generate_page_guide(PAGE)
		chat.assert_not_called()
