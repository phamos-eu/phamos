# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The phamos Issue Assistant (AI Agent on Issue, #1953): first point of contact for new Issues.

Part one (#2111): intake; the model's reading (#2113) is in issue_classify. A new Issue in scope gets a run in the background. The run assigns the
assistant and a Desk-user reporter, decides in code whether the Issue may go to the AI model (the
gate), and posts a brief in the Issue chat. Identifying the sender (#2112) and the model's own work
(#2113) build on this.
"""

import frappe
from frappe import _
from frappe.utils import escape_html

from phamos.ai_agents.context import PASSED, SkillResult

SETTINGS = "Issue Assistant Settings"
AI_ALLOWED_FIELD = "custom_ai_processing_allowed"

# gate reasons, kept on the run (run_flags / analysis) and shown in the brief
SENSITIVE_PAGE = "sensitive_page"
CUSTOMER_ALLOWED = "customer_allowed"
CUSTOMER_NOT_ALLOWED = "customer_not_allowed"
INTERNAL = "internal"
UNKNOWN_SENDER = "unknown_sender"
MANUAL_OVERRIDE = "manual_override"


def on_issue_insert(doc, method=None):
	"""Issue after_insert: queue the assistant's run for a new Issue in scope.

	Never blocks creating the Issue: a failure is logged and the Issue stays as it was.
	"""
	try:
		if doc.flags.skip_issue_assistant:
			return  # opened by a job for internal upkeep, e.g. broken documentation links (#2047)
		settings = frappe.get_cached_doc(SETTINGS)
		if not settings.enabled or not in_scope(doc, settings):
			return
		# only Issues of an Implementation the assistant was switched on for; the others are left alone
		# entirely: no run, no assignment, no brief (#2114)
		if not implementation_switched_on(implementation_of(doc), settings.assistant_user):
			return
		from phamos.ai_agents import runner

		runner.enqueue_run("Issue", doc.name, trigger="Insert")
	except Exception:
		frappe.log_error(title=f"Issue Assistant: could not queue {doc.name}")


def in_scope(doc, settings):
	"""Empty project or type lists mean all projects or types."""
	projects = {row.project for row in settings.scope_projects}
	if projects and doc.project not in projects:
		return False
	types = {row.issue_type for row in settings.scope_issue_types}
	return not types or doc.issue_type in types


def implementation_of(doc):
	"""The Issue's Implementation: its own, else the one Identify finds for sure in code (#2112), for
	example from the e-mail of a stakeholder. None when there is none or it is unclear."""
	if doc.get("custom_implementation"):
		return doc.custom_implementation
	from phamos.ai_agents.agents.issue_identify import STRONG, identify

	found = identify(doc)["implementation"]
	return found["value"] if found["confidence"] == STRONG else None


def implementation_switched_on(implementation, user):
	"""Whether the assistant works on Issues of this Implementation (#2114).

	Switched on = an explicit User Permission of the assistant's user on that Implementation. Checked
	as a record, not with frappe.has_permission: a user without any User Permission may read every
	Implementation, and here no entry has to mean "off".
	"""
	return bool(implementation and user and frappe.db.exists(
		"User Permission", {"user": user, "allow": "Implementation", "for_value": implementation}))


def reporter_user(doc):
	"""The enabled User behind the Issue's reporter, or None."""
	user = doc.get("phriend_reported_by")
	if not user and doc.raised_by:
		user = frappe.db.get_value("User", {"name": doc.raised_by.strip()}, "name") or frappe.db.get_value(
			"User", {"email": doc.raised_by.strip()}, "name"
		)
	if not user or user in ("Guest", "Administrator"):
		return None
	return user if frappe.db.get_value("User", user, "enabled") else None


def logged_in_reporter(doc):
	"""The Desk user who created the Issue while logged in, or None.

	Only the Issue's `owner` counts: Frappe sets it from the session, so a caller cannot choose it.
	A Phriend report made on this system is inserted in the reporter's session, so its owner is the
	reporter. Fields a caller can send (`raised_by`, the From header of an e-mail, and
	`phriend_reported_by`) never make an Issue internal (AI review on !1314). E-mail Issues are
	inserted by the system (owner Administrator), and reports forwarded from another system
	(phriend_source_system) are vouched for by that system, not by us: neither counts.
	"""
	if doc.get("phriend_source_system"):
		return None
	user = doc.owner
	if not user or user in ("Guest", "Administrator"):
		return None
	if not frappe.db.get_value("User", user, "enabled"):
		return None
	return user if is_desk_user(user) else None


def is_desk_user(user):
	return bool(user) and frappe.db.get_value("User", user, "user_type") == "System User"


def customer_of(doc):
	"""The Customer the Issue belongs to: its own, else its Implementation's, else its Project's."""
	if doc.get("customer"):
		return doc.customer
	if doc.get("custom_implementation"):
		customer = frappe.db.get_value("Implementation", doc.custom_implementation, "customer")
		if customer:
			return customer
	if doc.get("project"):
		return frappe.db.get_value("Project", doc.project, "customer")
	return None


def model_allowed(doc, settings=None):
	"""Whether the Issue may go to the AI model, decided in code (#1953 decision 18).

	Returns {"allowed", "reason", "customer", "page"}. Order:
	1. a report from an excluded page (HR, salary, leave) never goes
	2. an Issue of a Customer goes only when that Customer has "AI processing allowed" (signed AVV)
	3. no Customer, reported by a phamos Desk user through a logged-in path: internal, goes
	4. no Customer, any other sender (also a staff address in an e-mail's From): does not go
	"""
	settings = settings or frappe.get_cached_doc(SETTINGS)
	page = doc.get("phriend_ref_doctype")
	excluded = {row.excluded_doctype for row in settings.excluded_doctypes}
	if page and page in excluded:
		return {"allowed": False, "reason": SENSITIVE_PAGE, "customer": None, "page": page}
	customer = customer_of(doc)
	if customer:
		allowed = bool(frappe.db.get_value("Customer", customer, AI_ALLOWED_FIELD))
		return {
			"allowed": allowed,
			"reason": CUSTOMER_ALLOWED if allowed else CUSTOMER_NOT_ALLOWED,
			"customer": customer,
			"page": page,
		}
	if logged_in_reporter(doc):
		return {"allowed": True, "reason": INTERNAL, "customer": None, "page": page}
	return {"allowed": False, "reason": UNKNOWN_SENDER, "customer": None, "page": page}


def assign(doc, assistant_user):
	"""The assistant owns the Issue; a reporter with a Desk login is assigned too. Existing open
	assignments (Phriend's own, a human's) are kept and not repeated. Returns the users added."""
	from frappe.desk.form.assign_to import add as assign_to

	users = [assistant_user]
	reporter = reporter_user(doc)
	if is_desk_user(reporter):
		users.append(reporter)
	added = []
	for user in dict.fromkeys(u for u in users if u):
		if frappe.db.exists(
			"ToDo", {"reference_type": "Issue", "reference_name": doc.name, "allocated_to": user, "status": "Open"}
		):
			continue
		assign_to({"assign_to": [user], "doctype": "Issue", "name": doc.name, "description": doc.subject})
		added.append(user)
	return added


def gate_for(ctx):
	"""The gate for this run: model_allowed, or allowed by a manual override (#2154). Also called again
	by Identify (#2112) after it set the Customer."""
	gate = model_allowed(ctx.doc)
	if ctx.run.get("manual_override") and not gate["allowed"]:
		# started by hand: the user's decision counts, the check's own answer stays on the run
		gate = {**gate, "allowed": True, "reason": MANUAL_OVERRIDE, "checked_reason": gate["reason"],
			"by": ctx.run.triggered_by}
	return gate


def run_check_gate(ctx, skill):
	"""Skill "Check AI gate" (phase Extract): assignment and the gate."""
	assigned = assign(ctx.doc, ctx.agent.user)
	gate = gate_for(ctx)
	ctx.analysis["gate"] = gate
	ctx.analysis["assigned"] = assigned
	ctx.analysis["reporter"] = reporter_user(ctx.doc)
	ctx.flags.append({"code": f"gate_{gate['reason']}", "severity": "info", "message": gate_text(gate)})
	return SkillResult(status=PASSED, message=gate_text(gate), output={"gate": gate, "assigned": assigned})


def run_identify(ctx, skill):
	"""Skill "Identify sender and links" (#2112), in its own module."""
	from phamos.ai_agents.agents import issue_identify

	return issue_identify.run_identify(ctx, skill)


def run_classify(ctx, skill):
	"""Skill "Classify with AI model" (#2113), in its own module."""
	from phamos.ai_agents.agents import issue_classify

	return issue_classify.run_classify(ctx, skill)


def run_sender_mapping(ctx, skill):
	"""An accepted mapping rule (#2225); applied by Identify, this step only reports a match."""
	from phamos.ai_agents.agents import issue_identify

	return issue_identify.run_sender_mapping(ctx, skill)


# steps of the correction rates in the learning view (#2225, #2226)
LEARNING_GROUPS = {"customer": "identify", "contact": "identify", "custom_implementation": "identify",
	"project": "identify", "issue_type": "classify", "priority": "classify", "person": "person"}

SKILLS = {"check_gate": run_check_gate, "identify": run_identify, "classify": run_classify,
	"sender_mapping": run_sender_mapping}


def get_party(doc):
	customer = customer_of(doc)
	return ("Customer", customer) if customer else None


def gate_text(gate):
	if gate["reason"] == MANUAL_OVERRIDE:
		checked = gate_text({**gate, "reason": gate["checked_reason"]})
		return _("AI model may be used: manual override. Without it: {0}").format(checked)
	if gate["reason"] == SENSITIVE_PAGE:
		return _("AI model not used: reported from a sensitive page ({0}).").format(_(gate["page"]))
	if gate["reason"] == CUSTOMER_NOT_ALLOWED:
		return _("AI model not used: AI processing is not allowed for customer {0}.").format(gate["customer"])
	if gate["reason"] == UNKNOWN_SENDER:
		return _("AI model not used: the sender is not known as a customer or a phamos user.")
	if gate["reason"] == CUSTOMER_ALLOWED:
		return _("AI model may be used: customer {0} allows AI processing.").format(gate["customer"])
	return _("AI model may be used: internal Issue.")


def source_text(doc):
	if doc.get("phriend_source_system"):
		return _("Phriend report forwarded from {0}").format(doc.phriend_source_system)
	if doc.get("phriend_type"):
		return _("Phriend report")
	if doc.get("via_customer_portal"):
		return _("Customer portal")  # also has raised_by: the portal user's address (#2231)
	if doc.raised_by:
		return _("E-mail")
	return _("Created in ERPNext")


def sender_text(doc, reporter):
	name = doc.get("phriend_reported_by_name") or (frappe.utils.get_fullname(reporter) if reporter else "")
	email = doc.raised_by or ""
	# not "<…>": Frappe 16 takes that for an HTML tag and removes it from the saved text
	label = " ".join(p for p in (name, f"({email})" if email and email != name else "") if p)
	return label or _("Unknown")


def brief_lines(ctx):
	# No gate result means the check failed: say so instead of deciding again here (fail closed).
	gate = ctx.analysis.get("gate")
	reporter = ctx.analysis.get("reporter")
	lines = [
		_("First look at {0}").format(ctx.doc.name),
		_("Sender: {0}").format(sender_text(ctx.doc, reporter)),
		_("Source: {0}").format(source_text(ctx.doc)),
		gate_text(gate) if gate else _("AI model not used: the check could not run."),
	]
	from phamos.ai_agents.agents import issue_classify, issue_identify

	lines.extend(issue_identify.brief_lines(ctx))
	lines.extend(issue_classify.brief_lines(ctx))
	if ctx.run.trigger == "Manual":
		by = frappe.utils.get_fullname(ctx.run.triggered_by)
		lines.append(_("Started by hand by {0} (manual override).").format(by) if ctx.run.get("manual_override")
			else _("Started by hand by {0}.").format(by))
	return lines


def invitation_text():
	# where to talk to the assistant: it answers only there (#2228 decisions 1 and 2). Only in the chat brief,
	# not on the run: anyone can reply in a thread under the brief, opened or not, and replies_to_bot answers
	return _("Reply in this thread or @mention me to ask me something.")


# --- who reads the brief first, and in which language (#2231) --------------------------------


def _usable(user):
	"""An enabled staff user with a Raven account: only they can read the chat."""
	from phamos.api.issue_chat import _raven_user

	return bool(user) and bool(frappe.db.get_value("User", {"name": user, "enabled": 1, "user_type": "System User"})) \
		and bool(_raven_user(user))


def account_manager(doc, usable=True):
	"""The Implementation's account manager; with `usable`, only when they can read the chat."""
	impl = doc.get("custom_implementation") or implementation_of(doc)
	user = frappe.db.get_value("Implementation", impl, "account_manager") if impl else None
	return user if not usable or _usable(user) else None


def first_reader(ctx):
	"""The person who joins the chat to read the brief: the suggested person, else the Implementation's
	account manager, else nobody (#2228 decision 3)."""
	person = ((ctx.analysis.get("classify") or {}).get("person") or {}).get("user")
	if _usable(person) and person != ctx.agent.user:
		return person
	return account_manager(ctx.doc)


def user_language(user):
	"""A user's language, else the site's (#2228 decision 4)."""
	return (user and frappe.db.get_value("User", user, "language")) or \
		frappe.db.get_single_value("System Settings", "language") or "de"


def prepare(ctx):
	"""Before the skills: write in the language of the likely first reader. The suggested person is only
	known after Classify, so the run starts with the account manager's (or the site's) language; the brief's
	fixed lines follow the actual first reader in `finalize`."""
	# their language even without a Raven account: the run's lines are written for them as well
	frappe.local.lang = user_language(account_manager(ctx.doc, usable=False))


def finalize(ctx):
	"""Keep the brief on the run and post it in the Issue chat (when the record chat is on). The first
	reader joins the chat first and the assistant opens the thread under the brief (#2231)."""
	reader = first_reader(ctx)
	if reader:
		frappe.local.lang = user_language(reader)
	lines = brief_lines(ctx)
	ctx.summary = "\n".join(lines)
	if not ctx.agent.raven_bot:
		return
	lines.append(invitation_text())
	html = f"<p><strong>{escape_html(lines[0])}</strong></p><ul>" + "".join(
		f"<li>{escape_html(line)}</li>" for line in lines[1:]
	) + "</ul>"
	frappe.db.savepoint("issue_assistant_brief")
	try:
		from phamos.api.issue_chat import post_bot_message

		brief = post_bot_message(ctx.doc, ctx.agent.raven_bot, html, members=[reader] if reader else ())
	except Exception:
		# the brief stays on the run; a broken chat must not fail the assistant's work
		frappe.db.rollback(save_point="issue_assistant_brief")
		frappe.log_error(title=f"Issue Assistant: could not post the brief on {ctx.doc.name}")
		ctx.flags.append({"code": "brief_not_posted", "severity": "warn",
			"message": _("The brief could not be posted in the Issue chat.")})
		return
	if brief and reader:
		frappe.db.savepoint("issue_assistant_thread")
		try:
			open_thread(brief, ctx.agent.raven_bot, reader)
		except Exception:
			# the brief stays; people can still open the thread themselves
			frappe.db.rollback(save_point="issue_assistant_thread")
			frappe.log_error(title=f"Issue Assistant: could not open the thread under the brief on {ctx.doc.name}")
	if brief:
		frappe.db.savepoint("issue_assistant_polls")
		try:
			from phamos.ai_agents.agents.issue_polls import post_polls

			post_polls(ctx)  # the brief's open questions to click on (#2232)
		except Exception:
			frappe.db.rollback(save_point="issue_assistant_polls")
			ctx.analysis.pop("polls", None)
			frappe.log_error(title=f"Issue Assistant: could not post the polls on {ctx.doc.name}")


def open_thread(brief, bot_name, reader):
	"""The thread under the brief with a first reply, so Raven shows "1 reply" (#2228 decision 2). Created in
	the reader's session: Raven makes the creator the thread's first member and adds the brief's sender."""
	from raven.api.threads import create_thread

	if not frappe.db.exists("Raven Channel", {"name": brief, "is_thread": 1}):
		assistant = frappe.session.user
		frappe.set_user(reader)
		try:
			create_thread(brief)
		finally:
			frappe.set_user(assistant)
	from phamos.api.issue_chat import send_as_bot

	return send_as_bot(bot_name, brief, f"<p>{escape_html(_('Ask me here.'))}</p>")


# Manual start (testing the assistant): a Desk button on Issue opens a dialog that shows each
# check of the automatic start and of the AI gate, with what would have to be set for it to pass.
# The user may always start a run; a run started past a failing check is a manual override and is
# marked so on the AI Agent Run (manual_override, override_reasons) and in the brief.


def _check(key, group, label, ok, current, needed):
	return {"key": key, "group": group, "label": label, "ok": bool(ok), "current": current or "", "needed": needed}


def manual_checks(doc):
	"""Every condition the automatic start and the AI gate look at, passed or not."""
	settings = frappe.get_cached_doc(SETTINGS)
	from phamos.ai_agents import runner

	agent = runner.get_agent("Issue", include_disabled=True)
	auto, model = _("Automatic start"), _("AI model")
	checks = [
		_check("settings_enabled", auto, _("Issue Assistant switched on"), settings.enabled,
			_("On") if settings.enabled else _("Off"), _("Issue Assistant Settings: tick Enabled")),
		_check("agent_enabled", auto, _("AI Agent for Issues enabled"), agent and agent.enabled,
			(agent.name if agent else _("none")) + (" " + (_("enabled") if agent.enabled else _("disabled")) if agent else ""),
			_("AI Agent {0}: tick Enabled").format(agent.name) if agent else _("Run bench migrate to create the AI Agent")),
	]
	projects = [row.project for row in settings.scope_projects]
	if projects:
		checks.append(_check("project_scope", auto, _("Project in scope"), doc.project in projects,
			doc.project or _("empty"), _("Project on the Issue: one of {0}").format(", ".join(projects))))
	types = [row.issue_type for row in settings.scope_issue_types]
	if types:
		checks.append(_check("issue_type_scope", auto, _("Issue Type in scope"), doc.issue_type in types,
			doc.issue_type or _("empty"), _("Issue Type on the Issue: one of {0}").format(", ".join(types))))

	implementation = implementation_of(doc)
	checks.append(_check("implementation_on", auto, _("Implementation switched on for the assistant"),
		implementation_switched_on(implementation, settings.assistant_user),
		implementation or _("no Implementation found"),
		_("User Permission of {0} on Implementation {1}").format(settings.assistant_user, implementation)
		if implementation else _("An Implementation on the Issue that the assistant is switched on for")))

	bot = agent.raven_bot if agent else None
	checks.append(_check("raven_bot", _("Issue chat"), _("Raven Bot linked on the AI Agent"),
		bool(bot and frappe.db.exists("Raven Bot", bot)), bot or _("none"),
		_("Create a Raven Bot in Raven and link it on AI Agent {0} (field Raven Bot); without it the brief "
			"stays on the run and nobody can talk to the assistant in the chat").format(agent.name if agent else "")))

	page = doc.get("phriend_ref_doctype")
	excluded = [row.excluded_doctype for row in settings.excluded_doctypes]
	checks.append(_check("sensitive_page", model, _("Not reported from a sensitive page"),
		not (page and page in excluded), _(page) if page else _("no page"),
		_("A report from a page other than {0}").format(", ".join(_(d) for d in excluded)) if excluded else ""))
	customer = customer_of(doc)
	if customer:
		allowed = bool(frappe.db.get_value("Customer", customer, AI_ALLOWED_FIELD))
		label = _(frappe.get_meta("Customer").get_label(AI_ALLOWED_FIELD))
		checks.append(_check("customer_ai_allowed", model, _("Customer allows AI processing"), allowed,
			_("{0}: {1}").format(customer, _("Yes") if allowed else _("No")),
			_("Customer {0}: tick {1} (signed AVV)").format(customer, label)))
	else:
		reporter = logged_in_reporter(doc)
		checks.append(_check("internal", model, _("Internal Issue or known customer"), reporter,
			reporter or _("no Customer, created by {0}").format(doc.owner),
			_("A Customer on the Issue (directly, via Implementation or Project) with AI processing "
				"allowed, or the Issue created by a phamos Desk user while logged in")))
	return checks


@frappe.whitelist()
def get_manual_run_info(issue):
	"""What the dialog shows before a manual start."""
	doc = frappe.get_doc("Issue", issue)
	doc.check_permission("read")
	checks = manual_checks(doc)
	from phamos.ai_agents import runner

	run = runner.latest_run("Issue", doc.name)
	return {
		"checks": checks,
		"would_start": all(c["ok"] for c in checks if c["key"] in AUTO_KEYS),
		"model_allowed": model_allowed(doc)["allowed"],
		"latest_run": frappe.db.get_value(runner.RUN_DOCTYPE, run,
			["name", "status", "trigger", "manual_override", "creation"], as_dict=True) if run else None,
	}


@frappe.whitelist()
def get_run_result(run):
	"""Status and brief of an assistant run on an Issue, for the dialog after a manual start.
	Readable by whoever may read the Issue."""
	from phamos.ai_agents import runner

	row = frappe.db.get_value(runner.RUN_DOCTYPE, run,
		["name", "reference_doctype", "reference_name", "status", "summary", "error", "manual_override",
			"analysis", "trigger"], as_dict=True)
	if not row or row.reference_doctype != "Issue":
		frappe.throw(_("AI Agent Run {0} not found.").format(run), frappe.DoesNotExistError)
	frappe.get_doc("Issue", row.reference_name).check_permission("read")
	if row.pop("trigger") == runner.EXTERNAL_TRIGGER and not is_desk_user(frappe.session.user):
		row["summary"] = ""  # a logged action is for staff only, as in get_assistant_status (#2317)
	analysis = frappe.parse_json(row.pop("analysis") or "{}") or {}
	row["assigned"] = analysis.get("assigned") or []
	return row


@frappe.whitelist()
def get_assistant_status(issue):
	"""The assistant's latest own run on an Issue, for the line on the Issue form (#2278): status and times,
	a short reason when it failed (staff only). For whoever may read the Issue; the runs themselves stay System Manager
	only. None when it never ran. Chat answers don't count; actions AI users logged (External, #2317) do."""
	from phamos.ai_agents import runner

	frappe.get_doc("Issue", issue).check_permission("read")
	# no agent filter: runner.get_agent gives one agent per doctype, so every run on an Issue is the assistant's
	# (as in runner.latest_run); a renamed or replaced agent's runs still count
	fields = ["name", "status", "trigger", "summary", "creation", "started_at", "finished_at", "error", "owner",
		"triggered_by"]
	row = frappe.db.get_value(runner.RUN_DOCTYPE, {"reference_doctype": "Issue", "reference_name": issue,
		"trigger": ("!=", "Chat")}, fields, as_dict=True, order_by="creation desc")
	if not row:
		return None
	if row.trigger == runner.EXTERNAL_TRIGGER:
		# a logged action doesn't hide the agent's own run while it waits, works or has failed (AI review on !1478)
		own = frappe.db.get_value(runner.RUN_DOCTYPE, {"reference_doctype": "Issue", "reference_name": issue,
			"trigger": ("not in", ("Chat", runner.EXTERNAL_TRIGGER))}, fields, as_dict=True, order_by="creation desc")
		if own and own.status in ("Queued", "Running", "Failed"):
			row = own
	staff = is_desk_user(frappe.session.user)
	logged = row.trigger == runner.EXTERNAL_TRIGGER and staff
	return {"run": row.name, "status": row.status, "queued_at": str(row.creation or ""),
		"started_at": str(row.started_at or ""), "finished_at": str(row.finished_at or ""),
		"trigger": row.trigger,
		# what an AI user logged it did (#2317); staff only, like the reason below
		"action": (row.summary or "")[:200] if logged else "",
		# whom it named as asking: nobody checked that, so colleagues see the claim and can object
		"asked_by": frappe.utils.get_fullname(row.triggered_by) if logged and row.triggered_by != row.owner else "",
		# the reason only for staff: portal users could call this too, and errors may name internals
		"error": (row.error or "")[:200] if row.status == "Failed" and staff else ""}


AUTO_KEYS = ("settings_enabled", "agent_enabled", "project_scope", "issue_type_scope", "implementation_on")


@frappe.whitelist(methods=["POST"])
def start_manual_run(issue):
	"""Start the assistant on an Issue by hand, whatever the checks say; failing checks are
	recorded as the override's reasons."""
	doc = frappe.get_doc("Issue", issue)
	doc.check_permission("write")
	reasons = [f"{c['label']}: {c['current']}" for c in manual_checks(doc) if not c["ok"]]
	from phamos.ai_agents import runner

	result = runner.enqueue_run("Issue", doc.name, trigger="Manual", override_reasons=reasons)
	result["manual_override"] = bool(reasons)
	return result
