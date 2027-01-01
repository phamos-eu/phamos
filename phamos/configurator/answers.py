# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""What the prospect answered, for sales (#2561): the line and the "View answers" dialog on Lead and Opportunity,
and the readable summary on the Implementation Configuration form.

Everything is built from the configuration when it is asked for; nothing is stored a second time. It shows the
answers as they are now, in the reader's language, and says so when staff changed them after they were sent.
"""

import json

import frappe
from frappe import _
from frappe.utils import cstr

from phamos.configurator.revisions import CONFIGURATION, DOCTYPE, first_sent, snapshot_of
from phamos.configurator.summary import configurator_summary

TEMPLATE = "phamos/templates/configurator/summary.html"
RECORD_FIELDS = {"Lead": "lead", "Opportunity": "opportunity"}
MAX_LINE_TEXT = 160


@frappe.whitelist(methods=["GET"])
def get_for_record(doctype, name):
	"""The essentials of the configuration a prospect sent for this Lead or Opportunity, for the line at the top.

	None when there is none, or when the user may not read configurations. With several, the newest; the others
	are listed in `others`.
	"""
	if doctype not in RECORD_FIELDS:
		frappe.throw(_("Answers of the configurator belong to a Lead or an Opportunity."))
	frappe.has_permission(doctype, "read", doc=name, throw=True)
	if not frappe.has_permission(CONFIGURATION, "read"):
		return None
	# get_list: only the configurations this user may read
	names = frappe.get_list(CONFIGURATION, filters={RECORD_FIELDS[doctype]: name, "origin": "Visitor",
		"submitted_on": ["is", "set"]}, pluck="name", order_by="submitted_on desc, creation desc")
	if not names:
		return None
	s = configurator_summary(frappe.get_doc(CONFIGURATION, names[0]), lang=frappe.local.lang)
	start = dict(s.time).get(_("Start date", lang=s.lang))
	challenge = dict(s.wishes).get(_("Biggest challenge", lang=s.lang))
	essentials = [
		(s.labels.modules, ", ".join(module.title for module in s.modules) or s.labels.no_modules),
		(_("Start date", lang=s.lang), start),
		(_("Biggest challenge", lang=s.lang), _short(challenge)),
	]
	return {
		"configuration": names[0],
		"essentials": [{"label": label, "value": value} for label, value in essentials if value],
		"others": names[1:],
	}


@frappe.whitelist(methods=["GET"])
def get_answers(configuration):
	"""All answers of a configuration in words, as HTML (the template escapes every value), and the revision with
	what was sent if the answers changed since."""
	doc = frappe.get_doc(CONFIGURATION, configuration)
	doc.check_permission("read")
	s = configurator_summary(doc, lang=frappe.local.lang)
	# The same summary the prospect gets, without what speaks to the prospect.
	s.title = doc.company_name or doc.contact_name or doc.name
	s.next_steps = []
	s.labels.update(
		needs=_("What is needed", lang=s.lang),
		wishes=_("Wishes", lang=s.lang),
		skipped=_("Skipped questions", lang=s.lang),
	)
	return {"html": frappe.render_template(TEMPLATE, {"s": s}), "changed_since": changed_since_sent(doc)}


def changed_since_sent(doc):
	"""The revision with what the visitor sent, if the configuration says something else now; otherwise None."""
	revision = first_sent(doc.name)
	if not revision:
		return None
	sent = json.loads(frappe.db.get_value(DOCTYPE, revision, "snapshot") or "{}")
	now = json.loads(json.dumps(snapshot_of(doc), default=str))
	# Only what the snapshot knows: an answer added to the configurator later is no change by staff.
	return revision if any(now.get(key) != value for key, value in sent.items()) else None


def _short(text):
	text = " ".join(cstr(text).split())
	return text[:MAX_LINE_TEXT].rstrip() + "…" if len(text) > MAX_LINE_TEXT else text
