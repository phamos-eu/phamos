# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The AI Assistant Playbook as one manual (#2313, #2314).

`get_playbook` is what an assistant with API access calls once to receive its complete operating manual:
the active entries for its agent and those for every assistant, in reading order. `entries_for` gives the
same entries to server-side prompts (#2315).
"""

import frappe

DOCTYPE = "AI Assistant Playbook"
AI_ROLE = "AI Assistant"
EDITOR_ROLES = {"System Manager", "Issue Assistant Trainer"}


def can_edit(user=None):
	"""Trainers and System Managers write the playbook; assistants only suggest."""
	user = user or frappe.session.user
	return user == "Administrator" or bool(EDITOR_ROLES & set(frappe.get_roles(user)))


def agent_of(user):
	"""The AI Agent that runs as this user, if any."""
	return frappe.db.get_value("AI Agent", {"user": user}, "name") if user else None


def entries_for(agent=None):
	"""Active entries for `agent` and for every assistant, ordered. No permission check: server side only."""
	rows = frappe.get_all(
		DOCTYPE,
		filters={"active": 1},
		fields=["name", "title", "category", "ai_agent", "reading_order", "content"],
		order_by="reading_order asc, title asc",
	)
	return [row for row in rows if not row.ai_agent or row.ai_agent == agent]


@frappe.whitelist()
def get_playbook(agent=None):
	"""The complete manual for the caller: active entries for `agent` (default: the AI Agent that runs as
	the caller) and for every assistant, in reading order."""
	frappe.has_permission(DOCTYPE, "read", throw=True)
	agent = agent or agent_of(frappe.session.user)
	return [
		{"title": row.title, "category": row.category, "agent": row.ai_agent or None, "content": row.content}
		for row in entries_for(agent)
	]
