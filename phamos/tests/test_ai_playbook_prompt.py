# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The playbook as a prompt section (#2315): reading order, size cap, nothing without entries, and the
warning for an entry the cap would leave out."""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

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

	def warnings_for(self, content, active=1):
		doc = frappe.get_doc({"doctype": playbook.DOCTYPE, "title": "Long", "category": "Workflow",
			"active": active, "content": content})
		with patch.object(frappe, "msgprint") as msgprint:
			doc.validate()
		return [call.args[0] for call in msgprint.call_args_list]

	def test_warns_exactly_when_the_entry_is_left_out(self):
		room = playbook.MAX_PROMPT_CHARS - len("## Long\n")  # the title counts too
		for content, fits in (("x" * room, True), ("x" * (room + 1), False), ("x" * room + "\n\n", True)):
			with patch.object(playbook, "entries_for", return_value=[entry("A", "Long", content)]):
				_text, _used, left_out = playbook.prompt_section("Agent")
			self.assertEqual((left_out == [], self.warnings_for(content) == []), (fits, fits), len(content))

	def test_inactive_entry_gives_no_warning(self):
		self.assertEqual(self.warnings_for("x" * (playbook.MAX_PROMPT_CHARS + 1), active=0), [])
