# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The Delete button on the open idea (ISS-002242) asks, calls the API and goes back to the list."""

import os

import frappe
from phamos.tests.compat import FrappeTestCase


def button_source():
	app_path = frappe.get_app_path("phamos")
	path = os.path.join(
		os.path.dirname(app_path), "personal_frontend", "src", "components", "IdeaDeleteButton.vue"
	)
	with open(path, encoding="utf-8") as handle:
		return handle.read()


class TestIdeaDeleteButton(FrappeTestCase):
	def test_button_asks_before_deleting(self):
		source = button_source()
		self.assertIn("Delete this idea? It is removed for good.", source)
		self.assertLess(source.index("window.confirm"), source.index("delete_idea"))

	def test_button_calls_delete_idea(self):
		self.assertIn("phamos.personal_cockpit.idea_delete.delete_idea", button_source())

	def test_button_goes_back_to_the_list(self):
		source = button_source()
		self.assertIn('router.push({ name: "Ideas" })', source)

	def test_button_is_shown_only_to_the_creator(self):
		source = button_source()
		self.assertIn('''v-if="variant !== 'link' && canDelete"''', source)
		self.assertIn("ownerName.value === currentUser()", source)
		self.assertIn("frappe.client.get_value", source)
