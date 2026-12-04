# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Question set "Commitment, confidence and decision path" (#1789): the soft side of the prospect.

Is the budget real and approved, who decides and who else must agree, how the planned hours split by role, how
confident they are, what a late go-live means, what worries them most.

Question 5 splits the hours per week by role. Below the roles is the total from step 1, editable: the roles must add
up to it, so the prospect corrects either side on this page (PM, 2026-12-04); a corrected total replaces the
configuration's planned hours. Question 10 takes several deadlines; the earliest fills the Opportunity's expected
closing date when that is still empty. The engine adds the closing AI question.
"""

from frappe import _lt

from phamos.configurator.followups import register

KEY = "commitment_confidence"
HOURS = {"type": "number", "required": True, "min": 0, "integer": True}  # whole hours: planned_hours_per_week is Int
ROLES = ("hours_project_lead", "hours_key_users", "hours_it", "hours_management")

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
			"heading": _lt("Who will give the hours per week for this project?")},
		{"key": "hours_key_users", **HOURS, "label": _lt("Key users, all together (hours per week)")},
		{"key": "hours_it", **HOURS, "label": _lt("IT (hours per week)")},
		{"key": "hours_management", **HOURS, "label": _lt("Management (hours per week)")},
		{"key": "hours_total", **HOURS, "label": _lt("All together (hours per week)"),
			"help": _lt("From your request. If it no longer fits, correct it here."),
			"default_from": "planned_hours_per_week", "write_to": ("Implementation Configuration", "planned_hours_per_week"),
			"sum_of": list(ROLES),
			"sum_message": _lt("The hours by role add up to {0}, but all together is {1}. Please correct one of them.")},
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
		{"key": "deadlines", "type": "table", "required": True, "show_if": {"hard_deadline": "Yes"},
			"label": _lt("Which dates?"), "add_label": _lt("Add another date"),
			"columns": [
				{"key": "date", "type": "date", "required": True, "label": _lt("Date")},
				{"key": "reason", "type": "text", "max_length": 140, "label": _lt("What happens then?")},
			],
			"write_to": ("Opportunity", "expected_closing")},
	],
}

register(DEFINITION)
