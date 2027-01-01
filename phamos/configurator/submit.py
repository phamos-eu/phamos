# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Send to phamos (#2247): a configuration becomes a Lead, an Opportunity and a Sent Implementation
Configuration, and the visitor gets the summary by mail with a PDF.

Follows the website contact form (phamos.web_profile.contact): guest POST, rate limit per IP, a hidden honeypot
field and the same CRM step as every website request (phamos.marketing.crm.match_or_create_lead). Only the
fields below are copied from the payload; everything else in it is ignored. Everything is written in one
transaction: if one step fails, nothing is kept.

Like the contact form, every request creates a new Opportunity; an email that belongs to a Customer's Contact
gets an Opportunity for that Customer and no Lead.
"""

import json
from urllib.parse import urlencode

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.translate import get_user_lang, print_language
from frappe.utils import cint, escape_html, getdate, now_datetime, validate_email_address

from phamos.configurator.setup import CONSENT_FIELD, CONSENT_ON_FIELD, LEAD_SOURCE
from phamos.configurator.summary import language_of
from phamos.configurator.tokens import make_token

# Logged-in users who may send while guests are off, e.g. to try it with their own address.
STAFF_ROLES = ("Sales User", "Sales Manager", "phamos Implementation", "System Manager")
SUMMARY_TOKEN_DAYS = 90
# Same layout as the print format "Configuration Summary" (which includes this template).
PRINT_FORMAT_TEMPLATE = "phamos/templates/configurator/summary.html"

# Opportunity amount from the budget range: the middle of the range; "> 100k EUR" counts as 100k.
BUDGET_MIDPOINTS = {
	"< 10k": 5_000,
	"10–25k": 17_500,
	"25–50k": 37_500,
	"50–100k": 75_000,
	"> 100k EUR": 100_000,
}

IMPRINT_ROUTE = "/impressum"

MAX_PAYLOAD = 100_000  # characters of JSON
MAX_MODULES = 100
MAX_SKIPPED = 100
MAX_COMMENT = 1000
MAX_ANSWERS = 20_000  # characters of the free answers as JSON
MAX_HOURS_PER_WEEK = 168
MAX_USERS = 100_000


def _max_per_hour():
	return cint(frappe.db.get_single_value("Configurator Settings", "max_submissions_per_hour")) or 5


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=_max_per_hour, seconds=60 * 60)
def submit(payload):
	"""Send a configuration to phamos. Answers only with a confirmation, never with internal names."""
	if not can_submit():
		frappe.throw(_("The configurator can't send configurations at the moment."), frappe.PermissionError)

	payload = _parse(payload)
	lang = payload.get("language") if payload.get("language") in ("de", "en") else "en"
	with print_language(lang):
		answer = {"ok": True, "message": _("Thank you. We have sent you a summary by email and will get in touch with you about the next steps.")}
	if payload.get("website"):
		# Honeypot: hidden from people, filled in by bots. Same answer, nothing stored.
		return answer

	contact = _contact(payload.get("contact"))
	values = _answers(payload.get("answers"))

	frappe.db.savepoint("configurator_submit")
	try:
		name = _send(contact, values, lang)
	except Exception:
		frappe.db.rollback(save_point="configurator_submit")
		raise
	if is_sales_or_staff():
		answer["configuration"] = name
	return answer


def is_sales_or_staff(user=None):
	user = user or frappe.session.user
	return user != "Guest" and bool(set(frappe.get_roles(user)) & set(STAFF_ROLES))


def can_submit():
	return bool(cint(frappe.db.get_single_value("Configurator Settings", "guests_enabled"))) or is_sales_or_staff()


# --- payload ----------------------------------------------------------------------------------------------


def _parse(payload):
	# The size counts for a JSON text and for a body Frappe already parsed into a dict alike.
	raw = payload if isinstance(payload, str) else json.dumps(payload, default=str)
	if len(raw) > MAX_PAYLOAD:
		frappe.throw(_("The configuration is too large."))
	if isinstance(payload, str):
		try:
			payload = json.loads(payload)
		except ValueError:
			frappe.throw(_("The configuration could not be read."))
	if not isinstance(payload, dict) or payload.get("schema") != 1:
		frappe.throw(_("The configuration could not be read."))
	return payload


def _str(value, length=140):
	return value.strip()[:length] if isinstance(value, str) else ""


def _contact(contact):
	contact = contact if isinstance(contact, dict) else {}
	result = frappe._dict(
		first_name=_str(contact.get("first_name")),
		last_name=_str(contact.get("last_name")),
		email=_str(contact.get("email")).lower(),
		company_name=_str(contact.get("company_name")),
		phone=_str(contact.get("phone"), 40),
	)
	if not result.first_name:
		frappe.throw(_("Please enter your first name."))
	# Exactly one address: validate_email_address() also accepts a list and returns its valid part(s).
	if not result.email or any(sign in result.email for sign in ",; ") or validate_email_address(
			result.email) != result.email:
		frappe.throw(_("Please enter a valid email address."))
	from phamos.web_profile.contact import PHONE

	if result.phone and not PHONE.fullmatch(result.phone):
		frappe.throw(_("Please enter a valid phone number or leave it empty."))
	return result


def _felt_depth(value):
	"""The customer's felt depth of a module (#2381): a whole number cut to 0–10; anything else is None."""
	if isinstance(value, bool) or not isinstance(value, (int, float, str)):
		return None
	try:
		number = round(float(value))
	except (TypeError, ValueError, OverflowError):
		return None
	return min(10, max(0, number))


def _answers(answers, offered_only=True):
	"""The fields of Implementation Configuration taken from the visitor's answers (and only those).

	``offered_only``: visitors may only choose modules offered in the configurator, and hosting and SLA Items the
	page offers; staff describing an Implementation (#2248) may keep any Implementation Module it already has,
	and an Item no longer offered (the configuration's own Item Group rule still applies to a changed one).
	"""
	answers = answers if isinstance(answers, dict) else {}
	modules = answers.get("modules") or []
	if not isinstance(modules, list) or len(modules) > MAX_MODULES:
		frappe.throw(_("Please check the modules."))
	rows = []
	for row in modules:
		if not isinstance(row, dict) or not isinstance(row.get("module"), str):
			frappe.throw(_("Please check the modules."))
		rows.append({
			"module": row["module"].strip(),
			"target_level": _level(row.get("target_level")),
			"felt_depth": _felt_depth(row.get("felt_depth")),
			"go_live_date": _date(row.get("go_live_date")),
			"comments": _str(row.get("comments"), MAX_COMMENT) or None,
		})
	filters = {"name": ["in", [row["module"] for row in rows] or [""]]}
	if offered_only:
		filters["offered_in_configurator"] = 1
	offered = set(frappe.get_all("Implementation Module", filters=filters, pluck="name"))
	for row in rows:
		if row["module"] not in offered:
			frappe.throw(_("Module {0} can't be chosen in the configurator.").format(row["module"]))

	free = answers.get("answers")
	if free is not None:
		if not isinstance(free, dict) or len(json.dumps(free)) > MAX_ANSWERS:
			frappe.throw(_("The configuration could not be read."))
	skipped = answers.get("skipped") or []
	if not isinstance(skipped, list) or len(skipped) > MAX_SKIPPED:
		frappe.throw(_("The configuration could not be read."))
	priority = answers.get("priority_order")
	if isinstance(priority, list):
		priority = ",".join(key for key in priority[:3] if isinstance(key, str))

	return {
		"main_interest": _str(answers.get("main_interest")) or None,
		"used_erpnext_before": _str(answers.get("used_erpnext_before")) or None,
		"number_of_users": _users(answers.get("number_of_users")),
		"modules": rows,
		"hosting": _offered_item(answers.get("hosting"), "hosting_item_group") if offered_only else (
			_str(answers.get("hosting")) or None),
		"sla": _offered_item(answers.get("sla"), "sla_item_group") if offered_only else (
			_str(answers.get("sla")) or None),
		"start_date": _date(answers.get("start_date")),
		"go_live_target": _date(answers.get("go_live_target")),
		"planned_hours_per_week": _hours(answers.get("planned_hours_per_week")),
		"priority_order": _str(priority) or None,
		"budget_range": _str(answers.get("budget_range")) or None,
		"answers": free or None,
		"skipped": [key[:140] for key in skipped if isinstance(key, str)] or None,
	}


def _offered_item(value, settings_field):
	"""A hosting or SLA Item only if the page offers it: enabled, in the group set in Configurator Settings."""
	from phamos.configurator.web import _items

	item = _str(value)
	if not item:
		return None
	if item not in {row["name"] for row in _items(settings_field)}:
		frappe.throw(_("Please check the hosting and support choices."))
	return item


def _level(value):
	# Not cint: "abc" would silently become 0; the configuration's own rule then refuses anything outside 1–6.
	# isdecimal, not isdigit: "²" is a digit that int() can't read.
	if isinstance(value, bool) or not isinstance(value, (int, str)) or not str(value).strip().lstrip("-").isdecimal():
		frappe.throw(_("Please check the target levels."))
	return int(value)


def _date(value):
	if not value:
		return None
	# getdate() of anything empty is today: only real "YYYY-MM-DD" texts count.
	try:
		if not isinstance(value, str) or len(value.strip()) != 10:
			raise ValueError
		return str(getdate(value.strip()))
	except Exception:
		frappe.throw(_("Please check the dates."))


def _hours(value):
	if value in (None, ""):
		return None
	hours = cint(value)
	if not 0 <= hours <= MAX_HOURS_PER_WEEK:
		frappe.throw(_("Please check the planned hours per week."))
	return hours


def _users(value):
	"""How many people will work in the system; anything that can't be a number of people counts as not answered."""
	users = cint(value)
	return users if 1 <= users <= MAX_USERS else None


# --- one transaction ----------------------------------------------------------------------------------------


def _send(contact, values, lang):
	from phamos.marketing.crm import ensure_lead_source, match_or_create_lead

	settings = frappe.get_single("Configurator Settings")
	full_name = " ".join(filter(None, [contact.first_name, contact.last_name]))

	# 1. The configuration first: its own rules (schema, levels, modules, hosting and SLA) run before any CRM record.
	configuration = frappe.get_doc({
		"doctype": "Implementation Configuration",
		**values,
		"status": "Sent",
		"origin": "Visitor",
		"contact_name": full_name,
		"contact_email": contact.email,
		"company_name": contact.company_name or None,
		"language": lang,
		"sales_contact": settings.default_sales_contact,
	})
	configuration.insert(ignore_permissions=True)

	# 2. Lead (or the Customer the email belongs to). No consent here: anyone can type any address, so the
	# consent to follow-up questions counts only once confirmed from the mailed link (confirm_followups).
	source = ensure_lead_source(LEAD_SOURCE)
	match = match_or_create_lead(email=contact.email, first_name=contact.first_name, last_name=contact.last_name,
		company_name=contact.company_name, phone=contact.phone, source=source)
	if match.created and match.lead:
		# A new Lead speaks the language of the page it came from, not the site's default. A Lead that was
		# there before keeps its own. Nobody asked for the company's size: without this it reads "1-10", the
		# first option Frappe fills into every new record.
		frappe.db.set_value("Lead", match.lead, {"language": lang, "no_of_employees": ""})

	# 3. Opportunity.
	opportunity = _create_opportunity(match, contact, configuration, settings, source)

	configuration.db_set({"lead": match.lead, "opportunity": opportunity.name}, update_modified=False)
	# No follow-ups yet, even for a Lead that agreed before: every configuration needs its own yes (#1787).

	# 4. Sales contact gets a ToDo, the visitor the summary.
	_assign(opportunity, configuration)
	# The summary PDF and mail take seconds (wkhtmltopdf): a background job after the commit, so the visitor
	# isn't kept waiting. Tests run it at once.
	frappe.enqueue(
		"phamos.configurator.submit.send_summary_job",
		configuration=configuration.name,
		email=contact.email,
		first_name=contact.first_name,
		enqueue_after_commit=True,
		now=frappe.flags.in_test,
	)
	return configuration.name


def send_summary_job(configuration, email, first_name):
	"""Background job of `_send`: the summary mail with its PDF to the visitor."""
	_send_summary(frappe.get_doc("Implementation Configuration", configuration),
		frappe._dict(email=email, first_name=first_name))


def _create_opportunity(match, contact, configuration, settings, source):
	from phamos.marketing.attribution import source_field

	party_type, party = ("Customer", match.customer) if match.customer else ("Lead", match.lead)
	# The Opportunity needs a company: the settings' one, else the site's default.
	company = settings.company or frappe.defaults.get_global_default("company")
	opportunity = frappe.get_doc({
		"doctype": "Opportunity",
		"opportunity_from": party_type,
		"party_name": party,
		"status": "Open",
		"title": _("Configurator: {0}").format(contact.company_name or configuration.contact_name),
		"contact_email": contact.email,
		"contact_mobile": contact.phone or None,
		"opportunity_owner": configuration.sales_contact,
		source_field(): source,
		"currency": "EUR",  # the budget ranges are in EUR
		# the language the visitor used for this configuration; without it the site's default is filled in
		"language": language_of(configuration),
		# "" keeps Frappe from filling in "1-10"; ERPNext then takes the Lead's own value, if it has one
		"no_of_employees": "",
		**({"company": company} if company else {}),
	})
	fill_opportunity(opportunity, configuration)
	opportunity.insert(ignore_permissions=True)
	return opportunity


def fill_opportunity(opportunity, configuration):
	"""Amount from the budget range and expected closing from the go-live target, only where still empty."""
	if not opportunity.opportunity_amount and configuration.budget_range in BUDGET_MIDPOINTS:
		opportunity.opportunity_amount = BUDGET_MIDPOINTS[configuration.budget_range]
	if not opportunity.expected_closing and configuration.go_live_target:
		opportunity.expected_closing = configuration.go_live_target


def _assign(opportunity, configuration):
	if not configuration.sales_contact:
		return
	# Who wrote, in the language of the sales contact, not of the visitor. The description is HTML.
	description = _("New request from the configurator: {0}", lang=get_user_lang(configuration.sales_contact)).format(
		escape_html(configuration.company_name or configuration.contact_name))
	# _add: the public add() of this Frappe version has no ignore_permissions, and the visitor is a Guest.
	from frappe.desk.form.assign_to import _add as assign

	try:
		assign({"assign_to": [configuration.sales_contact], "doctype": "Opportunity", "name": opportunity.name,
			"description": description},
			ignore_permissions=True)
	except Exception:
		# A disabled sales contact must not cost the request; the Opportunity is there.
		frappe.log_error(title="Configurator: assignment failed", reference_doctype="Opportunity",
			reference_name=opportunity.name)


# --- double opt-in ------------------------------------------------------------------------------------------


def followup_state(configuration):
	"""For the summary page: None (no Lead, nothing to ask), "ask" or "confirmed".

	Per configuration: a Lead's yes for an earlier configuration doesn't count for this one (#1787)."""
	if not configuration.lead or not frappe.db.has_column("Lead", CONSENT_FIELD):
		return None
	return "confirmed" if configuration.get("followups_confirmed_on") else "ask"


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=60 * 60)
def confirm_followups(c, t):
	"""The visitor's yes to follow-up questions, from the button on the summary page they reached by the mailed
	link. A button, not the link itself: mail scanners open links, but they don't press buttons.

	The summary token proves the person can read mail at the address. The yes counts for this configuration only
	(`followups_confirmed_on`); the Lead's consent keeps the date of its first yes."""
	from phamos.configurator.tokens import verify_token

	if not (isinstance(c, str) and isinstance(t, str) and verify_token(c, "summary", t)):
		raise frappe.DoesNotExistError
	config = frappe.db.get_value("Implementation Configuration", c, ["lead", "followups_confirmed_on"], as_dict=True,
		for_update=True)
	if not config or not config.lead:
		raise frappe.DoesNotExistError
	if config.followups_confirmed_on:
		return {"ok": True}
	now = now_datetime()
	if not cint(frappe.db.get_value("Lead", config.lead, CONSENT_FIELD)):
		frappe.db.set_value("Lead", config.lead, {CONSENT_FIELD: 1, CONSENT_ON_FIELD: now})
	frappe.db.set_value("Implementation Configuration", c, "followups_confirmed_on", now, update_modified=False)
	# The evidence: which configuration's link, and when (the comment's own timestamp).
	frappe.get_doc("Lead", config.lead).add_comment("Info",
		_("Agreed to follow-up questions from the summary link of configuration {0}.").format(c))
	from phamos.configurator.followups.engine import on_consent

	on_consent(config.lead, c)
	return {"ok": True}


def summary_pdf(configuration):
	"""The PDF of the print format "Configuration Summary", rendered here rather than with frappe.attach_print:
	that goes through the print view, which commits the transaction (its Access Log) in the middle of ours."""
	from frappe.utils.pdf import get_pdf

	from phamos.configurator.summary import configurator_summary

	html = frappe.render_template(PRINT_FORMAT_TEMPLATE, {"s": configurator_summary(configuration)})
	return get_pdf('<!DOCTYPE html><html><head><meta charset="utf-8">'
		'<style>body { font-family: Helvetica, Arial, sans-serif; }</style></head>'
		f"<body>{html}</body></html>")


def _send_summary(configuration, contact):
	lang = language_of(configuration)
	token = make_token(configuration.name, "summary", SUMMARY_TOKEN_DAYS)
	summary_url = frappe.utils.get_url("/configurator_summary?" + urlencode(
		{"c": configuration.name, "t": token}))
	with print_language(lang):
		attachments = []
		try:
			attachments.append({"fname": _("Configuration {0}").format(configuration.name).replace(" ", "-") + ".pdf",
				"fcontent": summary_pdf(configuration)})
		except Exception:
			# The summary link still works; a broken PDF setup must not lose the request.
			frappe.log_error(title="Configurator: summary PDF failed",
				reference_doctype="Implementation Configuration", reference_name=configuration.name)
		reply_to = frappe.db.get_value("User", configuration.sales_contact, "email") if configuration.sales_contact else None
		try:
			frappe.sendmail(
				recipients=[contact.email],
				reply_to=reply_to,
				subject=_("Your configuration for phamos"),
				template="configuration_summary",
				args={
					"first_name": contact.first_name,
					"summary_url": summary_url,
					"days": SUMMARY_TOKEN_DAYS,
					"has_pdf": bool(attachments),
					"privacy_url": frappe.utils.get_url("/en/privacy" if lang == "en" else "/de/datenschutz"),
					# One imprint page for both languages: the website has no /de/impressum or /en/imprint.
					"imprint_url": frappe.utils.get_url(IMPRINT_ROUTE),
				},
				attachments=attachments,
				reference_doctype="Implementation Configuration",
				reference_name=configuration.name,
			)
		except frappe.OutgoingEmailError:
			frappe.clear_messages()  # the visitor needn't see phamos' mail setup; the configuration is recorded
			frappe.log_error(title="Configurator: summary mail not sent",
				reference_doctype="Implementation Configuration", reference_name=configuration.name)
