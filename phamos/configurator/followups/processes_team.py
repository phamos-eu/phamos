# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Question set "Processes and team in depth" (#1790): one block per chosen module, four per part.

It finds the real scope per module and the people behind it, which is where estimates go wrong. The blocks start
with the highest target level (ties: the more complex module first). IT support and the number of daily users
come after the blocks of the last part. The engine adds the closing AI question to every part.
"""

from frappe import _lt

from phamos.configurator.followups import register

KEY = "processes_team"

DEFINITION = {
	"key": KEY,
	"version": 1,
	"minutes": 3,
	"title": _lt("Processes and team in depth"),
	"summary": _lt("Per module: who owns it, what hurts, what must work on day one."),
	"intro": _lt("Three short questions per module you chose, a few modules at a time. A role is enough where we ask for a person."),
	"blocks": {"items": "modules", "order": "level", "questions": [
		{"key": "owner", "type": "text", "required": True, "max_length": 200,
			"label": _lt("Who owns this process today?"), "help": _lt("A role or a name.")},
		{"key": "pain", "type": "text", "max_length": 500,
			"label": _lt("What hurts most in this process today?")},
		{"key": "day_one", "type": "text", "max_length": 500,
			"label": _lt("What must this module do on day one? Anything that can wait?")},
	]},
	"questions": [
		{"key": "it_support", "type": "single", "required": True,
			"label": _lt("Who looks after your IT systems today?"),
			"options": [("In-house IT", _lt("In-house IT")), ("External partner", _lt("External partner")),
				("One person on the side", _lt("One person on the side")),
				("Nobody in particular", _lt("Nobody in particular"))]},
		{"key": "daily_users", "type": "single",
			"label": _lt("How many people will work in the new system every day?"),
			"options": [("1–5", "1–5"), ("6–20", "6–20"), ("21–50", "21–50"), ("> 50", _lt("More than 50"))]},
	],
}

register(DEFINITION)
