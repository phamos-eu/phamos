# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Phriend, "Identify duplicates": groups of open Phriend reports that look like the same problem,
and groups whose requests contradict each other.

Only Issues Phriend created (phriend_type is set) and still open, never other Issues (project and
customer work). The model gets their titles and the start of the reporter's comment, and answers
with groups; everything it says is checked here before it is shown: only Issues it was given, each
in at most one group.

What a person then does with a group:
- Merge: one Issue stays (an existing one or a new one), the others get the status Merged and "Merged Into"
  pointing to it; their GitLab issues move to it and their reporters are told where to follow it.
  No GitLab issue is created: that stays a triage decision (Create GitLab Issue on the Issue).
- Not the same / Send for review: the Issues are noted as reviewed together
  (phriend_reviewed_with) and are not suggested together again. A review adds a comment on each
  Issue and assigns them to Phriend Settings' "Assign To".
"""

import hashlib
import json
import re
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import cstr, escape_html, pretty_date, strip_html_tags

from phamos.ai_agents import llm
from phamos.phriend.boot import is_for_user
from phamos.phriend.setup import MERGED_STATUS


REPORT_DOCTYPE = "Issue"
CLOSED_STATUSES = ("Resolved", "Closed", MERGED_STATUS)
MAX_ISSUES = 150  # newest first; more would make the prompt too long for one call
TEXT_CHARS = 300  # of the reporter's comment, per Issue
CACHE_SECONDS = 10 * 60  # the same Issues, unchanged, get the same answer without a new call
# mistral-small missed group members in about half the runs on the sample reports; medium found all, every time
MODEL = "mistral-medium-latest"
KINDS = ("same", "contradicting")
FIELDS = [
	"name",
	"subject",
	"phriend_comment",
	"phriend_type",
	"phriend_ref_doctype",
	"phriend_route",
	"phriend_reported_by_name",
	"phriend_reviewed_with",
	"status",
	"creation",
	"modified",
]

SYSTEM = """You review bug reports and improvement requests that users of an ERP system sent.
Find groups among them:
- "same": two or more reports about the same problem or asking for the same change, even when
  written by different people in different words or languages.
- "contradicting": two or more requests about the same thing that ask for opposite outcomes, so
  they cannot both be done, e.g. one asks to make a field required and another asks to remove it.
  Opposite requests are always "contradicting", never "same".
Reports that are only about the same page or feature but describe different problems are not a
group. Put all reports about one problem into its one group, not just two of them. Leave every
report that has no partner out. When unsure, leave it out.
Write the reason first, then choose the kind that matches it.
Answer with JSON only:
{"groups": [{"reason": "<one short sentence, in English>", "kind": "same" | "contradicting",
"title": "<short name of the problem, in English>", "issues": ["<id>", ...]}]}
Use only the ids given. Put each report in one group at most. No groups: {"groups": []}."""


def _title(subject):
	# the subject without the "[Bug] " the report got from its type
	return re.sub(r"^\[[^\]]*\]\s*", "", cstr(subject)).strip()


def _text(value):
	return re.sub(r"\s+", " ", strip_html_tags(cstr(value))).strip()[:TEXT_CHARS]


def open_phriend_issues():
	"""The open Phriend Issues the user may read, newest first, up to MAX_ISSUES + 1."""
	return frappe.get_list(
		REPORT_DOCTYPE,
		filters={"phriend_type": ["is", "set"], "status": ["not in", CLOSED_STATUSES]},
		fields=FIELDS,
		order_by="creation desc",
		limit_page_length=MAX_ISSUES + 1,
	)


def build_prompt(rows):
	lines = []
	for row in rows:
		item = {"id": row.name, "type": row.phriend_type, "title": _title(row.subject)}
		text = _text(row.phriend_comment)
		if text:
			item["text"] = text
		page = row.phriend_ref_doctype or row.phriend_route
		if page:
			item["page"] = page
		lines.append(json.dumps(item, ensure_ascii=False))
	return "Reports, one JSON object per line:\n" + "\n".join(lines)


def clean_groups(answer, rows):
	"""The model's groups, checked: a known kind, only ids it was given, each id once, two or more
	per group. "same" groups first."""
	known = {row.name for row in rows}
	used = set()
	groups = []
	for group in (answer or {}).get("groups") or []:
		if not isinstance(group, dict) or group.get("kind") not in KINDS:
			continue
		ids = []
		for name in group.get("issues") or []:
			name = cstr(name).strip()
			if name in known and name not in used and name not in ids:
				ids.append(name)
		if len(ids) < 2:
			continue
		used.update(ids)
		groups.append(
			{
				"kind": group["kind"],
				"title": cstr(group.get("title")).strip()[:120],
				"reason": cstr(group.get("reason")).strip()[:300],
				"issues": ids,
			}
		)
	groups.sort(key=lambda g: KINDS.index(g["kind"]))
	return groups


def _names(value):
	return {name for name in cstr(value).split("\n") if name.strip()}


def drop_reviewed(groups, rows):
	"""Groups without the Issues a person already reviewed together (Not the same, Send for
	review): a group keeps each Issue that was not reviewed with one kept before it, and goes when
	fewer than two are left. Applied after the cache, so a decision shows at once."""
	reviewed = {row.name: _names(row.get("phriend_reviewed_with")) for row in rows}

	def apart(a, b):
		return b in reviewed.get(a, ()) or a in reviewed.get(b, ())

	result = []
	for group in groups:
		kept = []
		for name in group["issues"]:
			if not any(apart(name, other) for other in kept):
				kept.append(name)
		if len(kept) >= 2:
			result.append({**group, "issues": kept})
	return result


def _gitlab_refs(names):
	"""{Issue: "#881"}: the first GitLab issue of each, for the rows (a merge keeps it)."""
	refs = {}
	for row in frappe.get_all(
		"GitLab Issue",
		filters={"issue": ["in", list(names)]},
		fields=["issue", "issue_id"],
		order_by="creation asc",
	):
		refs.setdefault(row.issue, f"#{row.issue_id}")
	return refs


def _row(row, gitlab=None):
	return {
		"name": row.name,
		"title": _title(row.subject) or row.name,
		"type": row.phriend_type,
		"status": _(row.status),
		"reported_by": row.phriend_reported_by_name or "",
		"when": pretty_date(row.creation),
		"creation": cstr(row.creation),
		"gitlab": gitlab or "",
	}


def _cache_key(rows):
	stamp = "|".join(f"{row.name}:{row.modified}" for row in rows)
	return "phriend:duplicates:" + hashlib.sha1(stamp.encode()).hexdigest()


@frappe.whitelist(methods=["POST"])
def find_duplicates():
	"""Groups of open Phriend reports that look the same or contradict each other.

	Returns {"checked": how many were compared, "capped": there were more, "groups": [{"kind",
	"title", "reason", "issues": [{"name", "title", "type", "status", "reported_by", "when"}]}]}.
	"""
	if not is_for_user():
		frappe.throw(_("You are not allowed to use Phriend"), frappe.PermissionError)
	frappe.has_permission(REPORT_DOCTYPE, "read", throw=True)

	rows = open_phriend_issues()
	capped = len(rows) > MAX_ISSUES
	rows = rows[:MAX_ISSUES]
	result = {"checked": len(rows), "capped": capped, "groups": []}
	if len(rows) < 2:
		return result

	# keyed by the Issues themselves: a user who can read other Issues gets another key
	key = _cache_key(rows)
	# expires=True: a miss must not stick in the request's local cache, set_value(expires_in_sec) skips it
	groups = frappe.cache.get_value(key, expires=True)
	if groups is None:
		try:
			answer, _model = llm.chat_json(build_prompt(rows), model=MODEL, system=SYSTEM)
		except llm.LLMNotConfigured:
			frappe.throw(_("The AI is not set up yet: add the Mistral API key in phamos Settings."))
		except Exception:
			frappe.log_error(title="Phriend: Identify duplicates failed", message=frappe.get_traceback())
			frappe.throw(_("Phriend could not check the reports right now. Try again later."))
		groups = clean_groups(answer, rows)
		frappe.cache.set_value(key, groups, expires_in_sec=CACHE_SECONDS)

	groups = drop_reviewed(groups, rows)
	by_name = {row.name: row for row in rows}
	refs = _gitlab_refs({name for group in groups for name in group["issues"]}) if groups else {}
	result["groups"] = [
		{
			**group,
			"issues": [_row(by_name[name], refs.get(name)) for name in group["issues"] if name in by_name],
		}
		for group in groups
	]
	return result


# --------------------------------------------------------------------------
# What a person does with a group
# --------------------------------------------------------------------------

PRIORITY_ORDER = ("Low", "Medium", "High", "Urgent")


def _issue_link(name):
	return f'<a href="/app/issue/{quote(name)}">{escape_html(name)}</a>'


def _open_phriend_docs(issues):
	"""The Issues of a group, each one the user may change, reported via Phriend and still open."""
	if isinstance(issues, str):
		issues = json.loads(issues)
	names = list(dict.fromkeys(cstr(name).strip() for name in issues or [] if cstr(name).strip()))
	if len(names) < 2:
		frappe.throw(_("Choose at least two Issues."))
	docs = []
	for name in names:
		doc = frappe.get_doc(REPORT_DOCTYPE, name)
		doc.check_permission("write")
		if not doc.phriend_type:
			frappe.throw(_("{0} was not reported via Phriend.").format(name))
		if doc.status in CLOSED_STATUSES:
			frappe.throw(_("{0} is already closed or merged.").format(name))
		docs.append(doc)
	return docs


def _note_reviewed(docs):
	"""Each Issue remembers the others, so they are not suggested together again."""
	for doc in docs:
		names = _names(doc.phriend_reviewed_with) | {other.name for other in docs if other.name != doc.name}
		doc.db_set("phriend_reviewed_with", "\n".join(sorted(names)), update_modified=False)


@frappe.whitelist(methods=["POST"])
def mark_not_duplicates(issues):
	"""Not the same: these Issues are not suggested together again."""
	_note_reviewed(_open_phriend_docs(issues))
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def request_review(issues, reason=None):
	"""Contradicting requests: a comment on each Issue naming the others, and an assignment to the
	person in Phriend Settings' "Assign To", who decides. Returns {"assigned_to": user or None}."""
	from frappe.desk.form.assign_to import add as assign_to

	docs = _open_phriend_docs(issues)
	reason = cstr(reason).strip()[:300]
	assignee = frappe.get_cached_doc("Phriend Settings").assign_to
	for doc in docs:
		others = ", ".join(_issue_link(other.name) for other in docs if other is not doc)
		text = _("Contradicts {0}.").format(others)
		if reason:
			text += " " + escape_html(reason)
		doc.add_comment("Comment", text + " " + _("Needs a decision before work starts."))
		if assignee:
			assign_to(
				{
					"assign_to": [assignee],
					"doctype": REPORT_DOCTYPE,
					"name": doc.name,
					"description": _("Decide between contradicting requests: {0}").format(doc.subject),
				}
			)
	_note_reviewed(docs)
	return {"assigned_to": assignee or None}


@frappe.whitelist(methods=["POST"])
def merge_issues(issues, keep=None, title=None):
	"""Merge a group: `keep` (one of `issues`) stays, or, without it, a new Issue named `title` is
	created; the others get the status Merged and Merged Into pointing to it. Returns {"name", "merged"}."""
	docs = _open_phriend_docs(issues)
	if keep:
		target = next((doc for doc in docs if doc.name == keep), None)
		if not target:
			frappe.throw(_("The Issue to keep must be one of those merged."))
		closing = [doc for doc in docs if doc is not target]
	else:
		target = _new_issue(docs, title)
		closing = docs

	closing_names = {doc.name for doc in closing}
	if target.get("duplicate_of") in closing_names:
		# the kept Issue is the original now
		frappe.db.set_value("Issue", target.name, "duplicate_of", None, update_modified=False)
		target.duplicate_of = None
	# #2316: merged Issues are duplicates of the original, one step away: the kept Issue, or the Issue the
	# kept one is itself a duplicate of
	original = target.get("duplicate_of") or target.name
	for doc in closing:
		doc.phriend_merged_into = target.name
		doc.duplicate_of = original
		# its own duplicates now belong to the original too, so none points to a merged one
		for name in frappe.get_all(
			"Issue", filters={"duplicate_of": doc.name, "name": ("!=", original)}, pluck="name"
		):
			frappe.db.set_value("Issue", name, "duplicate_of", original, update_modified=False)
		doc.status = MERGED_STATUS
		doc.flags.ignore_mandatory = (
			True  # only the status changes; an old Issue may lack a newer required field
		)
		doc.save()
		doc.add_comment("Info", _("Merged into {0}.").format(_issue_link(target.name)))
		_move_gitlab_issues(doc, target)
		_tell_reporter(doc, target)
	target.add_comment(
		"Info", _("Merged here: {0}.").format(", ".join(_issue_link(doc.name) for doc in closing))
	)
	return {"name": target.name, "merged": [doc.name for doc in closing]}


def _new_issue(docs, title):
	"""One Issue for the whole group: the reports' descriptions, links to them, the highest priority."""
	docs = sorted(docs, key=lambda doc: doc.creation)
	first = docs[0]
	types = [doc.phriend_type for doc in docs]
	report_type = max(set(types), key=types.count)
	title = cstr(title).strip() or _title(first.subject)

	def shared(field):
		values = {doc.get(field) for doc in docs}
		return values.pop() if len(values) == 1 else None

	priorities = [doc.priority for doc in docs if doc.priority in PRIORITY_ORDER]
	issue = frappe.new_doc(REPORT_DOCTYPE)
	issue.subject = f"[{report_type}] {title}"[:140]
	issue.status = "Open"
	issue.priority = max(priorities, key=PRIORITY_ORDER.index) if priorities else first.priority
	issue.issue_type = first.issue_type
	issue.project = shared("project")
	issue.custom_implementation = shared("custom_implementation")
	issue.raised_by = frappe.db.get_value("User", frappe.session.user, "email") or frappe.session.user
	issue.phriend_type = report_type
	issue.phriend_reported_by = frappe.session.user
	issue.phriend_ref_doctype = shared("phriend_ref_doctype")
	issue.phriend_route = shared("phriend_route")
	issue.phriend_comment = "\n\n".join(
		f"{doc.name} ({doc.phriend_reported_by_name or '?'}): {doc.phriend_comment}"
		for doc in docs
		if doc.phriend_comment
	)
	issue.description = f"<p>{escape_html(_('Merged from these Phriend reports:'))}</p>" + "".join(
		f"<h4>{_issue_link(doc.name)} {escape_html(_title(doc.subject))}"
		f" ({escape_html(doc.phriend_reported_by_name or '')})</h4>{doc.description or ''}"
		for doc in docs
	)
	issue.flags.ignore_mandatory = True
	issue.insert()
	return issue


def _move_gitlab_issues(doc, target):
	"""The GitLab issues of a merged Issue now belong to the one that stays: no work is done twice."""
	for name in frappe.get_all("GitLab Issue", filters={"issue": doc.name}, pluck="name"):
		frappe.db.set_value("GitLab Issue", name, "issue", target.name, update_modified=False)
	if doc.gitlab_issue_url and not target.gitlab_issue_url:
		target.db_set("gitlab_issue_url", doc.gitlab_issue_url, update_modified=False)


def _tell_reporter(doc, target):
	user = doc.phriend_reported_by
	if not user or user == frappe.session.user or not frappe.db.exists("User", user):
		return
	from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

	enqueue_create_notification(
		user,
		{
			"type": "Alert",
			"document_type": REPORT_DOCTYPE,
			"document_name": target.name,
			"from_user": frappe.session.user,
			"subject": _("Your report {0} was merged into {1}. Follow it there.").format(
				doc.name, target.name
			),
		},
	)


def validate_duplicate_of(doc, method=None):
	"""Issue.validate (#2316): "Duplicate of" names the original. Not the Issue itself, and not an Issue that
	is itself a duplicate, so the original is always one step away. It only marks: the status stays.

	Checked only when the field changes, so it never blocks an unrelated save."""
	if not doc.get("duplicate_of") or not doc.has_value_changed("duplicate_of"):
		return
	if doc.duplicate_of == doc.name:
		frappe.throw(_("An Issue can't be a duplicate of itself."))
	if frappe.db.exists("Issue", {"duplicate_of": doc.name}):
		# its duplicates would be two steps from the original (AI review on !1479)
		frappe.throw(
			_("{0} is the original of other duplicates, so it can't be a duplicate itself.").format(doc.name)
		)
	original_of_target = frappe.db.get_value("Issue", doc.duplicate_of, "duplicate_of")
	if original_of_target:
		frappe.throw(
			_("{0} is itself a duplicate of {1}. Set {1} as the original.").format(
				doc.duplicate_of, original_of_target
			)
		)
