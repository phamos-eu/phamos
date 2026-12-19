# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Configurator Follow-up (#1787): one mail with a short question set, its status and its answers.

The engine (phamos.configurator.followups.engine) creates, sends and closes the rows. Once Completed, the
answers and the AI note are frozen: they are what the prospect said, the raw data for later comparisons.
"""

import frappe
from frappe import _
from frappe.model.document import Document

FROZEN = ("answers", "ai_used", "ai_tool")


class ConfiguratorFollowup(Document):
	def before_insert(self):
		configuration = frappe.db.get_value("Implementation Configuration", self.configuration,
			["contact_email", "language"], as_dict=True) or {}
		# Always from the configuration: the field's own default ("de") is set before this runs.
		self.contact_email = configuration.get("contact_email") or self.contact_email
		self.language = "en" if configuration.get("language") == "en" else "de"

	def validate(self):
		before = self.get_doc_before_save()
		if not before or before.status != "Completed":
			return
		for field in FROZEN:
			if field == "answers":
				changed = _rows(before.answers) != _rows(self.answers)
			else:
				changed = (before.get(field) or "") != (self.get(field) or "")
			if changed:
				frappe.throw(_("The answers of a completed follow-up can't be changed."))


def _rows(rows):
	return [(r.part, r.question_key, r.block_item, r.value, r.value_text) for r in rows]
