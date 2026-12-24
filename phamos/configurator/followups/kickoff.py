# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The kick-off (#1787): the first follow-up mail. Shows the sets to come and lets the prospect pick the first
one. The choices are the registered sets, filled in by the engine; the reference question is shown only when
#1792's picker finds a matching reference."""

from frappe import _lt

from phamos.configurator.followups import KICKOFF, register

DEFINITION = {
	"key": KICKOFF,
	"version": 1,
	"minutes": 1,
	"ai_question": False,
	"title": _lt("Your next steps"),
	"summary": _lt("Pick which questions come first"),
	"intro": _lt("Over the next weeks we would like to ask you about a few things, about three minutes each. You choose the order."),
	"questions": [
		{"key": "first_set", "type": "set_choice", "required": True,
			"label": _lt("Which would you like to start with?"), "options": []},
		{"key": "reference_consent", "type": "yesno", "required": False,
			"label": _lt("May we send you a matching customer reference to read? It shows how a company like yours works with ERPNext.")},
	],
}

register(DEFINITION)
