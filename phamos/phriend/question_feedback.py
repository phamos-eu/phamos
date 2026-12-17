# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Phriend learns from its questions: which ones reporters removed with ×, which ones they answered.

One Phriend Question Feedback row per question of a report that was sent (never for one closed unsent).
The next report from the same page with the same type sends the latest of them to the AI model with the
report: removed ones not to ask again, answered ones as good examples. The model itself is not changed.
The answers stay in the Issue's Validation; only the questions are kept here. A wrong row (a good question
removed by mistake) is simply deleted.
"""

import frappe
from frappe.utils import cstr, now_datetime

DOCTYPE = "Phriend Question Feedback"
REMOVED = "Removed"
ANSWERED = "Answered"
REPORT_TYPES = ("Bug", "Improvement", "Question", "Other")
MAX_QUESTION = 200
MAX_PER_REPORT = 10
# how many of the latest rows go to the model, per result
MAX_REMOVED = 10
MAX_ANSWERED = 5


def page_of(route, ref_doctype):
	"""The page a report was made on, as the rows name it: the DocType (Sales Invoice), else the Desk page
	from the route (developer-action-panel)."""
	if ref_doctype:
		return cstr(ref_doctype)[:140]
	parts = cstr(route).strip("/").split("/")
	page = parts[1] if parts[0] == "app" and len(parts) > 1 else parts[0]
	return page[:140]


def save(issue, route, ref_doctype, report_type, feedback):
	"""A row per question of the report sent as `issue`. feedback: {"answered": [text], "removed": [text]}
	from the flow, or its JSON. Never stops the report: a failure is only logged."""
	try:
		from phamos.phriend.clarify import _list

		data = frappe.parse_json(feedback) if isinstance(feedback, str) else feedback
		data = data if isinstance(data, dict) else {}
		page = page_of(route, ref_doctype)
		report_type = report_type if report_type in REPORT_TYPES else None
		seen = set()
		for result, key in ((ANSWERED, "answered"), (REMOVED, "removed")):
			for text in _list(data.get(key))[:MAX_PER_REPORT]:
				question = " ".join(cstr(text).split())[:MAX_QUESTION]
				if not question or question in seen:
					continue
				seen.add(question)
				frappe.get_doc({
					"doctype": DOCTYPE,
					"question": question,
					"result": result,
					"page": page,
					"report_type": report_type,
					"issue": issue,
					"date": now_datetime(),
				}).insert(ignore_permissions=True)
	except Exception:
		frappe.log_error(title="Phriend: question feedback not saved", reference_doctype="Issue", reference_name=issue)


def for_prompt(route, ref_doctype, report_type):
	"""The lines for the model's prompt: past feedback on this page and type, or "" when there is none."""
	page = page_of(route, ref_doctype)
	if not page or report_type not in REPORT_TYPES:
		return ""
	filters = {"page": page, "report_type": report_type}
	removed = _latest(filters, REMOVED, MAX_REMOVED)
	answered = [q for q in _latest(filters, ANSWERED, MAX_ANSWERED) if q not in removed]
	lines = []
	if removed:
		lines += ["Reporters on this page removed these questions as not helpful: never ask them, nor the same "
			"in other words:", *(f"- {q}" for q in removed)]
	if answered:
		lines += ["Reporters on this page answered these questions: good examples of what to ask:",
			*(f"- {q}" for q in answered)]
	return "\n".join(lines)


def _latest(filters, result, limit):
	rows = frappe.get_all(DOCTYPE, filters={**filters, "result": result}, pluck="question",
		order_by="date desc", limit=limit * 3)
	return list(dict.fromkeys(rows))[:limit]


def on_issue_trash(doc, method=None):
	"""Issue on_trash: the feedback stays, without its link to the Issue, so the Issue can be deleted."""
	frappe.db.set_value(DOCTYPE, {"issue": doc.name}, "issue", None, update_modified=False)
