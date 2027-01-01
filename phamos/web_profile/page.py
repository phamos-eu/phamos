"""Context shared by the listing and profile www pages: language, SEO tags, hreflang, breadcrumbs."""

import json
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import get_url

from phamos.web_profile.i18n import DEFAULT_LANGUAGE, LANGUAGES, set_request_language
from phamos.web_profile.sections import SECTIONS

LANGUAGE_NAMES = {"de": "Deutsch", "en": "English"}


def init_page(context):
	"""Validate the route defaults set by website_route_rules and switch the request language."""
	section = frappe.form_dict.get("section")
	if section not in SECTIONS:
		# The www files are only reachable through the localized route rules.
		raise frappe.PageDoesNotExistError
	lang = set_request_language(frappe.form_dict.get("lang"), context)
	context.no_cache = 1
	context.no_breadcrumbs = 1
	context.lang = lang
	context.section = section
	context.section_config = SECTIONS[section]
	return section, lang


def share_image():
	"""Web Profile Settings > Share Image: the Open Graph image of every page without one of its own."""
	return frappe.db.get_single_value("Web Profile Settings", "share_image") or None


def set_seo(context, *, title, description, path, alternates, image=None, canonical_path=None, schema=None):
	"""Title, description, canonical, hreflang (+ x-default), Open Graph / Twitter and JSON-LD.

	``image`` is the page's own image (a person's photo); without one the share image from the
	settings is used, so that LinkedIn, Facebook and WhatsApp show a card (phamos/phamos#1738).
	Frappe's MetaTags derives og:image, twitter:image and the twitter:card type from ``image``.
	"""
	image = image or share_image()
	context.title = title
	context.page_title = title
	context.canonical_url = get_url(canonical_path or path)
	context.alternate_links = [{"lang": lang, "url": get_url(url)} for lang, url in alternates.items()]
	context.alternate_links.append({"lang": "x-default", "url": get_url(alternates[DEFAULT_LANGUAGE])})
	# Pages in one language only (the documentation, phamos/phamos#2005) pass just that language.
	context.language_links = [
		{"lang": lang, "label": LANGUAGE_NAMES[lang], "url": alternates[lang], "current": lang == context.lang}
		for lang in LANGUAGES
		if lang in alternates
	]
	context.metatags = {
		"title": title,
		"description": description,
		"url": context.canonical_url,
		# file names keep their spaces; some crawlers refuse such a URL ("%" stays: it may be quoted already)
		"image": quote(get_url(image), safe=":/?&=#%") if image else None,
		"og:url": context.canonical_url,
		"og:site_name": "phamos",
		"og:type": "website",
		"og:locale": "de_DE" if context.lang == "de" else "en_US",
	}
	context.description = description
	# Rendered raw inside <script type="application/ld+json">; "</" is escaped so data can't close the tag.
	context.jsonld = json.dumps([s for s in schema or [] if s], ensure_ascii=False).replace("</", "<\\/")


def breadcrumb_schema(crumbs):
	return {
		"@context": "https://schema.org",
		"@type": "BreadcrumbList",
		"itemListElement": [
			{"@type": "ListItem", "position": i + 1, "name": c["label"], "item": get_url(c["url"])}
			for i, c in enumerate(crumbs)
		],
	}


def faq_schema(faqs):
	"""FAQPage JSON-LD for the questions shown on the page, or None without questions (phamos/phamos#1823).
	Answers keep their Text Editor HTML: schema.org allows simple markup (links, lists) in ``text``."""
	if not faqs:
		return None
	return {
		"@context": "https://schema.org",
		"@type": "FAQPage",
		"mainEntity": [
			{"@type": "Question", "name": f["question"].strip(), "acceptedAnswer": {"@type": "Answer", "text": f["answer"]}}
			for f in faqs
		],
	}


def home_crumb():
	return {"label": _("Home"), "url": "/"}
