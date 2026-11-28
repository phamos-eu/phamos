# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Settings of the phamos Issue Assistant (#2111). Read by phamos.ai_agents.agents.issue."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint


class IssueAssistantSettings(Document):
	def validate(self):
		# 0 would mean "accepted at once" / "no statistics"; at least one day (AI review on !1392)
		for field in ("accept_after_days", "stats_window_days"):
			if self.meta.has_field(field) and cint(self.get(field)) < 1:
				frappe.throw(_("{0} must be at least 1.").format(_(self.meta.get_label(field))))
