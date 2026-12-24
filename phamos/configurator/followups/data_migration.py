# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Question set "Data migration" (#1791): the legacy master data and transaction data to take over.

Split from the integrations (PM, 2026-12-04): integrations are the third-party apps ERPNext talks to, this set is
about the data in the old systems. Offered unless step 1 says "Nothing, we start fresh". One part; the engine adds
the closing AI question.
"""

from frappe import _lt

from phamos.configurator.followups import CONTEXT, register, step1_answers

KEY = "data_migration"
PAST_YEARS = {"transaction_data": "Past years"}

DEFINITION = {
	"key": KEY,
	"version": 1,
	"title": _lt("Data migration", context=CONTEXT),
	"summary": _lt("Which master and transaction data come over, and in what state."),
	"intro": _lt("A few questions about the data in your current systems: what should come over and what it looks like today."),
	"offered": lambda configuration: step1_answers(configuration).get("migration") != "none",
	"questions": [
		{"key": "sources", "type": "multi", "required": True,
			"label": _lt("Where does your data live today?"),
			"options": [("Old ERP or accounting software", _lt("Old ERP or accounting software")),
				("Spreadsheets", _lt("Spreadsheets", context=CONTEXT)), ("Webshop or other apps", _lt("Webshop or other apps")),
				("Paper", _lt("Paper", context=CONTEXT)), ("Other", _lt("Other", context=CONTEXT))]},
		{"key": "master_data", "type": "multi",
			"label": _lt("Which master data should come over?"),
			"options": [("Customers", _lt("Customers", context=CONTEXT)), ("Suppliers", _lt("Suppliers", context=CONTEXT)), ("Items", _lt("Items", context=CONTEXT)),
				("Prices", _lt("Prices", context=CONTEXT)), ("Bills of materials", _lt("Bills of materials", context=CONTEXT)),
				("Chart of accounts", _lt("Chart of accounts", context=CONTEXT)), ("Employees", _lt("Employees", context=CONTEXT))]},
		{"key": "data_quality", "type": "scale", "required": True,
			"label": _lt("How good is that master data today?"),
			"help": _lt("1 = poor, 5 = very good")},
		{"key": "data_problems", "type": "text", "max_length": 500,
			"label": _lt("What is wrong with it?")},
		{"key": "transaction_data", "type": "multi",
			"label": _lt("Which transaction data should come over?"),
			"options": [("None", _lt("None", context=CONTEXT)), ("Opening balances", _lt("Opening balances", context=CONTEXT)),
				("Open invoices", _lt("Open invoices", context=CONTEXT)), ("Open orders", _lt("Open orders", context=CONTEXT)),
				("Stock levels", _lt("Stock levels", context=CONTEXT)), ("Past years", _lt("Documents of past years"))]},
		{"key": "history_years", "type": "single", "show_if": PAST_YEARS,
			"label": _lt("How many past years?"),
			"options": [("Current year", _lt("Current year", context=CONTEXT)), ("2–3 years", _lt("2–3 years", context=CONTEXT)),
				("> 3 years", _lt("More than 3 years"))]},
		{"key": "export", "type": "single",
			"label": _lt("Can your old system export its data?"),
			"options": [("Files", _lt("Yes, as files (Excel, CSV)")), ("Interface", _lt("Yes, through an interface")),
				("Don't know", _lt("Don't know", context=CONTEXT)), ("No", _lt("No", context=CONTEXT))]},
		{"key": "migrated_before", "type": "single", "required": True,
			"label": _lt("Have you migrated data between systems before?"),
			"options": [("Yes, went well", _lt("Yes, it went well")), ("Yes, painful", _lt("Yes, it was painful")),
				("No", _lt("No", context=CONTEXT))]},
		{"key": "day_one_data", "type": "text", "max_length": 500,
			"label": _lt("What must be there on day one, and what can stay in the old system?")},
	],
}

register(DEFINITION)
