import os

from frappe.tests.utils import FrappeTestCase

JS_PATH = os.path.join(os.path.dirname(__file__), "..", "public", "js", "phriend_issue.js")


class TestPhriendIssueButton(FrappeTestCase):
	def setUp(self):
		with open(JS_PATH, encoding="utf-8") as f:
			self.source = f.read()

	def test_create_button_is_removed_when_issue_has_gitlab_issue(self):
		self.assertIn("if (!frm.doc.gitlab_issue_url) return;", self.source)
		self.assertIn('frm.remove_custom_button(__("Create GitLab Issue"))', self.source)
		self.assertIn('frm.remove_custom_button(__("Create another GitLab Issue"))', self.source)
