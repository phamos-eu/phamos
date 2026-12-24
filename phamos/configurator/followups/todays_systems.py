# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Question set "Today's systems and what is good about them" (#2325): the programs in use today, on one page.

What works today (simple, fast, reliable) is what the prospect will judge ERPNext by, so the set asks only what is
good and must not get worse; what hurts is asked in "Processes and team" (#1790). One table row per program, since
one program often covers several modules (PM, 2026-12-09). Offered to every prospect; not listed in `set_order` and
registered before "Company facts", so it comes second to last. One part; the engine adds the closing AI question.
"""

from frappe import _lt

from phamos.configurator.followups import register

KEY = "todays_systems"

DEFINITION = {
	"key": KEY,
	"version": 1,
	"title": _lt("Today's systems"),
	"summary": _lt("The programs you use today and what is good about them."),
	"intro": _lt("Which programs do you work with today, and what do you like about them? What works well today should not get worse with ERPNext."),
	"questions": [
		{"key": "programs", "type": "table", "required": True,
			"label": _lt("The programs you use today"),
			"help": _lt("One row per program, spreadsheets included."),
			"add_label": _lt("Add another program"),
			"columns": [
				{"key": "program", "type": "text", "required": True, "max_length": 140, "label": _lt("Program")},
				{"key": "used_for", "type": "text", "max_length": 200, "label": _lt("Used for, e.g. invoices, stock")},
				{"key": "good", "type": "text", "max_length": 500,
					"label": _lt("What is good about it, what must not get worse?")},
			]},
		{"key": "keeps_running", "type": "text", "max_length": 500,
			"label": _lt("Which of your programs must keep running next to ERPNext?")},
		{"key": "satisfaction", "type": "scale",
			"label": _lt("How satisfied are you with your systems today overall?"),
			"help": _lt("1 = not satisfied, 5 = very satisfied")},
	],
}

register(DEFINITION)
