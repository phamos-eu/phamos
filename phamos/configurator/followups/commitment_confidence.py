# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Question set "Commitment, confidence and decision path" (#1789): the soft side of the prospect.

Is the budget real and approved, who decides and who else must agree, how the planned hours split by role, how
confident they are, what a late go-live means, what worries them most. Question 5 shows the step-1 hours per week
and does not force the roles to add up: a sum far off is itself a signal. The hard deadline fills the
Opportunity's expected closing date when that is still empty. The engine adds the closing AI question.
"""

from frappe import _lt

from phamos.configurator.followups import register

KEY = "commitment_confidence"
HOURS = {"type": "number", "required": True, "min": 0}

DEFINITION = {
	"key": KEY,
	"version": 1,
	"minutes": 4,
	"title": _lt("Commitment, confidence and decision path"),
	"summary": _lt("Budget, decisions and the time your team can give."),
	"intro": _lt("A few questions about budget, decisions and the time your team can give. There are no wrong answers: they help us plan the project with you realistically."),
	"questions": [
		{"key": "budget_approved", "type": "single", "required": True,
			"label": _lt("Is the budget for this project approved?"),
			"options": [("Approved", _lt("Yes, approved")), ("Requested", _lt("Requested, not yet approved")),
				("Not requested", _lt("Not yet requested")), ("No fixed budget", _lt("There is no fixed budget"))]},
		{"key": "budget_approver", "type": "text", "max_length": 200,
			"label": _lt("Who approves it?"), "help": _lt("A role or a name.")},
		{"key": "decision_maker", "type": "text", "required": True, "max_length": 200,
			"label": _lt("Who makes the final decision on the ERP project?")},
		{"key": "must_agree", "type": "text", "max_length": 500,
			"label": _lt("Who else must agree before you can start?")},
		{"key": "hours_project_lead", **HOURS, "label": _lt("Project lead (hours per week)"),
			"heading": _lt("You planned about {0} hours per week in your request. Who will give those hours?"),
			"heading_value": "planned_hours_per_week",
			"heading_without": _lt("Who will give the hours per week for this project?")},
		{"key": "hours_key_users", **HOURS, "label": _lt("Key users, all together (hours per week)")},
		{"key": "hours_it", **HOURS, "label": _lt("IT (hours per week)")},
		{"key": "hours_management", **HOURS, "label": _lt("Management (hours per week)")},
		{"key": "lead_time_freed", "type": "single",
			"label": _lt("Does your project lead have time freed up from the daily business for this?"),
			"options": [("Yes, formally", _lt("Yes, formally")), ("Partly", _lt("Partly")),
				("No, on top", _lt("No, on top of the daily work"))]},
		{"key": "adoption_confidence", "type": "scale", "required": True,
			"label": _lt("How confident are you that your team will adopt the new system?"),
			"help": _lt("1 = not confident, 5 = very confident")},
		{"key": "slip_impact", "type": "text", "max_length": 500,
			"label": _lt("If go-live slips by three months, what happens?")},
		{"key": "biggest_worry", "type": "text", "max_length": 500,
			"label": _lt("What is your biggest worry about this project?")},
		{"key": "hard_deadline", "type": "yesno",
			"label": _lt("Have you set a hard deadline (e.g. end of fiscal year, end of an old contract)?")},
		{"key": "deadline", "type": "date", "required": True, "show_if": {"hard_deadline": "Yes"},
			"label": _lt("Which date?"), "write_to": ("Opportunity", "expected_closing")},
	],
}

register(DEFINITION)
