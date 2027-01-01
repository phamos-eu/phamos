# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The follow-up engine (#1787): starts, sends, reminds, stops and closes the chain of question sets.

- **Start** only with the prospect's yes on this configuration's own summary page (double opt-in, #2247;
  `followups_confirmed_on`, set by `submit.confirm_followups`, which calls `on_consent`). A Lead's yes for an
  earlier configuration does not start a later one: anyone can type an address (PM, 2026-12-02). Only
  configurations of origin Visitor and status Sent; never without a Lead (a Customer's e-mail) or while
  follow-ups are off.
- **Kick-off** first: the prospect picks the first set. After every completed set the remaining ones are offered;
  without a choice the next of the recommended order follows after `next_set_days` working days.
- **Mails** are Communications on the Opportunity (else the Lead), from the sales contact, worded in the Email
  Templates of Configurator Settings. Before every mail the stop rules run.
- **Needs attention** is a ToDo on the Lead for the sales contact.
"""

import json
from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.translate import print_language
from frappe.utils import add_days, cint, flt, format_date, get_datetime, get_formatted_email, get_url, now_datetime

from phamos.configurator import calendar
from phamos.configurator.followups import (
	KICKOFF,
	REFERENCE_SET,
	answer_key,
	clean_answers,
	get_set,
	minutes_of,
	offered,
	ordered_keys,
	part_title,
	question_count,
	part_count,
	question_sets,
	questions_of_part,
	register_options,
	CONFIGURATION,
	CONFIGURATION_FIELDS,
	default_value,
	render_question,
	write_to_fields,
	with_options,
)
from phamos.configurator.setup import CONSENT_FIELD, CONSENT_ON_FIELD
from phamos.configurator.tokens import make_token, verify_token

DOCTYPE = "Configurator Follow-up"
WAITING = ("Sent", "Opened", "Started")
OPEN = ("Planned", *WAITING, "Paused")
CLOSED = ("Skipped", "Expired", "Opted out")
# Opportunity.sales_stage moves forward only, in this order (ERPNext's standard Sales Stages).
SALES_STAGES = ["Prospecting", "Qualification", "Needs Analysis", "Value Proposition",
	"Identifying Decision Makers", "Perception Analysis", "Proposal/Price Quote", "Negotiation/Review"]
TEMPLATE_KINDS = ("invite", "reminder", "thanks")


def settings():
	return frappe.get_single("Configurator Settings")


def enabled():
	return bool(cint(frappe.db.get_single_value("Configurator Settings", "followups_enabled")))


# A reference matches with the prospect's industry (+3) or at least two modules in common (+1 each) (#1792).
INDUSTRY_SCORE = 3
MIN_REFERENCE_SCORE = 2


def find_reference(configuration):
	"""The published customer reference (Implementation Web Profile) closest to the configuration, or None below
	MIN_REFERENCE_SCORE. The industry is the Lead's (step 1 doesn't ask it); ties go by sort order, then name."""
	config = _config(configuration)
	industry = frappe.db.get_value("Lead", config.lead, "industry") if config.lead else None
	modules = {row.module for row in config.modules if row.module}
	profiles = frappe.get_all("Implementation Web Profile", filters={"published": 1,
		"implementation_status": ["!=", "Cancelled"]}, fields=["name", "industry", "sort_order"])
	if not profiles:
		return None
	# A reference lists Module Web Profiles; each belongs to an Implementation Module, as the configuration's do.
	module_of = dict(frappe.get_all("Module Web Profile", fields=["name", "module"], as_list=True))
	shown = {}
	for row in frappe.get_all("Web Profile Module", filters={"parenttype": "Implementation Web Profile",
			"parent": ["in", [p.name for p in profiles]]}, fields=["parent", "module"]):
		shown.setdefault(row.parent, set()).add(module_of.get(row.module) or row.module)
	best = None
	for profile in profiles:
		score = (INDUSTRY_SCORE if industry and profile.industry == industry else 0) + len(
			modules & shown.get(profile.name, set()))
		key = (-score, cint(profile.sort_order), profile.name)
		if score >= MIN_REFERENCE_SCORE and (best is None or key < best[0]):
			best = (key, profile.name)
	return best[1] if best else None


def reference_card(name, lang):
	"""What the page shows of the reference: {name, title, subtitle, url, industry, modules: [(module, label)]}."""
	from phamos.web_profile.sections import get_items

	item = next((one for one in get_items("implementations", lang) if one["name"] == name), None)
	if not item:
		return None
	module_of = dict(frappe.get_all("Module Web Profile", fields=["name", "module"], as_list=True))
	titles = _titles()
	modules = []
	for row in frappe.get_all("Web Profile Module", filters={"parenttype": "Implementation Web Profile", "parent": name},
			fields=["module"], order_by="idx asc"):
		module = module_of.get(row.module) or row.module
		modules.append((module, _(titles.get(module) or module)))
	industry = next(iter((item["labels"].get("industry") or {}).values()), "")
	return {"name": name, "title": item["title"], "subtitle": item["subtitle"], "url": item["url"],
		"industry": industry, "modules": modules}


# --- start and stop ------------------------------------------------------------------------------------------


def has_consent(lead):
	return bool(lead) and frappe.db.has_column("Lead", CONSENT_FIELD) and bool(
		cint(frappe.db.get_value("Lead", lead, CONSENT_FIELD)))


def on_consent(lead, configuration):
	"""The prospect's yes from the summary page of `configuration`: its chain starts, not another one of the Lead
	(anyone can type an address, so the yes counts for the configuration it was given on)."""
	if frappe.db.get_value("Implementation Configuration", configuration, "lead") != lead:
		return None
	return start_chain(configuration)


def on_configuration_update(doc, method=None):
	"""doc_events: a configuration set to Sent may start its chain; Won, Lost or Cancelled end it."""
	if not doc.has_value_changed("status"):
		return
	if doc.status == "Sent":
		start_chain(doc)
	elif doc.status == "Won":
		close_open_rows(doc.name, "Skipped", "won")
	elif doc.status in ("Lost", "Cancelled"):
		close_open_rows(doc.name, "Expired")


def start_chain(configuration):
	"""Plan the kick-off of `configuration` if every condition holds; returns the row's name or None."""
	config = _config(configuration)
	if not (enabled() and config.origin == "Visitor" and config.status == "Sent" and config.lead
			and config.contact_email):
		return None
	confirmed_on = frappe.db.get_value("Implementation Configuration", config.name, "followups_confirmed_on")
	if not confirmed_on or not has_consent(config.lead) or not question_sets() or is_superseded(config.name):
		return None
	# Lock the configuration: two confirmations at once must not plan two kick-offs.
	frappe.db.get_value("Implementation Configuration", config.name, "name", for_update=True)
	if frappe.db.exists(DOCTYPE, {"configuration": config.name, "status": ["in", (*OPEN, "Completed")]}):
		return None
	_supersede(config)
	s = settings()
	base = max(get_datetime(confirmed_on), get_datetime(config.submitted_on or now_datetime()))
	row = _new_row(config, KICKOFF, sequence=1, part=1, parts=1,
		scheduled_on=calendar.add_working_days(base, s.first_followup_days or 0, calendar.company_holidays(s.company)))
	if frappe.db.get_value("Lead", config.lead, "qualification_status") in (None, "", "Unqualified"):
		frappe.db.set_value("Lead", config.lead, "qualification_status", "In Process")
	return row.name


def _supersede(config):
	"""Open rows of an older configuration of the same address make way for the new chain."""
	if not config.contact_email:
		return
	for name in frappe.get_all(DOCTYPE, filters={"contact_email": config.contact_email, "status": ["in", OPEN],
			"configuration": ["!=", config.name]}, pluck="name"):
		_close(frappe.get_doc(DOCTYPE, name), "Skipped", "superseded")


def is_superseded(configuration):
	"""A newer configuration of the same address took over: this one's links and chain stay closed."""
	return bool(frappe.db.exists(DOCTYPE, {"configuration": configuration, "skip_reason": "superseded"}))


def close_open_rows(configuration, status, reason=None):
	for name in frappe.get_all(DOCTYPE, filters={"configuration": configuration, "status": ["in", OPEN]},
			pluck="name"):
		_close(frappe.get_doc(DOCTYPE, name), status, reason)


def _close(row, status, reason=None):
	row.status = status
	row.skip_reason = reason
	row.scheduled_on = None
	_close_todo(row)
	row.save(ignore_permissions=True)


def _new_row(config, set_key, sequence, part, parts, scheduled_on=None):
	definition = get_set(set_key)
	return frappe.get_doc({"doctype": DOCTYPE, "configuration": config.name, "question_set": set_key,
		"set_version": cint(definition.get("version")) or 1, "sequence": sequence, "part": part, "part_count": parts,
		"status": "Planned", "scheduled_on": scheduled_on}).insert(ignore_permissions=True)


def _config(configuration):
	if isinstance(configuration, str):
		return frappe.get_doc("Implementation Configuration", configuration)
	return configuration


# --- stop rules ----------------------------------------------------------------------------------------------


def is_opted_out(config):
	if config.lead and cint(frappe.db.get_value("Lead", config.lead, "unsubscribed")):
		return True
	email = config.contact_email
	if not email:
		return False
	references = [("Lead", config.lead), ("Opportunity", config.opportunity)]
	if frappe.db.exists("Email Unsubscribe", {"email": email, "global_unsubscribe": 1}):
		return True
	return any(name and frappe.db.exists("Email Unsubscribe", {"email": email, "reference_doctype": doctype,
		"reference_name": name}) for doctype, name in references)


def _stopped(row, config):
	"""Close `row` when a stop rule applies; True if it did."""
	if config.status == "Won":
		_close(row, "Skipped", "won")
	elif is_superseded(config.name):
		_close(row, "Skipped", "superseded")
	elif config.status in ("Lost", "Cancelled") or (
			config.opportunity and frappe.db.get_value("Opportunity", config.opportunity, "status") == "Lost"):
		_close(row, "Expired")
	elif is_opted_out(config):
		_opt_out_rows(config.contact_email, config.name)
	elif not has_consent(config.lead):
		_close(row, "Expired", "no_consent")
	else:
		return False
	return True


# --- sending -------------------------------------------------------------------------------------------------


def page_url(config, row_name, token, action=None):
	from phamos.hooks import CONFIGURATOR_ROUTES

	lang = "en" if config.language == "en" else "de"
	query = {"followup": row_name, "token": token, **({"action": action} if action else {})}
	return get_url(f"/{CONFIGURATOR_ROUTES[lang]}?{urlencode(query)}")


def link_for(row, config):
	token = make_token(row.name, "followup", cint(settings().token_valid_days) or 60)
	return page_url(config, row.name, token)


def _template(kind, lang):
	from phamos.configurator.setup import DEFAULT_TEMPLATES

	name = frappe.db.get_single_value("Configurator Settings", f"{kind}_template_{lang}") or DEFAULT_TEMPLATES[kind][lang]
	return frappe.get_doc("Email Template", name)


def _sender(config):
	if config.sales_contact and frappe.db.get_value("User", config.sales_contact, "enabled"):
		return get_formatted_email(config.sales_contact)
	return frappe.db.get_value("Email Account", {"default_outgoing": 1, "enable_outgoing": 1}, "email_id")


def send_mail(row, config, kind):
	"""Send the invite, reminder or thank-you of `row` as a Communication; returns its name."""
	from frappe.core.doctype.communication.email import _make

	lang = "en" if row.language == "en" else "de"
	definition = get_set(row.question_set)
	s = settings()
	holidays = calendar.company_holidays(s.company)
	back_on = calendar.contact_back_on(config.sales_contact, None, holidays) if config.sales_contact else None
	token = make_token(row.name, "followup", cint(s.token_valid_days) or 60)
	several = row.part_count > 1
	count = question_count(definition, config, row.part)
	with print_language(lang):
		context = {
			"doc": row,
			"configuration": config,
			"set_title": str(definition.get("title") or row.question_set),
			"minutes": minutes_of(definition, config, row.part),
			# for the subject: the part's name when the set has several parts, else the set's title
			"topic": (part_title(definition, config, row.part, _titles()) if several else None)
				or str(definition.get("title") or row.question_set),
			"questions": _("{0} short questions").format(count) if several and count > 1 else _("a few questions"),
			"part_label": _("part {0} of {1}").format(row.part, row.part_count) if several else "",
			"part": row.part,
			"part_count": row.part_count,
			"link": page_url(config, row.name, token),
			"pause_link": page_url(config, row.name, token, "pause"),
			"opt_out_link": page_url(config, row.name, token, "opt_out"),
			"contact": (config.contact_name or "").split(" ")[0],
			"sales_contact": frappe.db.get_value("User", config.sales_contact, "full_name") if config.sales_contact else "",
			"contact_back_on": format_date(back_on) if back_on else None,
			"purpose": _("for your project plan") if config.status == "Quoted" else _("for your quotation"),
		}
		template = _template(kind, lang)
		subject = frappe.render_template(template.subject or "", context)
		content = frappe.render_template(template.response_html or template.response or "", context)
	reference = ("Opportunity", config.opportunity) if config.opportunity else ("Lead", config.lead)
	communication = _make(doctype=reference[0], name=reference[1], subject=subject, content=content,
		sender=_sender(config), recipients=config.contact_email, communication_medium="Email", send_email=True,
		email_template=template.name)
	return communication["name"]


def send_invite(row, now=None):
	"""Send `row` (Planned, or Paused by the prospect) now, if no stop rule applies. Returns True when sent."""
	config = _config(row.configuration)
	if _stopped(row, config) or cint(config.followups_paused):
		return False
	if row.question_set == REFERENCE_SET and not _has_reference(row, config):
		return False
	row.communication = send_mail(row, config, "invite")
	row.status = "Sent"
	row.sent_on = now or now_datetime()
	row.scheduled_on = None
	# A set back from a pause starts its reminders afresh.
	row.reminder_count = 0
	row.last_reminder_on = None
	row.save(ignore_permissions=True)
	return True


def _has_reference(row, config):
	"""The reading set needs a published, not Cancelled reference, the same rule as the picker's: the one on the row
	(Sales may have set it by hand), else the picker's. None, e.g. unpublished meanwhile: Skipped
	no_matching_reference, a ToDo for Sales, and the next set."""
	if row.reference:
		published, status = frappe.db.get_value("Implementation Web Profile", row.reference,
			["published", "implementation_status"]) or (0, None)
		if published and status != "Cancelled":
			return True
	row.reference = find_reference(config)
	if row.reference:
		return True
	_close(row, "Skipped", "no_matching_reference")
	_assign(row, config, _("No matching customer reference for the follow-up questions; pick one by hand on {0}.").format(
		row.name))
	row.save(ignore_permissions=True)
	remaining = remaining_sets(config)
	if remaining:
		schedule_set(config, remaining[0], now=False)
	return False


def send_due_followups():
	"""Daily: send what is due, remind once, then pause and tell the sales contact."""
	if not enabled():
		return
	now = now_datetime()
	if not calendar.is_working_day(now, calendar.company_holidays(settings().company)):
		return  # the cron runs Monday to Friday; this also skips the Company's holidays
	due = frappe.get_all(DOCTYPE, filters={"status": ["in", ("Planned", "Paused")], "scheduled_on": ["<=", now]},
		pluck="name", order_by="scheduled_on asc")
	waiting = frappe.get_all(DOCTYPE, filters={"status": ["in", WAITING]}, pluck="name")
	for name, action in [*((n, send_invite) for n in due), *((n, _remind) for n in waiting)]:
		frappe.db.savepoint("followup_row")
		try:
			action(frappe.get_doc(DOCTYPE, name))
			frappe.db.commit()  # nosemgrep: one row's error must not undo the mails already queued
		except Exception:
			# Undo this row only: the rows before it are committed, and a caller's own transaction stays intact.
			frappe.db.rollback(save_point="followup_row")
			frappe.log_error(title="Configurator follow-up failed", reference_doctype=DOCTYPE, reference_name=name)


def _remind(row):
	s = settings()
	holidays = calendar.company_holidays(s.company)
	since = row.last_reminder_on or row.sent_on
	if not since or calendar.add_working_days(since, s.reminder_days or 0, holidays) > now_datetime():
		return
	config = _config(row.configuration)
	if _stopped(row, config) or cint(config.followups_paused):
		return
	if config.sales_contact and calendar.contact_back_on(config.sales_contact, None, holidays):
		return  # held until the sales contact is back
	if cint(row.reminder_count) < cint(s.max_reminders):
		send_mail(row, config, "reminder")
		row.reminder_count = cint(row.reminder_count) + 1
		row.last_reminder_on = now_datetime()
	else:
		row.status = "Paused"
		row.scheduled_on = None
		_assign(row, config, _("Follow-up questions stalled after the reminder: {0}").format(row.question_set))
	row.save(ignore_permissions=True)


# --- ToDos and the Opportunity -------------------------------------------------------------------------------


def _assign(row, config, description):
	"""A ToDo on the Lead for the sales contact, linked on the row. Its own ToDo, even when the sales contact
	already has another one on the Lead: closing it must not close someone else's."""
	if not (config.sales_contact and config.lead):
		return
	_close_todo(row)
	todo = frappe.get_doc({"doctype": "ToDo", "allocated_to": config.sales_contact, "reference_type": "Lead",
		"reference_name": config.lead, "description": description, "status": "Open", "priority": "Medium",
		"assigned_by": "Administrator"}).insert(ignore_permissions=True)
	row.todo = todo.name


def _close_todo(row):
	if row.todo and frappe.db.get_value("ToDo", row.todo, "status") == "Open":
		todo = frappe.get_doc("ToDo", row.todo)
		todo.status = "Closed"
		todo.save(ignore_permissions=True)
	row.todo = None


def _advance_sales_stage(config, stage):
	if not config.opportunity:
		return
	current = frappe.db.get_value("Opportunity", config.opportunity, "sales_stage")
	rank = {name: index for index, name in enumerate(SALES_STAGES)}
	if current not in rank or rank[current] < rank[stage]:
		if frappe.db.exists("Sales Stage", stage):
			frappe.db.set_value("Opportunity", config.opportunity, "sales_stage", stage)


# --- the page ------------------------------------------------------------------------------------------------


def row_for(name, token, open_only=False, allow_closed=False):
	"""The row behind a link, or DoesNotExistError: wrong or expired token, closed row, cancelled configuration.

	`allow_closed`: only the token counts, for the opt-out. An unsubscribe link must work as long as its token is
	valid, also in an older mail whose row was superseded, expired or skipped since."""
	if not (isinstance(name, str) and isinstance(token, str) and verify_token(name, "followup", token)):
		raise frappe.DoesNotExistError
	if not frappe.db.exists(DOCTYPE, name):
		raise frappe.DoesNotExistError
	# Lock the row: a double click or the scheduler at the same moment must wait, not act twice.
	frappe.db.get_value(DOCTYPE, name, "name", for_update=True)
	row = frappe.get_doc(DOCTYPE, name)
	config = _config(row.configuration)
	if allow_closed:
		return row, config
	if row.status in CLOSED or config.status == "Cancelled" or is_superseded(config.name):
		raise frappe.DoesNotExistError
	if open_only and row.status == "Completed":
		frappe.throw(_("These questions are already answered. Thank you."))
	return row, config


def sections(row, config, all_options=False):
	"""The sections of the row's part, the kick-off's choices, the reference card and option sources filled in.

	all_options: the options of options_from questions as saving needs them (every value an answer may hold), not
	only those a page opened now shows (#2341)."""
	definition = get_set(row.question_set)
	if row.question_set == KICKOFF:
		definition = dict(definition)
		questions = []
		for question in definition["questions"]:
			if question["key"] == "first_set":
				question = {**question, "options": [(key, get_set(key)["title"],
					{"help": str(get_set(key).get("summary") or ""), "minutes": minutes_of(get_set(key), config)})
					for key in remaining_sets(config, include_reference=False)]}
			elif question["key"] == "reference_consent" and not find_reference(config):
				continue
			questions.append(question)
		definition["questions"] = questions
	elif row.question_set == REFERENCE_SET:
		definition = _with_reference_card(definition, row)
	definition = with_options(definition, row, all_options)
	return definition, questions_of_part(definition, config, row.part, row.part_count, _titles())


def _with_reference_card(definition, row):
	"""The reading set with the row's reference as a card on its reference question."""
	card = reference_card(row.reference, frappe.local.lang) if row.reference else None
	return {**definition, "questions": [{**question, "reference": card} if question["type"] == "reference" else question
		for question in definition["questions"]]}


def _reference_aspects(row, all_options):
	"""Options of the reading set's "reference" questions: the reference's modules, its industry and size."""
	card = reference_card(row.reference, frappe.local.lang) if row.reference else None
	return [*(card["modules"] if card else []), ("Industry", _("The industry")), ("Company size", _("The company size"))]


register_options("reference", _reference_aspects)


def _titles():
	"""Block headings: a module's name; an integration is its own heading."""
	return dict(frappe.get_all("Implementation Module", fields=["name", "module_name"], as_list=True))


def remaining_sets(config, include_reference=True):
	"""The sets still to ask, recommended order first. Sets only planned (not sent) count as remaining."""
	started = set(frappe.get_all(DOCTYPE, filters={"configuration": config.name, "status": ["!=", "Planned"]},
		pluck="question_set"))
	keys = [key for key in ordered_keys(settings().set_order) if key not in started and offered(get_set(key), config)]
	if REFERENCE_SET in keys and not (include_reference and cint(config.reference_consent) and find_reference(config)):
		keys.remove(REFERENCE_SET)
	return keys


def get_followup(name, token, lang=None):
	row, config = row_for(name, token)
	if row.status == "Sent":
		row.status = "Opened"
		row.opened_on = now_datetime()
		row.save(ignore_permissions=True)
	with print_language(row.language):
		definition, parts = sections(row, config)
		chain = [key for key in frappe.get_all(DOCTYPE, filters={"configuration": config.name,
			"question_set": ["!=", KICKOFF], "status": ["!=", "Planned"]}, pluck="question_set", order_by="sequence asc")]
		chain = list(dict.fromkeys(chain))
		values = {}
		for answer in row.answers:
			key = answer_key(answer.question_key, answer.block_item)
			value = answer.value_text if answer.value_text is not None else answer.value
			if key in values:
				values[key] = [*(values[key] if isinstance(values[key], list) else [values[key]]), value]
			else:
				values[key] = value
		for section in parts:
			for question in section["questions"]:
				key = answer_key(question["key"], section["item"])
				if key not in values:
					if default_value(question, config) is not None:
						values[key] = default_value(question, config)
				elif question["type"] in ("multi", "table"):
					values[key] = values[key] if isinstance(values[key], list) else [values[key]]
					if question["type"] == "table":
						values[key] = [_table_row(one) for one in values[key]]
		if row.ai_used:
			values["ai_used"] = row.ai_used
		if row.ai_tool:
			values["ai_tool"] = row.ai_tool
		return {
			"name": row.name,
			"status": row.status,
			"kickoff": row.question_set == KICKOFF,
			"set": {"key": row.question_set, "title": str(definition.get("title") or ""),
				"summary": str(definition.get("summary") or ""), "intro": str(definition.get("intro") or ""),
				"minutes": minutes_of(definition, config, row.part)},
			"part": row.part,
			"part_count": row.part_count,
			"set_number": chain.index(row.question_set) + 1 if row.question_set in chain else 0,
			"set_count": len(chain) + len(remaining_sets(config)),
			"sections": [{"item": s["item"], "title": s["title"],
				"questions": [render_question(q, s["item"]) for q in s["questions"]]} for s in parts],
			"answers": values,
			"finish": finish_info(row, config) if row.status == "Completed" else None,
		}


def _table_row(text):
	try:
		row = json.loads(text) if isinstance(text, str) else None
	except ValueError:
		row = None
	return row if isinstance(row, dict) else {}


def finish_info(row, config):
	"""What the Finish screen offers: the next part of this set, or the remaining sets (recommended first)."""
	next_part = frappe.db.exists(DOCTYPE, {"configuration": config.name, "question_set": row.question_set,
		"part": row.part + 1, "status": "Planned"})
	if next_part:
		definition = get_set(row.question_set)
		return {"next_part": row.part + 1, "part_count": row.part_count, "sets": [],
			"next_title": part_title(definition, config, row.part + 1, _titles()),
			"next_minutes": minutes_of(definition, config, row.part + 1)}
	sets = []
	for key in remaining_sets(config):
		definition = get_set(key)
		sets.append({"key": key, "title": str(definition.get("title") or key),
			"summary": str(definition.get("summary") or ""), "minutes": minutes_of(definition, config)})
	return {"next_part": None, "sets": sets, "complete": not sets}


def save_followup(name, token, answers, done=False):
	row, config = row_for(name, token, open_only=True)
	definition, parts = sections(row, config, all_options=True)
	posted = frappe.parse_json(answers) if isinstance(answers, str) else answers
	rows, ai_used, ai_tool, values = clean_answers(parts, posted, row.part, require=bool(cint(done)))
	row.set("answers", rows)
	row.ai_used, row.ai_tool = ai_used, ai_tool
	now = now_datetime()
	row.started_on = row.started_on or now
	if row.status in ("Sent", "Opened", "Paused"):
		row.status = "Started"
	row.scheduled_on = None
	if cint(done):
		row.status = "Completed"
		row.completed_on = now
		if row.sent_on:
			row.response_hours = flt((now - get_datetime(row.sent_on)).total_seconds() / 3600, 1)
		_close_todo(row)
	row.save(ignore_permissions=True)
	if cint(done):
		_after_complete(row, config, definition, rows, values)
	with print_language(row.language):
		return {"status": row.status, "finish": finish_info(row, config) if row.status == "Completed" else None}


def _after_complete(row, config, definition, rows, values):
	s = settings()
	if row.question_set == KICKOFF:
		if values.get("reference_consent") == "Yes":
			config.db_set({"reference_consent": 1, "reference_consent_on": now_datetime()})
		_advance_sales_stage(config, "Qualification")
		schedule_set(config, values["first_set"], now=False)
		return
	for (doctype, field), value in write_to_fields(definition, rows).items():
		if doctype == CONFIGURATION and field in CONFIGURATION_FIELDS:
			# The prospect corrects their own step-1 answer; the revision "Sent" (#2269) keeps the original.
			# 0 is no correction: it would wipe a real step-1 answer.
			if cint(value) > 0:
				config.db_set(field, cint(value))
			continue
		target = config.opportunity if doctype == "Opportunity" else config.lead if doctype == "Lead" else None
		if target and value and _unset(frappe.db.get_value(doctype, target, field), doctype, field):
			frappe.db.set_value(doctype, target, field, value)
	if row.part < row.part_count:
		next_part = frappe.db.get_value(DOCTYPE, {"configuration": config.name, "question_set": row.question_set,
			"part": row.part + 1, "status": "Planned"})
		if next_part:
			frappe.db.set_value(DOCTYPE, next_part, "scheduled_on", _later(s))
		return
	remaining = remaining_sets(config)
	if remaining:
		schedule_set(config, remaining[0], now=False)
	elif not frappe.db.exists(DOCTYPE, {"configuration": config.name, "status": ["in", OPEN]}):
		complete_chain(row, config)  # only when no set is still waiting or paused


# Values that count as not filled in: a Select without a default gets its first option on every new record, so
# Lead.no_of_employees reads "1-10" until someone sets it (#2327). The prospect's answer replaces it, also a "1-10"
# that Sales set by hand, since the two can't be told apart (accepted by the PM, !1503).
UNSET = {("Lead", "no_of_employees"): {"1-10"}}


def _unset(current, doctype, field):
	return not current or current in UNSET.get((doctype, field), ())


def _later(s):
	return calendar.add_working_days(now_datetime(), s.next_set_days or 0, calendar.company_holidays(s.company))


def schedule_set(config, set_key, now=False):
	"""Create the rows (one per part) of `set_key`; part 1 is sent now or after `next_set_days`. Replaces a set the
	engine had planned on its own. Returns the first part's row."""
	if set_key not in remaining_sets(config):
		frappe.throw(_("This set can't be chosen."))
	definition = get_set(set_key)
	# A set planned but never sent (the engine's own pick) makes way for the prospect's choice.
	for key in set(frappe.get_all(DOCTYPE, filters={"configuration": config.name, "status": "Planned",
			"question_set": ["not in", [KICKOFF, set_key]]}, pluck="question_set")):
		if not frappe.db.exists(DOCTYPE, {"configuration": config.name, "question_set": key,
				"status": ["!=", "Planned"]}):
			for name in frappe.get_all(DOCTYPE, filters={"configuration": config.name, "question_set": key},
					pluck="name"):
				frappe.delete_doc(DOCTYPE, name, ignore_permissions=True, force=True)
	first = frappe.db.get_value(DOCTYPE, {"configuration": config.name, "question_set": set_key, "part": 1}, "name")
	if first:
		row = frappe.get_doc(DOCTYPE, first)
	else:
		sequence = cint(frappe.db.get_value(DOCTYPE, {"configuration": config.name}, "sequence",
			order_by="sequence desc")) + 1
		parts = part_count(definition, config)
		row = None
		for part in range(1, parts + 1):
			new = _new_row(config, set_key, sequence, part, parts)
			row = row or new
		if set_key == REFERENCE_SET:
			row.db_set("reference", find_reference(config))  # stored, so the answers are read against it later
	s = settings()
	if not (now and send_invite(row)) and row.status in ("Planned", "Paused"):
		# Also when sending now was held (follow-ups paused): the scheduler picks it up later, it never gets stuck.
		# A row that send_invite closed (e.g. Skipped, no reference left) stays as it is.
		row.db_set("scheduled_on", _later(s))
	return row


def choose_next(name, token, set_key, now=False):
	row, config = row_for(name, token)
	if row.status != "Completed":
		frappe.throw(_("Please finish these questions first."))
	if not isinstance(set_key, str) or not get_set(set_key) or set_key == KICKOFF:
		frappe.throw(_("This set can't be chosen."))
	first = schedule_set(config, set_key, now=bool(cint(now)))
	return {"link": link_for(first, config) if cint(now) and first.status == "Sent" else None}


def continue_followup(name, token):
	"""The next part of the same set, sent now; its link for the page to open."""
	row, config = row_for(name, token)
	if row.status != "Completed":
		frappe.throw(_("Please finish these questions first."))
	next_name = frappe.db.get_value(DOCTYPE, {"configuration": config.name, "question_set": row.question_set,
		"part": row.part + 1, "status": "Planned"})
	if not next_name:
		frappe.throw(_("There is no further part."))
	next_row = frappe.get_doc(DOCTYPE, next_name)
	if not send_invite(next_row):
		frappe.throw(_("These questions can't be sent at the moment."))
	return {"link": link_for(next_row, config)}


def pause_followup(name, token):
	row, config = row_for(name, token, open_only=True)
	s = settings()
	row.status = "Paused"
	row.scheduled_on = calendar.next_working_day(add_days(now_datetime(), cint(s.pause_days) or 14),
		calendar.company_holidays(s.company))
	row.save(ignore_permissions=True)
	return {"until": format_date(row.scheduled_on)}


def opt_out(name, token):
	row, config = row_for(name, token, allow_closed=True)
	email = config.contact_email
	if config.lead:
		if not frappe.db.exists("Email Unsubscribe", {"email": email, "reference_doctype": "Lead",
				"reference_name": config.lead}):
			frappe.get_doc({"doctype": "Email Unsubscribe", "email": email, "reference_doctype": "Lead",
				"reference_name": config.lead}).insert(ignore_permissions=True)
		frappe.db.set_value("Lead", config.lead, "unsubscribed", 1)
	_opt_out_rows(email, config.name)
	return {"ok": True}


def _opt_out_rows(email, configuration):
	filters = {"status": ["in", OPEN]}
	names = frappe.get_all(DOCTYPE, filters={**filters, "contact_email": email}, pluck="name") if email else []
	names += frappe.get_all(DOCTYPE, filters={**filters, "configuration": configuration}, pluck="name")
	for name in dict.fromkeys(names):
		_close(frappe.get_doc(DOCTYPE, name), "Opted out")


def complete_chain(row, config):
	"""All sets answered: Needs Analysis, a thank-you to the prospect, the digest and a ToDo for the sales contact."""
	_advance_sales_stage(config, "Needs Analysis")
	try:
		send_mail(row, config, "thanks")
	except frappe.OutgoingEmailError:
		frappe.log_error(title="Configurator follow-up: thank-you not sent", reference_doctype=DOCTYPE,
			reference_name=row.name)
	_assign(row, config, _("All follow-up questions answered: read the answers of {0}").format(config.name))
	row.db_set("todo", row.todo)
	_send_digest(config)


def _send_digest(config):
	"""The digest (#1793) as a Comment on the Opportunity (else the Lead), next to the mails in the timeline, and
	by mail to the sales contact."""
	from phamos.configurator.followups import digest

	# A side effect for Sales: it must never fail the prospect's last answer. Without it, the mail still goes.
	html = ""
	try:
		html = digest.render(config)
		reference = ("Opportunity", config.opportunity) if config.opportunity else ("Lead", config.lead)
		if reference[1]:
			frappe.get_doc({"doctype": "Comment", "comment_type": "Comment", "reference_doctype": reference[0],
				"reference_name": reference[1], "comment_email": "Administrator",
				"content": f"<p><b>{frappe.utils.escape_html(_('Follow-up questions: all answered'))}</b></p>{html}",
			}).insert(ignore_permissions=True)
	except Exception:
		frappe.log_error(title="Configurator follow-up: digest failed", reference_doctype="Implementation Configuration",
			reference_name=config.name)
	recipient = config.sales_contact and frappe.db.get_value("User", config.sales_contact, "email")
	if not recipient:
		return
	link = get_url(f"/app/implementation-configuration/{config.name}")
	frappe.sendmail(recipients=[recipient], subject=_("All follow-up questions answered: {0}").format(config.name),
		message=f'{html}<p><a href="{link}">{frappe.utils.escape_html(config.name)}</a></p>',
		reference_doctype="Implementation Configuration", reference_name=config.name)
