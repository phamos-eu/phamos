# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Which Holiday List applies to whom, and when.

Up to version 15 it is one field on the Employee and one on the Company. HRMS 16 has Holiday List
Assignments instead, each valid from a date, so there is a list per year; the old fields stay on the
forms but nobody keeps them up to date. Read holiday lists through this module, not through the fields.
"""

import frappe
from frappe.utils import getdate

FIELDS = {"Employee": "holiday_list", "Company": "default_holiday_list"}


def assigned_lists(doctype, names, start, end):
	"""{name: [Holiday List, …]} of the Employees or Companies, for the lists in force between the two
	dates, oldest first. Without an own list a name is missing. An Employee's Company is not looked at."""
	names = [name for name in names if name]
	if not names:
		return {}
	if not frappe.db.exists("DocType", "Holiday List Assignment"):
		rows = frappe.get_all(doctype, filters={"name": ("in", names)}, fields=["name", f"{FIELDS[doctype]} as holiday_list"])
		return {row.name: [row.holiday_list] for row in rows if row.holiday_list}

	start, end = getdate(start), getdate(end)
	assignments = {}
	for row in frappe.get_all(
		"Holiday List Assignment",
		filters={"applicable_for": doctype, "assigned_to": ("in", names), "docstatus": 1},
		fields=["assigned_to", "holiday_list", "from_date"],
		order_by="from_date asc",
	):
		assignments.setdefault(row.assigned_to, []).append(row)
	lists = {}
	for name, rows in assignments.items():
		# As HRMS: a list applies until the next one starts, the first one also before its start.
		begun = [row for row in rows if getdate(row.from_date) <= start][-1:] or rows[:1]
		later = [row for row in rows if start < getdate(row.from_date) <= end and row is not begun[0]]
		lists[name] = list(dict.fromkeys(row.holiday_list for row in begun + later))
	return lists


def lists_in_force(company_of, start, end):
	"""{employee: [Holiday List, …]} for {employee: company}: the employee's own lists, else the company's."""
	own = assigned_lists("Employee", list(company_of), start, end)
	company = assigned_lists("Company", list({company_of[e] for e in company_of if e not in own}), start, end)
	return {employee: own.get(employee) or company.get(company_of[employee]) or [] for employee in company_of}


def employee_lists(employee, start=None, end=None):
	"""The Holiday Lists of one employee between two dates (today without dates), [] if there is none."""
	company = frappe.db.get_value("Employee", employee, "company")
	return lists_in_force({employee: company}, getdate(start), getdate(end or start))[employee]
