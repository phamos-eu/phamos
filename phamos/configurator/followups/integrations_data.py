# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Question set "Integrations and data in depth" (#1791): one part per integration, then one for the data.

This is where the complexity of a project hides, so it is asked late. Each integration the prospect listed in
step 1 gets a page of its own (PM, 2026-12-04), in their order, headed with the name they typed. Data quality and
migration history follow on a page of their own; without integrations that is the only part. The engine adds the
closing AI question to every part.
"""

from frappe import _lt

from phamos.configurator.followups import register

KEY = "integrations_data"

DEFINITION = {
	"key": KEY,
	"version": 1,
	"ai_question": "last",
	"title": _lt("Integrations and data in depth"),
	"summary": _lt("Per connection: direction, depth and volume; then the state of your data."),
	"intro": _lt("Four short questions per system you want to connect, one system per page, then a few about your data. Rough answers are fine."),
	"questions_part": "own",
	"questions_title": _lt("Your data"),
	"blocks": {"items": "integrations", "per_part": 1, "questions": [
		{"key": "direction", "type": "single", "required": True,
			"label": _lt("Which direction?"),
			"options": [("Into ERPNext", _lt("Into ERPNext only")), ("Out of ERPNext", _lt("Out of ERPNext only")),
				("Both ways", _lt("Both ways"))]},
		{"key": "depth", "type": "single", "required": True,
			"label": _lt("How deep?"),
			"options": [("Manual", _lt("Manual export and import now and then")),
				("Scheduled", _lt("Scheduled sync (daily or hourly)")), ("Real time", _lt("Real time"))]},
		{"key": "owner_api", "type": "text", "max_length": 300,
			"label": _lt("Who owns the other system, and is there an API or export you know of?")},
		{"key": "volume", "type": "single",
			"label": _lt("Roughly how many records per month go through it?"),
			"options": [("< 100", _lt("Fewer than 100")), ("100–1,000", _lt("100–1,000")), ("1,000–10,000", _lt("1,000–10,000")),
				("> 10,000", _lt("More than 10,000")), ("No idea", _lt("No idea"))]},
	]},
	"questions": [
		{"key": "data_quality", "type": "scale", "required": True,
			"label": _lt("How good is your master data today (customers, items, suppliers)?"),
			"help": _lt("1 = poor, 5 = very good")},
		{"key": "data_problems", "type": "text", "max_length": 500,
			"label": _lt("What is wrong with it?")},
		{"key": "migrated_before", "type": "single", "required": True,
			"label": _lt("Have you migrated data between systems before?"),
			"options": [("Yes, went well", _lt("Yes, it went well")), ("Yes, painful", _lt("Yes, it was painful")),
				("No", _lt("No"))]},
		{"key": "day_one_data", "type": "text", "max_length": 500,
			"label": _lt("Which data must come over on day one, and which can stay in the old system?")},
	],
}

register(DEFINITION)
