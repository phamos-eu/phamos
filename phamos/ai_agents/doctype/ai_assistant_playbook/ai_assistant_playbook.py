# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Procedures and decisions every AI assistant reads (#2313, #2314).

Assistants (role AI Assistant) may only suggest entries: whatever they send, a new entry of theirs is
saved inactive with Origin "Suggested". A trainer edits and activates it. An assistant never changes an
entry once it exists, so it can't rewrite its own instructions.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import fmt_money

from phamos.ai_agents.playbook import MAX_PROMPT_CHARS, can_edit, prompt_part


class AIAssistantPlaybook(Document):
	def validate(self):
		if self.is_new():
			if can_edit():
				# a trainer's own entry; "Suggested" only ever comes from an assistant
				self.origin = "Manual"
				self.suggested_by = None
			else:
				self.origin = "Suggested"
				self.suggested_by = frappe.session.user
				self.active = 0
		elif not can_edit():
			frappe.throw(_("Only a trainer can change a playbook entry."), frappe.PermissionError)
		self.warn_if_too_long()

	def warn_if_too_long(self):
		"""Tell the trainer when the in-app assistant would leave this entry out for its length alone (#2315)."""
		length = len(prompt_part(self))
		if not self.active or length <= MAX_PROMPT_CHARS:
			return
		frappe.msgprint(
			_(
				"With its title, this entry has {0} characters. The assistant reads at most {1} characters of playbook at once, so it leaves out this entry and all entries after it."
			).format(fmt_money(length, precision=0), fmt_money(MAX_PROMPT_CHARS, precision=0)),
			indicator="orange",
			alert=True,
		)
