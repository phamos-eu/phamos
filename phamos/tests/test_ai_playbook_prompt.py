# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The playbook as a prompt section (#2315): reading order, size cap, nothing without entries."""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.ai_agents import playbook


def entry(name, title, content):
	return frappe._dict(name=name, title=title, content=content)


class TestPlaybookPromptSection(FrappeTestCase):
	def test_no_entries_no_section(self):
		with patch.object(playbook, "entries_for", return_value=[]):
			self.assertEqual(playbook.prompt_section("Agent"), ("", [], []))

	def test_entries_in_order(self):
		rows = [entry("A", "First", "one"), entry("B", "Second", "two")]
		with patch.object(playbook, "entries_for", return_value=rows) as read:
			text, used, left_out = playbook.prompt_section("Agent")
		read.assert_called_once_with("Agent")
		self.assertLess(text.index("## First\none"), text.index("## Second\ntwo"))
		self.assertEqual((used, left_out), (["A", "B"], []))

	def test_cap_leaves_out_whole_entries_from_the_end(self):
		rows = [entry("A", "First", "x" * 50), entry("B", "Second", "y" * 50), entry("C", "Third", "z")]
		with patch.object(playbook, "entries_for", return_value=rows), patch.object(playbook, "MAX_PROMPT_CHARS", 100):
			text, used, left_out = playbook.prompt_section("Agent")
		self.assertEqual((used, left_out), (["A"], ["B", "C"]))  # C would fit, but nothing jumps the queue
		self.assertNotIn("y", text.split("## First")[1])
