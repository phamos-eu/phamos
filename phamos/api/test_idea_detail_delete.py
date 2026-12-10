# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The open idea page shows the Delete button to the creator (ISS-002242)."""

import ast
import os

import frappe
from frappe.tests.utils import FrappeTestCase


def detail_source():
	app_path = frappe.get_app_path("phamos")
	path = os.path.join(os.path.dirname(app_path), "personal_frontend", "src", "views", "IdeaDetail.vue")
	with open(path, encoding="utf-8") as handle:
		return handle.read()


def get_idea_sources():
	found = []
	for root, _dirs, files in os.walk(frappe.get_app_path("phamos")):
		for filename in files:
			if not filename.endswith(".py") or filename.startswith("test_"):
				continue
			with open(os.path.join(root, filename), encoding="utf-8") as handle:
				text = handle.read()
			if "def get_idea" not in text:
				continue
			try:
				tree = ast.parse(text)
			except SyntaxError:
				continue
			for node in ast.walk(tree):
				if isinstance(node, ast.FunctionDef) and node.name == "get_idea":
					found.append(ast.get_source_segment(text, node) or "")
	return found


class TestIdeaDetailDelete(FrappeTestCase):
	def test_open_idea_uses_the_delete_button(self):
		source = detail_source()
		self.assertIn("IdeaDeleteButton", source)
		self.assertIn("<IdeaDeleteButton", source)

	def test_get_idea_returns_the_owner(self):
		sources = get_idea_sources()
		self.assertTrue(sources, "get_idea was not found")
		self.assertTrue(
			any('"owner"' in body or "'owner'" in body for body in sources),
			"get_idea must include owner",
		)
