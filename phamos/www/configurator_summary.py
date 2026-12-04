# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Read-only summary of a configuration sent to phamos (#2247): /configurator_summary?c=<name>&t=<token>.

Guests reach it through the link in the summary mail. The signed token (phamos.configurator.tokens, purpose
"summary") is the only access check, so a missing, wrong, expired or another configuration's token gives the
same "not found" page and nothing of the configuration.

The page shows what the visitor sent (revision 1, #2269), never later staff edits. A configuration sent before
revisions existed has none; it shows the live record.
"""

import frappe

from phamos.configurator.revisions import as_configuration, first_sent
from phamos.configurator.submit import followup_state
from phamos.configurator.summary import configurator_summary
from phamos.configurator.tokens import verify_token

no_cache = 1
sitemap = 0


def get_context(context):
	name, token = frappe.form_dict.get("c"), frappe.form_dict.get("t")
	if not (
		isinstance(name, str)
		and isinstance(token, str)
		and verify_token(name, "summary", token)
		and frappe.db.exists("Implementation Configuration", name)
	):
		raise frappe.DoesNotExistError

	# The token is the permission: the visitor has no account.
	doc = frappe.get_doc("Implementation Configuration", name)
	sent = first_sent(name)
	context.s = configurator_summary(as_configuration(doc, sent) if sent else doc)
	# Double opt-in: the follow-up questions start only after the yes on this page.
	context.followups = followup_state(doc)
	context.c, context.t = name, token
	frappe.local.lang = context.s.lang
	context.title = context.s.title
	context.no_cache = 1
	context.no_breadcrumbs = 1
	context.show_sidebar = 0
	return context
