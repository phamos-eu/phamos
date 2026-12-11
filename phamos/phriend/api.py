# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Phriend: a report from the desk becomes an Issue (+ ToDo); a triaged Issue can become a GitLab issue."""

import base64
import binascii
import json
import re
from urllib.parse import quote, unquote

import frappe
import requests
from frappe import _
from frappe.desk.form.assign_to import add as assign_to
from frappe.utils import cint, cstr, escape_html, get_url, pretty_date, to_markdown
from frappe.utils.password import get_decrypted_password

from phamos.phriend import events as phriend_events
from phamos.phriend import feedback as phriend_feedback
from phamos.phriend import quiet as phriend_quiet
from phamos.phriend import shortcut as phriend_shortcut
from phamos.phriend import voice as phriend_voice
from phamos.phriend.boot import is_for_user, web_boot
from phamos.phriend.gitlab_issues import link_created

MAX_SCREENSHOT_BYTES = 15 * 1024 * 1024
REPORT_DOCTYPE = "Issue"
REPORT_TYPES = ("Bug", "Improvement", "Question", "Other")  # "Other" is "Something else" in the flow (#1900)
# "Improvement" was "Idea" (#1924); a tab still running the old flow, or its saved draft, sends "Idea"
OLD_REPORT_TYPES = {"Idea": "Improvement"}
PRIORITIES = ("Low", "Medium", "High", "Urgent")
CLOSED_STATUSES = ("Resolved", "Closed")
REPORT_LIST_CAP = 100  # badge and "Already reported here" count up to this
DEFAULT_GITLAB_PROJECT = "phamos/phamos"
TIMEOUT = 30


def _settings():
	return frappe.get_cached_doc("Phriend Settings")


def _check_allowed():
	settings = _settings()
	if not settings.enabled:
		frappe.throw(_("Phriend is disabled"), frappe.PermissionError)
	if settings.allowed_role and settings.allowed_role not in frappe.get_roles():
		frappe.throw(_("You are not allowed to use Phriend"), frappe.PermissionError)
	return settings


# --------------------------------------------------------------------------
# Report -> Issue (+ ToDo)
# --------------------------------------------------------------------------


# What a report is made of: the flow sends these, and a system with a target forwards them.
REPORT_FIELDS = (
	"title",
	"comment",
	"report_type",
	"priority",
	"route",
	"page_url",
	"ref_doctype",
	"ref_docname",
	"context",
	"screenshot",
	"page_title",
)


@frappe.whitelist(methods=["POST"])
def create_report(
	title=None,
	comment=None,
	report_type="Bug",
	priority="Medium",
	route=None,
	page_url=None,
	ref_doctype=None,
	ref_docname=None,
	context=None,
	screenshot=None,
	page_title=None,
):
	"""Every step of the report flow can be skipped, so only the page is required (#1899).

	`page_title` is what the flow showed as "Reported on" (for example "Issue ISS-2026-00012");
	an empty title becomes that.

	On a system with a target system (Phriend Settings), the report becomes an Issue there and
	nothing is created here: returns {"name", "url"} of that Issue (phamos.phriend.remote).
	"""
	settings = _check_allowed()
	fields = {
		"title": title,
		"comment": comment,
		"report_type": report_type,
		"priority": priority,
		"route": route,
		"page_url": page_url,
		"ref_doctype": ref_doctype,
		"ref_docname": ref_docname,
		"context": context,
		"screenshot": screenshot,
		"page_title": page_title,
	}
	if settings.target_url:
		from phamos.phriend.remote import forward_report

		return forward_report(settings, fields)

	reporter = frappe.session.user
	return make_report(
		settings,
		fields,
		reporter=reporter,
		reporter_name=_full_name(reporter),
		reporter_email=frappe.db.get_value("User", reporter, "email") or reporter,
	)


IMPLEMENTATION_COCKPIT_ROUTE = "implementation-cockpit/"


def report_implementation(settings, route, ref_doctype, ref_docname, source=None):
	"""The Implementation a report belongs to, so the Implementation Cockpit can show it (#1671).

	In this order: the implementation of the Implementation Cockpit page it was made on; the
	implementation of the record it was made on; the Implementation of this system (Phriend
	Settings). A report from another system has neither page nor record here, so it gets none
	until that system's Implementation is known (#1937, #1953).
	"""
	if source:
		return None
	route = cstr(route).lstrip("/")
	if route.startswith(IMPLEMENTATION_COCKPIT_ROUTE):
		name = unquote(route[len(IMPLEMENTATION_COCKPIT_ROUTE) :].split("/", 1)[0])
		if name and frappe.db.exists("Implementation", name):
			return name
	if ref_doctype and ref_docname:
		if ref_doctype == "Implementation":
			return ref_docname
		if frappe.get_meta(ref_doctype).has_field("custom_implementation"):
			value = frappe.db.get_value(ref_doctype, ref_docname, "custom_implementation")
			if value:
				return value
	return settings.get("system_implementation") or None


def make_report(settings, fields, reporter, reporter_name, reporter_email, source=None):
	"""The Issue for one report, with its screenshot and ToDo. Returns {"name"}.

	reporter: the User who reported it, or None for a report from another system whose reporter
	has no user here (then only the name and e-mail are kept).
	source: {"system", "url"} for a report from another system (phamos.phriend.remote). Record
	names there say nothing here, so the record is not linked, only named and linked to there.
	"""
	f = {key: fields.get(key) for key in REPORT_FIELDS}
	report_type = OLD_REPORT_TYPES.get(cstr(f["report_type"]), f["report_type"] or "Bug")
	if report_type not in REPORT_TYPES:
		report_type = "Bug"
	priority = f["priority"] if f["priority"] in PRIORITIES else "Medium"
	route, comment = f["route"], f["comment"]
	ref_doctype, ref_docname = f["ref_doctype"], f["ref_docname"]
	if ref_doctype and not frappe.db.exists("DocType", ref_doctype):
		ref_doctype = None
	if not ref_doctype:
		ref_docname = None

	page_url = f["page_url"] or ""
	record_base = ""  # where the record link points: this site, or the system the report came from
	if source:
		page_url = _page_on(source["url"], page_url)
		record_base = source["url"]
	elif ref_docname and not frappe.db.exists(ref_doctype, ref_docname):
		# a form that is not saved yet ("new-sales-order-1") has no document to link; the route keeps the name
		ref_docname = None
	# a record on another system is named and linked to there, never linked here
	linked_docname = None if source else ref_docname

	title = cstr(f["title"]).strip() or _built_title(f["page_title"], route, ref_doctype, ref_docname)

	priority = "High" if priority == "Urgent" else priority  # Issue Priority has no Urgent

	issue = frappe.new_doc(REPORT_DOCTYPE)
	issue.subject = f"[{report_type}] {title}"[:140]
	issue.status = "Open"
	if frappe.db.exists("Issue Priority", priority):
		issue.priority = priority
	if frappe.db.exists("Issue Type", "Internal"):
		issue.issue_type = "Internal"
	issue.raised_by = reporter_email
	if settings.default_project:
		issue.project = settings.default_project
	issue.phriend_reported_by = reporter
	issue.phriend_reported_by_name = reporter_name
	issue.phriend_type = report_type
	issue.phriend_comment = comment or ""
	issue.phriend_route = cstr(route)[:140]
	issue.phriend_page_url = page_url
	issue.phriend_ref_doctype = ref_doctype
	issue.phriend_ref_docname = linked_docname
	issue.custom_implementation = report_implementation(settings, route, ref_doctype, linked_docname, source)
	issue.phriend_context = _pretty_json(f["context"])
	if source:
		issue.phriend_source_system = source["system"]
		issue.phriend_source_url = source["url"]
	issue.description = _description(
		comment, route, page_url, ref_doctype, ref_docname, reporter_name, record_base, source and source["system"]
	)

	# A screenshot that can't be used costs the screenshot, never the report (#1899).
	shot, shot_problem = _decode_screenshot(f["screenshot"]) if f["screenshot"] else (None, None)
	if shot_problem:
		issue.description += f"<p><small>{escape_html(_('The screenshot could not be saved: {0}').format(shot_problem))}</small></p>"
	issue.insert(ignore_permissions=True)
	if not reporter:
		# Reporter Name fetches from Reported By; with no user here, keep the name that was sent
		issue.db_set("phriend_reported_by_name", reporter_name, update_modified=False)

	if shot:
		file_url = _save_screenshot(issue.name, *shot)
		issue.db_set(
			{
				"phriend_screenshot": file_url,
				"description": issue.description
				+ f'<p><img src="{file_url}" alt="Screenshot" style="max-width: 100%"></p>',
			},
			update_modified=False,
		)

	assignee = settings.assign_to or reporter
	if assignee:
		assignment = {
			"assign_to": [assignee],
			"doctype": REPORT_DOCTYPE,
			"name": issue.name,
			"description": _("{0} (reported by {1})").format(issue.subject, reporter_name),
			"priority": priority,
		}
		if source:
			# the API user of the sending system may not read Issues here (role Phriend Remote
			# only); the Issue itself was inserted the same way, above
			from frappe.desk.form.assign_to import _add

			_add(assignment, ignore_permissions=True)
		else:
			assign_to(assignment)

	return {"name": issue.name}


def _page_on(base, page_url):
	"""The reported page on the system it was reported on: that system's address (sent by its
	server) with the path the browser sent. The browser's host is never used (see report._web_url)."""
	from phamos.phriend.report import _web_url

	path = _web_url(page_url)
	return f"{base}{path}" if path else ""


@frappe.whitelist(methods=["POST"])
def set_my_shortcut(shortcut=None):
	"""Change, switch off or reset the current user's Phriend shortcut (#1900).

	shortcut: a combination like "Mod+P", "Off" to switch it off, or empty to use the site's
	again (Phriend Settings). Returns the shortcut now in effect ("" when off).
	"""
	_check_allowed()
	value = cstr(shortcut).strip()
	if not value:
		frappe.defaults.clear_user_default(phriend_shortcut.USER_DEFAULT)
	elif value.lower() == phriend_shortcut.OFF.lower():
		frappe.defaults.set_user_default(phriend_shortcut.USER_DEFAULT, phriend_shortcut.OFF)
	else:
		frappe.defaults.set_user_default(phriend_shortcut.USER_DEFAULT, phriend_shortcut.normalize(value))
	return phriend_shortcut.user_shortcut()


def _check_quiet_allowed():
	settings = _check_allowed()
	if not cint(settings.get("quiet_mode")):
		frappe.throw(_("Leave me in peace is switched off in Phriend Settings"), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
def set_my_quiet(until=None, minutes=None):
	"""Leave me in peace (#2010) for the current user: minutes (counted on the server), or until
	"forever", a time in epoch ms (at most the rest of today), or empty to call Phriend back.
	Returns the user's quiet state."""
	_check_quiet_allowed()
	state = phriend_quiet.set_quiet(until, minutes)
	phriend_events.send_quiet_state(state)  # the user's other tabs (#2012)
	return state


@frappe.whitelist(methods=["POST"])
def set_my_warning_mute(minutes=0):
	"""Mute Phriend's red warnings for 30, 60 or 90 minutes (#2010); 0 to hear them again."""
	_check_quiet_allowed()
	state = phriend_quiet.set_warning_mute(minutes)
	phriend_events.send_quiet_state(state)  # the user's other tabs (#2012)
	return state


@frappe.whitelist(methods=["POST"])
def claim_my_bubble(day=None):
	"""One voice (#2011): may Phriend open a bubble by itself now? Uses one of the current user's
	bubbles for today (day: the browser's local date). Returns the day's count and "granted"."""
	settings = _check_allowed()
	if not cint(settings.get("one_voice")):
		frappe.throw(_("One voice is switched off in Phriend Settings"), frappe.PermissionError)
	return phriend_voice.claim(settings, day)


def _check_feedback_allowed():
	settings = _check_allowed()
	if not phriend_feedback.is_on(settings):
		frappe.throw(_("Rating questions are switched off in Phriend Settings"), frappe.PermissionError)
	return settings


@frappe.whitelist(methods=["POST"])
def get_my_feedback_requests():
	"""The current user's open rating questions (#2014). Fetched after the page loads, not in the
	boot: Desk caches the boot per user, and a new question would not show until that cache is
	cleared."""
	_check_feedback_allowed()
	return phriend_feedback.open_requests()


@frappe.whitelist(methods=["POST"])
def answer_feedback(name=None, rating=None, comment=None):
	"""Rating a fix (#2014): the current user's answer to one of their questions."""
	_check_feedback_allowed()
	return phriend_feedback.answer(cstr(name), rating, comment)


@frappe.whitelist(methods=["POST"])
def defer_feedback(name=None):
	"""The question was closed without an answer: ask again another day (at most 3 times)."""
	_check_feedback_allowed()
	return phriend_feedback.defer(cstr(name))


@frappe.whitelist(methods=["POST"])
def decline_feedback(name=None):
	"""'No thanks': never ask this question again."""
	_check_feedback_allowed()
	return phriend_feedback.decline(cstr(name))


@frappe.whitelist(methods=["POST"])
def ask_feedback_now(issue=None, round=None):
	"""Debug (phriend.ask_rating): ask the rating question for one report now, whether or not it
	is live. For those who may change Phriend Settings."""
	_check_feedback_allowed()
	frappe.has_permission("Phriend Settings", "write", throw=True)
	round_ = cstr(round) or phriend_feedback.FIRST
	if round_ not in (phriend_feedback.FIRST, phriend_feedback.LATER):
		frappe.throw(_("Round is First impression or Battle tested."))
	return phriend_feedback.ask(cstr(issue), round_, phriend_feedback.live_since(cstr(issue)))


@frappe.whitelist(methods=["POST"])
def send_test_event(kind=None):
	"""Debug (phriend.emit, #2012): a sample event of `kind` to the current user's own Phriend.
	For those who may change Phriend Settings, while events are on."""
	settings = _check_allowed()
	frappe.has_permission("Phriend Settings", "write", throw=True)
	if not cint(settings.get("events")):
		frappe.throw(_("Events are switched off in Phriend Settings"), frappe.PermissionError)
	return phriend_events.test_event(cstr(kind))


def _open_report_filters(route, ref_doctype, ref_docname):
	"""Filters for open Phriend reports about one record, a DocType, or a page; None for none.

	The most specific given wins: a record (ref_doctype + ref_docname), else a DocType, else the
	route. None, quietly (no message, no error), when Phriend is not for this user, the user
	can't read Issues, or can't read the record or DocType asked about: the titles of reports
	about a record say something about it (GDPR review of !1162). The cockpits ask on every
	page change.
	"""
	if not is_for_user() or not frappe.has_permission(REPORT_DOCTYPE, "read"):
		return None
	if _settings().target_url:
		# reports from here are Issues on the target system; the ones here would mislead
		return None
	route, ref_doctype, ref_docname = cstr(route), cstr(ref_doctype), cstr(ref_docname)
	filters = {"phriend_type": ["is", "set"], "status": ["not in", CLOSED_STATUSES]}
	if ref_doctype:
		if not _may_read(ref_doctype, ref_docname):
			return None
		filters["phriend_ref_doctype"] = ref_doctype
		if ref_docname:
			filters["phriend_ref_docname"] = ref_docname
	elif route:
		filters["phriend_route"] = route[:140]
	else:
		return None
	return filters


def _may_read(doctype, name=None):
	try:
		return bool(frappe.has_permission(doctype, "read", doc=name or None))
	except Exception:
		# an unknown DocType or record: nothing to say about it
		frappe.clear_last_message()
		return False


@frappe.whitelist(allow_guest=True, methods=["GET"])
def get_web_boot():
	"""Whether the Phriend ball shows on the website pages, and what it needs (#2104).

	The website has no Desk boot: phriend_web.bundle.js asks here, and only for users whose
	`system_user` cookie says Desk user. None for everyone Phriend is not for, Guests included
	(a stale cookie after logout must not raise an error).
	"""
	return web_boot()


@frappe.whitelist(methods=["GET"])
def get_web_translations():
	"""Phriend's words in the user's language, for the website pages (#2104): the table the
	cockpits boot with. Fetched once per language and phamos version; empty when Phriend is not
	for the user."""
	from phamos.www.spa_boot import spa_translations

	if not web_boot():
		return {}
	return spa_translations(frappe.local.lang)


@frappe.whitelist()
def count_open_reports(route=None, ref_doctype=None, ref_docname=None):
	"""How many open Phriend reports there are about this record or page: the badge on the ball
	(#1900). Only Issues the user may read, up to 100."""
	filters = _open_report_filters(route, ref_doctype, ref_docname)
	if not filters:
		return 0
	# names, not a SQL count: Frappe v16 no longer takes "count(name)" as a field
	return len(frappe.get_list(REPORT_DOCTYPE, filters=filters, pluck="name", limit_page_length=REPORT_LIST_CAP))


@frappe.whitelist()
def get_open_reports(route=None, ref_doctype=None, ref_docname=None):
	"""The open Phriend reports about this record or page, newest first, for the first step of
	the report flow: "Already reported here?" (PM, 2026-11-15, #1900).

	Returns {"count": up to 100, "capped": more than that, "reports": the newest 5}. Only Issues
	the user may read; empty when Phriend is not for this user.
	"""
	filters = _open_report_filters(route, ref_doctype, ref_docname)
	if not filters:
		return {"count": 0, "capped": False, "reports": []}
	rows = frappe.get_list(
		REPORT_DOCTYPE,
		filters=filters,
		fields=["name", "subject", "status", "priority", "phriend_type", "phriend_reported_by_name", "creation"],
		order_by="creation desc",
		limit_page_length=REPORT_LIST_CAP + 1,
	)
	return {
		"count": min(len(rows), REPORT_LIST_CAP),
		"capped": len(rows) > REPORT_LIST_CAP,  # "100+"
		"reports": [
			{
				"name": row.name,
				# the subject without the "[Bug] " the report got from its type
				"title": re.sub(r"^\[[^\]]*\]\s*", "", row.subject or "") or row.name,
				"type": row.phriend_type,
				"status": _(row.status),
				"priority": _(row.priority) if row.priority else "",
				"reported_by": row.phriend_reported_by_name or "",
				"when": pretty_date(row.creation),
			}
			for row in rows[:5]
		],
	}


def _built_title(page_title, route, ref_doctype, ref_docname):
	"""The title of a report whose title step was skipped: where it was reported."""
	if cstr(page_title).strip():
		return cstr(page_title).strip()
	if ref_doctype and ref_docname:
		return f"{_(ref_doctype)} {ref_docname}"
	if ref_doctype:
		return _(ref_doctype)
	return cstr(route).strip() or _("a page")


def _full_name(user):
	# the same value the Reporter Name field fetches, so Issue, ToDo and GitLab agree
	return frappe.db.get_value("User", user, "full_name") or user


def _pretty_json(value):
	if not value:
		return None
	try:
		data = json.loads(value) if isinstance(value, str) else value
		return json.dumps(data, indent=2, ensure_ascii=False, default=str)
	except Exception:
		return cstr(value)


def _description(comment, route, page_url, ref_doctype, ref_docname, reporter_name, record_base="", source_system=None):
	parts = []
	if comment:
		parts.append("<p>" + escape_html(comment).replace("\n", "<br>") + "</p>")

	where = []
	if page_url:
		where.append(f'<a href="{escape_html(page_url)}">{escape_html(route or page_url)}</a>')
	if ref_doctype and ref_docname:
		slug = frappe.scrub(ref_doctype).replace("_", "-")
		where.append(
			f"{escape_html(_(ref_doctype))}: "
			f'<a href="{escape_html(record_base)}/app/{slug}/{quote(ref_docname)}">{escape_html(ref_docname)}</a>'
		)
	elif ref_doctype:
		where.append(escape_html(_(ref_doctype)))
	if where:
		parts.append("<p><b>" + _("Page") + ":</b> " + " · ".join(where) + "</p>")

	if source_system:
		reported = _("Reported via Phriend by {0} on {1}").format(escape_html(reporter_name), escape_html(source_system))
	else:
		reported = _("Reported via Phriend by {0}").format(escape_html(reporter_name))
	parts.append(f"<p><small>{reported}</small></p>")
	return "".join(parts)


# What the browser sends (canvas.toDataURL), and how such a file starts.
SCREENSHOT_TYPES = {
	"data:image/png;base64": ("png", b"\x89PNG\r\n\x1a\n"),
	"data:image/jpeg;base64": ("jpg", b"\xff\xd8\xff"),
}


def _decode_screenshot(data_url):
	"""Check a screenshot data URL. Returns ((ext, content), None) or (None, problem).

	Only PNG and JPEG whose bytes really are PNG or JPEG are kept: the file is stored and shown
	on the Issue. An empty canvas gives "data:," (a page of 0 x 0 pixels), which lands here too.
	"""
	header, _sep, encoded = cstr(data_url).partition(",")
	kind = SCREENSHOT_TYPES.get(header)
	problem = None
	if not kind or not encoded:
		problem = _("not a PNG or JPEG image")
	else:
		try:
			content = base64.b64decode(encoded, validate=True)
		except (binascii.Error, ValueError):
			content = None
		if not content or not content.startswith(kind[1]):
			problem = _("not a PNG or JPEG image")
		elif len(content) > MAX_SCREENSHOT_BYTES:
			problem = _("larger than {0} MB").format(MAX_SCREENSHOT_BYTES // (1024 * 1024))
	if problem:
		frappe.log_error(
			title="Phriend: screenshot dropped",
			message=f"{problem}; starts with {cstr(data_url)[:40]!r}, {len(cstr(data_url))} characters",
		)
		return None, problem
	return (kind[0], content), None


def _save_screenshot(docname, ext, content):
	file_doc = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"phriend-{docname}.{ext}",
			"attached_to_doctype": REPORT_DOCTYPE,
			"attached_to_name": docname,
			"attached_to_field": "phriend_screenshot",
			"is_private": 1,
			"content": content,
		}
	)
	file_doc.insert(ignore_permissions=True)
	return file_doc.file_url


# --------------------------------------------------------------------------
# Issue -> GitLab issue
# --------------------------------------------------------------------------


def _gitlab_url_and_token(settings):
	"""Phriend Settings first; empty fields fall back to GitLab Settings (the sync integration)."""
	url = settings.gitlab_url or frappe.db.get_single_value("GitLab Settings", "gitlab_url")
	token = settings.get_password("gitlab_token", raise_exception=False) or get_decrypted_password(
		"GitLab Settings", "GitLab Settings", "access_token", raise_exception=False
	)
	return cstr(url).strip().rstrip("/"), token


def _gitlab(settings=None):
	url, token = _gitlab_url_and_token(settings or _settings())
	if not url:
		frappe.throw(_("Set the GitLab URL in Phriend Settings first"))
	if not token:
		frappe.throw(_("Set a GitLab token in Phriend Settings first"))
	return url, {"PRIVATE-TOKEN": token}


def _project_api(base, project):
	project = cstr(project).strip().strip("/")
	if not project:
		frappe.throw(_("Set the GitLab project in Phriend Settings first"))
	return f"{base}/api/v4/projects/{quote(project, safe='')}"


def _gitlab_username_for(base, headers, user, name=None):
	"""The reporter's GitLab username; None when not found.

	By the "Reported by" name first: only when exactly one active GitLab user has that name.
	Then by email, as ERPNext and GitLab names can differ (only an admin token sees emails).
	"""
	if not user or user in ("Administrator", "Guest"):
		return None

	name = " ".join(cstr(name or frappe.db.get_value("User", user, "full_name")).split())
	if name:
		matches = [
			u.get("username") for u in _gitlab_users(base, headers, name)
			if _plain_name(u.get("name")) == _plain_name(name) and u.get("state") == "active"
		]
		if len(matches) == 1:
			return matches[0]

	email = cstr(frappe.db.get_value("User", user, "email") or user).strip().lower()
	if "@" not in email:
		return None
	for gitlab_user in _gitlab_users(base, headers, email):
		if cstr(gitlab_user.get("email")).strip().lower() == email:
			return gitlab_user.get("username")
	return None


def _plain_name(name):
	return " ".join(cstr(name).lower().split())


def _gitlab_users(base, headers, search):
	try:
		response = requests.get(f"{base}/api/v4/users", headers=headers, params={"search": search}, timeout=TIMEOUT)
		return response.json() if response.ok else []
	except Exception:
		frappe.log_error(frappe.get_traceback(), "Phriend: GitLab user lookup failed")
		return []


def _raise_for_gitlab(response, what, sudo=None):
	if response.ok:
		return
	try:
		detail = response.json()
		detail = detail.get("message") or detail.get("error") or detail
	except Exception:
		detail = response.text[:500]
	# 401 (invalid or expired token) falls through to the generic message, Sudo or not
	if cstr(detail) == "insufficient_scope":
		if sudo:
			frappe.throw(
				_(
					"GitLab {0} failed: the GitLab token is missing the <b>api</b> or <b>sudo</b> scope. "
					"Create a token with both scopes (on an admin account) and add it in Phriend Settings."
				).format(what),
				title=_("GitLab token needs the api and sudo scopes"),
			)
		frappe.throw(
			_(
				"GitLab {0} failed: the GitLab token is missing the <b>api</b> scope. "
				"Create a token with the <b>api</b> scope (Reporter role or higher) and add it in Phriend Settings."
			).format(what),
			title=_("GitLab token needs the api scope"),
		)
	if sudo and response.status_code == 403:
		frappe.throw(
			_(
				"GitLab {0} as <b>{1}</b> failed: the GitLab token must belong to an admin, "
				"and {1} needs access to the project. ({2})"
			).format(what, escape_html(sudo), escape_html(cstr(detail))),
			title=_("GitLab could not act as the reporter"),
		)
	frappe.throw(_("GitLab {0} failed ({1}): {2}").format(what, response.status_code, escape_html(cstr(detail))))


@frappe.whitelist()
def get_gitlab_defaults():
	frappe.has_permission(REPORT_DOCTYPE, "write", throw=True)
	settings = _settings()
	url, token = _gitlab_url_and_token(settings)
	return {
		"gitlab_url": url,
		"gitlab_project": settings.gitlab_project or DEFAULT_GITLAB_PROJECT,
		"gitlab_labels": settings.gitlab_labels,
		"has_token": bool(token),
	}


@frappe.whitelist()
def test_gitlab_connection():
	frappe.only_for("System Manager")
	settings = _settings()
	base, headers = _gitlab(settings)
	response = requests.get(
		_project_api(base, settings.gitlab_project or DEFAULT_GITLAB_PROJECT), headers=headers, timeout=TIMEOUT
	)
	_raise_for_gitlab(response, _("connection test"))
	data = response.json()
	return {"name_with_namespace": data.get("name_with_namespace"), "web_url": data.get("web_url")}


@frappe.whitelist(methods=["POST"])
def create_gitlab_issue(issue, labels=None, title=None):
	"""A GitLab issue from an Issue, linked to it as a GitLab Issue record.

	Any Issue, and as often as needed: one Issue can hold several GitLab issues (PM, 2026-11-17).
	`gitlab_issue_url` keeps the first one.
	"""
	doc = frappe.get_doc(REPORT_DOCTYPE, issue)
	doc.check_permission("write")

	settings = _settings()
	base, headers = _gitlab(settings)
	# internal assistant: always the configured project (phamos/phamos by default), never a user's choice
	api = _project_api(base, settings.gitlab_project or DEFAULT_GITLAB_PROJECT)

	# GitLab shows the token's owner as author unless we act as the reporter (Sudo, admin token only)
	sudo = _gitlab_username_for(base, headers, doc.get("phriend_reported_by") or doc.owner,
		doc.get("phriend_reported_by_name"))
	if sudo:
		headers = {**headers, "Sudo": sudo}

	screenshot_md = (
		_upload_screenshot(api, headers, doc.phriend_screenshot, sudo) if doc.get("phriend_screenshot") else ""
	)

	payload = {
		"title": cstr(title or doc.subject)[:255],
		"description": _issue_markdown(doc, screenshot_md),
		"labels": labels if labels is not None else (settings.gitlab_labels or ""),
	}
	response = requests.post(f"{api}/issues", headers=headers, data=payload, timeout=TIMEOUT)
	_raise_for_gitlab(response, _("issue creation"), sudo)
	created = response.json()
	web_url = created.get("web_url")

	if not doc.get("gitlab_issue_url"):
		doc.db_set("gitlab_issue_url", web_url)
	# GitLab has the issue now: a failed link must not fail the request, or the user clicks
	# again and a second GitLab issue is made (AI review of !1192). The URL and comment stay.
	frappe.db.savepoint("phriend_link_gitlab_issue")
	try:
		record = link_created(doc.name, created)
	except Exception:
		frappe.db.rollback(save_point="phriend_link_gitlab_issue")
		frappe.log_error(title="Phriend: linking the GitLab issue failed", reference_doctype=REPORT_DOCTYPE,
			reference_name=doc.name)
		record = None
	reference = created.get("references", {}).get("full") or web_url
	doc.add_comment(
		"Comment",
		_("GitLab issue created: {0}").format(
			f'<a href="{escape_html(web_url)}" target="_blank">{escape_html(reference)}</a>'
		),
	)
	# tell the reporter's Phriend (#2012)
	phriend_events.gitlab_issue_created(doc, web_url, reference)
	# no record: the GitLab Project is not synced to ERPNext yet, or linking failed (both logged)
	return {"web_url": web_url, "iid": created.get("iid"), "reference": reference, "gitlab_issue": record}


def _upload_screenshot(api, headers, file_url, sudo=None):
	file_doc = frappe.get_doc("File", {"file_url": file_url})
	content = file_doc.get_content()
	if isinstance(content, str):
		content = content.encode()
	mimetype = "image/jpeg" if file_doc.file_name.endswith(".jpg") else "image/png"
	response = requests.post(
		f"{api}/uploads",
		headers=headers,
		files={"file": (file_doc.file_name, content, mimetype)},
		timeout=TIMEOUT,
	)
	_raise_for_gitlab(response, _("screenshot upload"), sudo)
	return response.json().get("markdown", "")


def _issue_markdown(report, screenshot_md):
	if not report.get("phriend_type"):
		return _plain_issue_markdown(report)

	lines = []
	if report.get("phriend_comment"):
		lines += ["## What happened", "", report.phriend_comment, ""]

	lines += ["## Where", ""]
	if report.get("phriend_ref_doctype"):
		where = f"**{report.phriend_ref_doctype}**"
		if report.get("phriend_ref_docname"):
			where += f" `{report.phriend_ref_docname}`"
		lines.append(f"- Document: {where}")
	if report.get("phriend_route"):
		lines.append(f"- Route: `{report.phriend_route}`")
	if report.get("phriend_page_url"):
		lines.append(f"- Page URL: {report.phriend_page_url}")
	lines.append(f"- Type / priority: {report.get('phriend_type') or '-'} / {report.priority or '-'}")
	reporter = report.get("phriend_reported_by_name") or report.get("phriend_reported_by") or report.owner
	lines.append(f"- Reported by: {reporter}")
	lines.append("")

	if screenshot_md:
		lines += ["## Screenshot", "", screenshot_md, ""]

	if report.get("phriend_context"):
		lines += [
			"<details><summary>Captured context</summary>",
			"",
			"```json",
			report.phriend_context,
			"```",
			"",
			"</details>",
			"",
		]

	issue_url = get_url(f"/app/issue/{quote(report.name)}")
	lines.append(f"_Reported via Phriend · ERPNext Issue [{report.name}]({issue_url})_")
	return "\n".join(lines)


def _plain_issue_markdown(issue):
	"""An Issue that did not come from Phriend: its description, then the link back."""
	lines = []
	description = to_markdown(issue.description or "").strip() if issue.get("description") else ""
	if description:
		lines += [description, ""]
	issue_url = get_url(f"/app/issue/{quote(issue.name)}")
	lines.append(f"_From ERPNext Issue [{issue.name}]({issue_url})_")
	return "\n".join(lines)
