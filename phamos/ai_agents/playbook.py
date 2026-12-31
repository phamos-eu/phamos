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
# the playbook part of a model prompt, all entries together (#2315)
MAX_PROMPT_CHARS = 12000


def can_edit(user=None):
	"""Trainers and System Managers write the playbook; assistants only suggest."""
	user = user or frappe.session.user
	return user == "Administrator" or bool(EDITOR_ROLES & set(frappe.get_roles(user)))


def agent_of(user):
	"""The AI Agent that runs as this user, if any."""
	return frappe.db.get_value("AI Agent", {"user": user}, "name") if user else None


def entries_for(agent=None):
	"""Active entries for `agent` and for every assistant, ordered. No permission check: server side only."""
	if not frappe.db.table_exists(DOCTYPE):
		return []  # deployed but not migrated yet: the assistant runs without a playbook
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


def prompt_part(entry):
	"""One entry as it stands in the prompt. Its length is what counts against MAX_PROMPT_CHARS."""
	return f"## {entry.title}\n{(entry.content or '').strip()}"


def prompt_section(agent=None):
	"""The playbook as a prompt section for the in-app assistant (#2315): the active entries for `agent` and for
	every assistant, in reading order, at most MAX_PROMPT_CHARS together. Entries that don't fit are left out
	whole, the last ones first. Returns (text, used, left_out); text is "" without entries. Entries are written or
	activated by trainers, never by an assistant, so they are instructions, not data."""
	parts, used, left_out, size = [], [], [], 0
	for entry in entries_for(agent):
		part = prompt_part(entry)
		if left_out or size + len(part) > MAX_PROMPT_CHARS:
			left_out.append(entry.name)
			continue
		parts.append(part)
		used.append(entry.name)
		size += len(part)
	if not parts:
		return "", used, left_out
	text = (
		"How phamos wants you to work (the AI Assistant Playbook, written by people). Follow it. Where a rule "
		"people taught you for this customer is more specific, that rule wins.\n\n" + "\n\n".join(parts) + "\n\n"
	)
	return text, used, left_out
