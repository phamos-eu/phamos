# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Question set "Company facts" (#2327): the size of the business, as well-known ranges.

Employees and revenue fill the Lead's standard fields `no_of_employees` and `annual_revenue` where they are empty
(write_to), so no new fields. The employee options are the Lead's own Select options. The revenue ranges follow the
EU SME thresholds (2, 10 and 50 million turnover) plus the 1 and 5 million marks; each option stores the middle of
its range as its value, the number the Lead gets (the open-ended last range: its lower bound). Revenue is optional.

System users replaces "daily users" of "Processes and team" (#1790). The four weekly counts are asked always, not
tied to the chosen modules (PM, 2026-12-07). Offered to every prospect; not listed in `set_order`, so it comes last
in the recommended order. One part; the engine adds the closing AI question.
"""

from frappe import _lt

from phamos.configurator.followups import CONTEXT, register

KEY = "company_facts"

# Customers and suppliers; items have their own, larger ranges (PM, 2026-12-07).
PARTIES = [("up to 100", _lt("up to 100")), ("101-1000", _lt("101–1,000")), ("1001-10000", _lt("1,001–10,000")),
	("more than 10000", _lt("more than 10,000"))]
ITEMS = [("up to 1000", _lt("up to 1,000")), ("1001-10000", _lt("1,001–10,000")),
	("10001-100000", _lt("10,001–100,000")), ("more than 100000", _lt("more than 100,000"))]
PER_WEEK = [("0", "0"), ("1-10", _lt("1–10")), ("11-50", _lt("11–50")), ("51-200", _lt("51–200")),
	("201-1000", _lt("201–1,000")), ("more than 1000", _lt("more than 1,000"))]

DEFINITION = {
	"key": KEY,
	"version": 1,
	"title": _lt("Company facts"),
	"summary": _lt("The size of your business, in rough ranges."),
	"intro": _lt("A few quick questions about the size of your business. Rough ranges are enough."),
	"questions": [
		{"key": "employees", "type": "single", "required": True,
			"label": _lt("How many employees does your company have?"),
			"options": [("1-10", _lt("1–10")), ("11-50", _lt("11–50")), ("51-200", _lt("51–200")),
				("201-500", _lt("201–500")), ("501-1000", _lt("501–1,000")), ("1000+", _lt("more than 1,000"))],
			"write_to": ("Lead", "no_of_employees")},
		{"key": "revenue", "type": "single",
			"label": _lt("Annual revenue, roughly"),
			"help": _lt("Why we ask: the size of your business tells us which reference projects compare with yours. A rough range is enough, and you can skip it."),
			"options": [("500000", _lt("less than 1 million EUR")), ("1500000", _lt("1–2 million EUR")),
				("3500000", _lt("2–5 million EUR")), ("7500000", _lt("5–10 million EUR")),
				("30000000", _lt("10–50 million EUR")), ("50000000", _lt("more than 50 million EUR"))],
			"write_to": ("Lead", "annual_revenue")},
		{"key": "system_users", "type": "single", "required": True,
			"label": _lt("How many people will need their own login (system users)?"),
			"options": [("1-5", _lt("1–5")), ("6-20", _lt("6–20")), ("21-50", _lt("21–50")), ("51-100", _lt("51–100")),
				("more than 100", _lt("more than 100"))]},
		{"key": "customers", "type": "single", "label": _lt("How many active customers?"), "options": PARTIES},
		{"key": "suppliers", "type": "single", "label": _lt("How many active suppliers?"), "options": PARTIES},
		{"key": "items", "type": "single", "label": _lt("How many items (products, spare parts, services)?"),
			"options": ITEMS},
		{"key": "sales_orders_per_week", "type": "single", "label": _lt("Sales orders", context=CONTEXT),
			"heading": _lt("Per week, roughly: how many …"), "options": PER_WEEK},
		{"key": "deliveries_per_week", "type": "single", "label": _lt("Outgoing deliveries"), "options": PER_WEEK},
		{"key": "invoices_per_week", "type": "single", "label": _lt("Sales invoices", context=CONTEXT),
			"options": PER_WEEK},
		{"key": "purchase_orders_per_week", "type": "single", "label": _lt("Purchase orders", context=CONTEXT),
			"options": PER_WEEK},
	],
}

register(DEFINITION)
