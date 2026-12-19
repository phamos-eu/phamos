# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Question set "Prior ERP experience" (#1788): one entry question, the details only after a Yes.

It helps Sales judge the implementation risk, the change-management effort and the coaching the customer will
need. Questions 2–11 cover the most recent project only (decision 2026-11-01). The engine adds the closing AI
question. Option values are plain English, so the answer rows read well in Desk and in the digest (#1793).
"""

from frappe import _lt

from phamos.configurator.followups import register

KEY = "prior_erp_experience"
# Questions 2–11 are shown only after a Yes to question 1.
AFTER_YES = {"implemented": "Yes"}

DEFINITION = {
	"key": KEY,
	"version": 1,
	"minutes": 3,
	"title": _lt("Prior ERP experience"),
	"summary": _lt("Your earlier ERP projects — what worked, what did not."),
	"intro": _lt("A few questions about ERP projects you have been through. If there were several, please answer for the most recent one."),
	"questions": [
		{"key": "implemented", "type": "single", "required": True,
			"label": _lt("Have you implemented an ERP system before?"),
			"options": [("Yes", _lt("Yes")), ("No", _lt("No")), ("Not sure", _lt("Not sure"))]},
		{"key": "implementations", "type": "single", "required": True, "show_if": AFTER_YES,
			"label": _lt("How many ERP implementations have you been through?"),
			"options": [("1", "1"), ("2", "2"), ("3 or more", _lt("3 or more"))]},
		{"key": "system", "type": "single", "required": True, "show_if": AFTER_YES,
			"label": _lt("Which system was the most recent?"),
			"options": [("ERPNext/Frappe", "ERPNext/Frappe"), ("SAP (B1/S4)", "SAP (B1/S4)"),
				("Microsoft Dynamics", "Microsoft Dynamics"), ("Odoo", "Odoo"), ("Sage", "Sage"), ("Lexware", "Lexware"),
				("DATEV-based", _lt("DATEV-based")), ("Other", _lt("Other"))]},
		{"key": "system_other", "type": "text", "max_length": 140, "show_if": {**AFTER_YES, "system": "Other"},
			"label": _lt("Which system?")},
		{"key": "went_live", "type": "single", "show_if": AFTER_YES,
			"label": _lt("How long ago did it go live?"),
			"options": [("< 1 year", _lt("Less than 1 year")), ("1–3 years", _lt("1–3 years")),
				("3–5 years", _lt("3–5 years")), ("> 5 years", _lt("More than 5 years")),
				("Never went live", _lt("It never went live"))]},
		{"key": "in_use", "type": "single", "show_if": AFTER_YES,
			"label": _lt("Is it still in use?"),
			"options": [("Yes", _lt("Yes")), ("No, replaced", _lt("No, replaced")),
				("No, abandoned", _lt("No, abandoned"))]},
		{"key": "role", "type": "single", "required": True, "show_if": AFTER_YES,
			"label": _lt("What was your role then?"),
			"options": [("Decision maker", _lt("Decision maker")), ("Project lead", _lt("Project lead")),
				("Key user", _lt("Key user")), ("End user", _lt("End user")),
				("External consultant", _lt("External consultant")), ("Not involved", _lt("Not involved"))]},
		{"key": "successful", "type": "single", "required": True, "show_if": AFTER_YES,
			"label": _lt("Was it successful?"),
			"options": [("Yes", _lt("Yes")), ("Partly", _lt("Partly")), ("No", _lt("No"))]},
		{"key": "went_well", "type": "text", "max_length": 1000, "show_if": AFTER_YES,
			"label": _lt("What went well?")},
		{"key": "went_wrong", "type": "text", "max_length": 1000, "show_if": AFTER_YES,
			"label": _lt("What went wrong, or what would you do differently?")},
		{"key": "duration", "type": "single", "show_if": AFTER_YES,
			"label": _lt("How long did the implementation take?"),
			"options": [("< 3 months", _lt("Less than 3 months")), ("3–6 months", _lt("3–6 months")),
				("6–12 months", _lt("6–12 months")), ("> 12 months", _lt("More than 12 months"))]},
		{"key": "implemented_by", "type": "single", "show_if": AFTER_YES,
			"label": _lt("Who implemented it?"),
			"options": [("In-house", _lt("In-house")), ("Partner", _lt("A partner")), ("Mix", _lt("A mix of both"))]},
		{"key": "daily_users", "type": "single", "required": True,
			"label": _lt("How many people in your company work with an ERP day to day?"),
			"options": [("None", _lt("None")), ("1–2", "1–2"), ("3–10", "3–10"), ("> 10", _lt("More than 10"))]},
	],
}

register(DEFINITION)
