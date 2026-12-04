# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""What the configurator page (/de/konfigurator, /en/configurator) reads from the server (#2246).

Read only: anonymous answers never reach the server, they stay in the visitor's browser and in
the file they download. Sending them to phamos comes with #2247.
"""

from html import unescape

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, strip_html_tags
from frappe.utils.nestedset import get_descendants_of

from phamos.configurator import catalog


# Logged-in users with one of these roles get the full page, also while guests are off.
STAFF_ROLES = ("Sales User", "Sales Manager", "phamos Implementation", "System Manager")
MAX_DESCRIPTION = 600


def guests_enabled():
	return bool(cint(frappe.db.get_single_value("Configurator Settings", "guests_enabled")))


def has_access(user=None):
	"""Whether ``user`` may use the configurator: everyone while guests are enabled, otherwise
	only logged-in users with a sales or implementation role."""
	if guests_enabled():
		return True
	user = user or frappe.session.user
	if user == "Guest":
		return False
	return bool(set(frappe.get_roles(user)) & set(STAFF_ROLES))


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=60, seconds=60 * 60)
def get_catalog(lang="en"):
	"""Modules and apps on offer plus the hosting and SLA options, texts in ``lang``.

	No prices, and no popularity counts for anyone but staff (catalog.get_catalog decides).
	"""
	if not has_access():
		frappe.throw(_("The configurator is not open yet."), frappe.PermissionError)
	modules = catalog.get_catalog(lang)
	pages = _module_pages(lang)
	for module in modules:
		module["page"] = pages.get(module.name)
	return {
		"modules": modules,
		"hosting": _items("hosting_item_group"),
		"sla": _items("sla_item_group"),
	}


def _module_pages(lang):
	"""What a module card shows under "More": the published module page's summary, complexity,
	typical duration and URL, by Implementation Module. Modules without a published page get none."""
	from phamos.web_profile import sections

	lang = "de" if lang == "de" else "en"
	pages = {}
	for item in sections.get_items("modules", lang):
		data = item.get("data") or {}
		if data.get("module"):
			pages[data["module"]] = {
				"url": item.url,
				"summary": item.summary or "",
				"complexity": _(data["complexity"], lang=lang) if data.get("complexity") else "",
				"duration": data.get("duration") or "",
			}
	return pages


def _items(settings_field):
	"""Enabled Items of the Item Group set in ``settings_field``, its sub-groups included.

	Descriptions are Text Editor HTML; they are sent as plain text and shown as text, never as HTML.
	"""
	group = frappe.db.get_single_value("Configurator Settings", settings_field)
	if not group:
		return []
	groups = [group, *get_descendants_of("Item Group", group, ignore_permissions=True)]
	items = frappe.get_all(
		"Item",
		filters={"item_group": ["in", groups], "disabled": 0},
		fields=["name", "item_name", "description"],
		order_by="item_name asc",
	)
	return [
		{
			"name": item.name,
			"item_name": item.item_name or item.name,
			"description": _plain(item.description, item.item_name),
		}
		for item in items
	]


def _plain(html, item_name):
	"""The description as plain text, or nothing when it only repeats the name (ERPNext's default)."""
	text = " ".join(unescape(strip_html_tags(html or "")).split())
	if text == (item_name or "").strip():
		return ""
	return text[:MAX_DESCRIPTION]


# --- follow-up questions (#1787) --------------------------------------------------------------------------------
# Guests reach these through the link in a follow-up mail. The signed token (purpose "followup", over the row's
# name) is the only access check; a closed row, a cancelled configuration or a wrong token answer "not found".
# The browser only ever sends the row name from its link.


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=120, seconds=60 * 60)
def get_followup(name, token, lang=None):
	from phamos.configurator.followups import engine

	return engine.get_followup(name, token, lang)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=120, seconds=60 * 60)
def save_followup(name, token, answers, done=0):
	from phamos.configurator.followups import engine

	return engine.save_followup(name, token, answers, done)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=60 * 60)
def choose_next(name, token, set_key, now=0):
	from phamos.configurator.followups import engine

	return engine.choose_next(name, token, set_key, now)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=60 * 60)
def continue_followup(name, token):
	from phamos.configurator.followups import engine

	return engine.continue_followup(name, token)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=60 * 60)
def pause_followup(name, token):
	from phamos.configurator.followups import engine

	return engine.pause_followup(name, token)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=60 * 60)
def opt_out(name, token):
	from phamos.configurator.followups import engine

	return engine.opt_out(name, token)
