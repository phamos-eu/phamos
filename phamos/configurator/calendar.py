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

from phamos.phamos.hr.holiday_lists import assigned_lists

MAX_LOOKAHEAD = 370  # days: a year of holidays never blocks the search


class Holidays(set):
	"""Holiday dates of a Holiday List and the period it covers. Outside the period Saturday and Sunday are off,
	so a list nobody renewed doesn't turn every weekend into working days."""

	def __init__(self, dates=(), start=None, end=None):
		super().__init__(dates)
		self.start, self.end = start, end

	def covers(self, day):
		return bool(self.start and self.end) and self.start <= day <= self.end


def company_holidays(company=None):
	"""The company's default Holiday List as Holidays, or None when there is no list."""
	company = company or frappe.db.get_single_value("Configurator Settings", "company")
	today = getdate()
	[holiday_list] = assigned_lists("Company", [company], today, today).get(company) or [None]
	if not holiday_list:
		return None
	start, end = frappe.db.get_value("Holiday List", holiday_list, ["from_date", "to_date"]) or (None, None)
	return Holidays(_holiday_dates(holiday_list), getdate(start) if start else None, getdate(end) if end else None)


def _holiday_dates(holiday_list):
	return {getdate(day) for day in frappe.get_all("Holiday", filters={"parent": holiday_list},
		pluck="holiday_date")}


def is_working_day(day, holidays=None):
	day = getdate(day)
	if holidays is None or (isinstance(holidays, Holidays) and not holidays.covers(day)):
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
	return frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "name")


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
	day = getdate(day)
	lists = assigned_lists("Employee", [employee], day, add_days(day, MAX_LOOKAHEAD)).get(employee, [])
	own = set().union(*map(_holiday_dates, lists))

	def away(date):
		return date in own or _on_leave(employee, date)

	if not away(day):
		return None
	for _i in range(MAX_LOOKAHEAD):
		day = add_days(day, 1)
		if is_working_day(day, holidays) and not away(day):
			return getdate(day)
	return None
