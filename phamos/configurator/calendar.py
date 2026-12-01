# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Working days for the follow-up mails (#1787).

A working day is not in the Company's default Holiday List (weekly offs included); without a list, Saturday
and Sunday are off. The sales contact is away on the days of their own Employee's Holiday List and of their
approved Leave Applications; the mails still go out, but say when they are back, and reminders wait.
"""

import datetime

import frappe
from frappe.utils import add_days, get_datetime, getdate

MAX_LOOKAHEAD = 370  # days: a year of holidays never blocks the search


def company_holidays(company=None):
	"""The holiday dates of the company's default Holiday List, or None when there is no list."""
	company = company or frappe.db.get_single_value("Configurator Settings", "company")
	holiday_list = company and frappe.db.get_value("Company", company, "default_holiday_list")
	if not holiday_list:
		return None
	return _holiday_dates(holiday_list)


def _holiday_dates(holiday_list):
	return {getdate(day) for day in frappe.get_all("Holiday", filters={"parent": holiday_list},
		pluck="holiday_date")}


def is_working_day(day, holidays=None):
	day = getdate(day)
	if holidays is None:
		return day.weekday() < 5
	return day not in holidays


def next_working_day(value, holidays=None):
	"""The same moment on the first working day from `value` on (the day itself if it is one)."""
	value = get_datetime(value)
	for _i in range(MAX_LOOKAHEAD):
		if is_working_day(value, holidays):
			return value
		value = value + datetime.timedelta(days=1)
	return value


def add_working_days(value, days, holidays=None):
	"""`value` moved by `days` working days, at the same time of day."""
	value = get_datetime(value)
	for _i in range(max(0, int(days or 0))):
		value = next_working_day(value + datetime.timedelta(days=1), holidays)
	return next_working_day(value, holidays)


def _employee(user):
	if not user or not frappe.db.exists("DocType", "Employee"):
		return None
	return frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, ["name", "holiday_list"],
		as_dict=True)


def _on_leave(employee, day):
	if not frappe.db.exists("DocType", "Leave Application"):
		return False
	return bool(frappe.db.exists("Leave Application", {"employee": employee, "docstatus": 1,
		"status": "Approved", "from_date": ["<=", day], "to_date": [">=", day]}))


def contact_back_on(user, day=None, holidays=None):
	"""None when `user` is in on `day` (today by default), else the first working day after their absence.

	Users without an Employee record count as always in."""
	employee = _employee(user)
	if not employee:
		return None
	own = _holiday_dates(employee.holiday_list) if employee.holiday_list else set()

	def away(date):
		return date in own or _on_leave(employee.name, date)

	day = getdate(day)
	if not away(day):
		return None
	for _i in range(MAX_LOOKAHEAD):
		day = add_days(day, 1)
		if is_working_day(day, holidays) and not away(day):
			return getdate(day)
	return None
