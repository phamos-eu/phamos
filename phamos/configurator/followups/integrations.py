# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Question set "Integrations" (#1791): one page per app or system ERPNext should talk to.

This is where much of a project's complexity hides, so it is asked late. Each integration the prospect listed in
step 1 gets a part of its own (PM, 2026-12-04), in their order, headed with the name they typed. Offered only when
step 1 lists integrations. Migrating the old data is a set of its own (data_migration). The closing AI question
comes on the last part only.
"""

from frappe import _lt

from phamos.configurator.followups import CONTEXT, block_items, register

KEY = "integrations"

DEFINITION = {
	"key": KEY,
	"version": 1,
	"title": _lt("Integrations", context=CONTEXT),
	"summary": _lt("Per app or system: direction, depth and volume."),
	"intro": _lt("Four short questions per app or system ERPNext should talk to, one per page. Rough answers are fine."),
	"offered": lambda configuration: bool(block_items(DEFINITION, configuration)),
	"ai_question": "last",
	"blocks": {"items": "integrations", "per_part": 1, "questions": [
		{"key": "direction", "type": "single", "required": True,
			"label": _lt("Which direction?"),
			"options": [("Into ERPNext", _lt("Into ERPNext only", context=CONTEXT)), ("Out of ERPNext", _lt("Out of ERPNext only")),
				("Both ways", _lt("Both ways", context=CONTEXT))]},
		{"key": "depth", "type": "single", "required": True,
			"label": _lt("How deep?"),
			"options": [("Manual", _lt("Manual export and import now and then")),
				("Scheduled", _lt("Scheduled sync (daily or hourly)")), ("Real time", _lt("Real time", context=CONTEXT))]},
		{"key": "owner_api", "type": "text", "max_length": 300,
			"label": _lt("Who owns the other system, and is there an API or export you know of?")},
		{"key": "volume", "type": "single",
			"label": _lt("Roughly how many records per month go through it?"),
			"options": [("< 100", _lt("Fewer than 100", context=CONTEXT)), ("100–1,000", _lt("100–1,000", context=CONTEXT)),
				("1,000–10,000", _lt("1,000–10,000", context=CONTEXT)), ("> 10,000", _lt("More than 10,000", context=CONTEXT)), ("No idea", _lt("No idea", context=CONTEXT))]},
	]},
}

register(DEFINITION)
