# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The Delete button sits in the row of the open idea and follows the idea that is open (ISS-002242)."""

import os

import frappe
from phamos.tests.compat import FrappeTestCase


def frontend_source(*parts):
	app_path = frappe.get_app_path("phamos")
	path = os.path.join(os.path.dirname(app_path), "personal_frontend", "src", *parts)
	with open(path, encoding="utf-8") as handle:
		return handle.read()


class TestIdeaDeleteRow(FrappeTestCase):
	def test_button_is_placed_once_inside_the_page_layout(self):
		source = frontend_source("views", "IdeaDetail.vue")
		self.assertEqual(source.count("<IdeaDeleteButton"), 1)
		self.assertGreater(source.index("<IdeaDeleteButton"), source.index('<div class="flex h-full'))

	def test_button_is_in_the_row_with_hand_in_for_vote(self):
		source = frontend_source("views", "IdeaDetail.vue")
		button = source.index("<IdeaDeleteButton")
		self.assertGreater(button, source.index("<DocSyncBanner"))
		self.assertLess(button, source.index('<template v-if="idea.vote_status">'))

	def test_button_is_keyed_by_the_open_idea(self):
		source = frontend_source("views", "IdeaDetail.vue")
		self.assertIn('<IdeaDeleteButton :key="idea.name" :idea="idea" />', source)

	def test_owner_lookup_follows_the_open_idea(self):
		source = frontend_source("components", "IdeaDeleteButton.vue")
		self.assertIn("watch(", source)
		self.assertIn("() => props.idea && props.idea.name", source)
		self.assertIn('loadedOwner.value = ""', source)
		self.assertIn("props.idea.name !== name", source)
		self.assertNotIn("onMounted", source)
