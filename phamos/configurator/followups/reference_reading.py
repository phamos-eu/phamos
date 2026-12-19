# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Question set "Reference reading and reaction" (#1792): read a matching customer reference, then react to it.

The reaction sharpens the picture of the project's complexity. Under UWG § 7 this is advertising, so the set is
listed only after the express Yes on the kick-off page, and only when the picker (engine.find_reference) finds a
published reference: the prospect's industry, or at least two modules in common. The engine stores the reference on
the row, shows it as a card on the reference question, and builds the options of "match" and "not_apply" from its
modules. The engine adds the closing AI question.
"""

from frappe import _lt

from phamos.configurator.followups import CONTEXT, REFERENCE_SET, register

KEY = REFERENCE_SET
ASPECTS = {"type": "multi", "options_from": "reference", "options": []}  # options: the reference's modules + 2

DEFINITION = {
	"key": KEY,
	"version": 1,
	"minutes": 5,  # reading included
	"title": _lt("Reference reading and reaction"),
	"summary": _lt("Read how a company like yours works with ERPNext, and tell us what fits."),
	"intro": _lt("Here is a customer reference that resembles your project. Please read it, about three minutes, then tell us what fits and what doesn't."),
	"questions": [
		{"key": "read", "type": "reference", "required": True,
			"label": _lt("Did you read the reference?"),
			"options": [("Yes, fully", _lt("Yes, fully", context=CONTEXT)), ("Skimmed", _lt("Skimmed it")),
				("No", _lt("No"))]},
		{"key": "match", **ASPECTS, "label": _lt("Which parts match your situation?")},
		{"key": "not_apply", **ASPECTS, "label": _lt("Which parts do not apply to you?")},
		{"key": "missing", "type": "text", "max_length": 500,
			"label": _lt("What would you need that this reference does not show?")},
		{"key": "relevance", "type": "scale", "required": True,
			"label": _lt("How relevant is this reference for your project?"),
			"help": _lt("1 = not relevant, 5 = very relevant")},
		{"key": "surprised", "type": "text", "max_length": 500,
			"label": _lt("What surprised you?")},
	],
}

register(DEFINITION)
