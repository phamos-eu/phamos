# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The configurator (#2246) at /de/konfigurator and /en/configurator (route rules in hooks.py).

configurator.html is the built configurator_frontend SPA. While guests are off (Configurator
Settings), visitors without a sales or implementation role get a short "coming soon" page with the
website's contact dialog instead. Answers stay in the browser; nothing is written here. With the step log on
(phamos.configurator.steps), the page reports which stages it leaves.
"""

import frappe
from frappe import _

from phamos.configurator.catalog import is_staff
from phamos.configurator.steps import step_log_enabled
from phamos.configurator.submit import is_sales_or_staff
from phamos.configurator.web import guests_enabled, has_access
from phamos.hooks import CONFIGURATOR_ROUTES
from phamos.web_profile.i18n import LANGUAGES, set_request_language
from phamos.web_profile.page import set_seo
from phamos.www.spa_boot import spa_translations


no_cache = 1

COMING_SOON_TEMPLATE = "phamos/templates/configurator/coming_soon.html"


def get_context(context):
	lang = frappe.form_dict.get("lang")
	if lang not in LANGUAGES:
		# Only reachable through the localized routes; /configurator leads to the German page.
		frappe.local.flags.redirect_location = "/" + CONFIGURATOR_ROUTES["de"]
		raise frappe.Redirect
	lang = set_request_language(lang, context)
	context.no_cache = 1
	context.lang = lang
	title = _("Configure your implementation")
	description = _("Choose the modules and apps you need, when you want to start and how you want to run it.")
	set_seo(context, title=f"{title} · phamos", description=description, path=f"/{CONFIGURATOR_ROUTES[lang]}",
		alternates={code: f"/{route}" for code, route in CONFIGURATOR_ROUTES.items()})

	# A follow-up link (#1787) opens its questions even while guests are off: the token is the permission.
	followup = _followup_link()
	if not followup and not has_access():
		context.coming_soon = True
		context.template = COMING_SOON_TEMPLATE
		context.heading = title
		return context

	context.coming_soon = False
	logged_in = frappe.session.user != "Guest"
	if logged_in:
		context.csrf_token = frappe.sessions.get_csrf_token()
		# The token is stored with the session, like on the cockpit pages.
		frappe.db.commit()  # nosemgrep
	# Goes into a <script> block: "</" is escaped so no translation text can close the tag.
	context.boot = frappe.as_json(
		{
			"lang": lang,
			"__messages": spa_translations(lang),
			"user": {"name": frappe.session.user, "is_guest": not logged_in},
			"staff": is_staff(),
			# The "Send to phamos" button (#2247) shows only where sending is possible.
			"can_send": guests_enabled() or logged_in,
			# Staff mode (#2248): describe an Implementation, Lead or Opportunity.
			"can_describe": is_sales_or_staff(),
			# Whether the page reports the stages it leaves (#2543).
			"step_log": step_log_enabled(),
			"routes": {code: f"/{route}" for code, route in CONFIGURATOR_ROUTES.items()},
			# Follow-up questions (#1787): the row and its token from the mail's link, and what the link asked for.
			"followup": followup,
		}
	).replace("</", "<\\/")
	return context


def _followup_link():
	from phamos.configurator.tokens import verify_token

	name, token = frappe.form_dict.get("followup"), frappe.form_dict.get("token")
	if not (isinstance(name, str) and isinstance(token, str) and verify_token(name, "followup", token)):
		return None
	action = frappe.form_dict.get("action")
	return {"name": name, "token": token, "action": action if action in ("pause", "opt_out") else None}
