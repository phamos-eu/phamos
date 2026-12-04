# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Two demo sets for trying the engine before the real sets (#1788–#1792) exist. Loaded only when the site
config has "configurator_demo_followups": 1 (see SET_MODULES); never on production. Not translated on purpose."""

from phamos.configurator.followups import register

register({
	"key": "demo_basics", "version": 1, "minutes": 2,
	"title": "Demo: your ERP so far", "summary": "Two questions about today's system",
	"intro": "A demo set to try the follow-up page.",
	"questions": [
		{"key": "system", "type": "single", "required": True, "label": "What do you use today?",
			"options": [("excel", "Spreadsheets"), ("erp", "Another ERP"), ("none", "Nothing yet")]},
		{"key": "name", "type": "text", "required": True, "max_length": 140, "label": "Which one?",
			"show_if": {"system": "erp"}},
		{"key": "pains", "type": "multi", "label": "What bothers you most?",
			"options": [("speed", "It is slow"), ("double", "Typing things twice"), ("reports", "No reports")]},
	],
})

register({
	"key": "demo_modules", "version": 1, "minutes": 3,
	"title": "Demo: per module", "summary": "One question per chosen module",
	"intro": "A demo set with one block per module, four modules per part.",
	"blocks": {"items": "modules", "questions": [
		{"key": "urgency", "type": "scale", "required": True, "label": "How urgent is this module? (1 = later, 5 = now)"},
	]},
	"questions": [{"key": "it", "type": "yesno", "label": "Do you have your own IT people?"}],
})
