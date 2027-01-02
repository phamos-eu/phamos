# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The quiz (#2571): every two weeks one past project is put to the whole company.

A daily job closes the rounds that are over and opens the next one, while both switches in Configurator Settings are
on. Taking part is voluntary: nothing in here tells anybody who did or didn't estimate. Who worked on the project is
left out, they know the answer. The page is phamos/api/personal_estimates.py.
"""

import frappe
from frappe import _
from frappe.query_builder.functions import Sum
from frappe.utils import add_days, cint, flt, getdate, now_datetime

from phamos.configurator.doctype.estimate_round.estimate_round import PAST
from phamos.configurator.estimates import CONFIGURATION, ESTIMATE, ROUND, estimates_enabled
from phamos.configurator.estimators import TEAM

SETTINGS = "Configurator Settings"
PAGE = "/personal-cockpit/estimates"
REMIND_DAYS = 3  # days before the end

# Translated for each person in notify().
OPENED = "A past project is waiting for your estimate."
REMINDER = "The round ends soon: how many hours did this project take?"
NONE_LEFT = "No past project is left to estimate. A project needs a start date and the date each module went live."


def rounds_enabled():
	return estimates_enabled() and bool(cint(frappe.db.get_single_value(SETTINGS, "estimate_rounds_enabled")))


def daily():
	"""Scheduled every day (hooks.py)."""
	if not rounds_enabled():
		return
	now = now_datetime()
	frappe.db.set_value(ROUND, {"status": "Open", "closes_on": ["<=", now]}, "status", "Closed")
	current = frappe.get_all(ROUND, filters={"kind": PAST, "status": "Open", "configuration": ["is", "set"]},
		fields=["name", "configuration", "opened_on", "closes_on", "reminded"])
	if not current:
		open_next()
	for round_ in current:
		# not on the day it opened, when a round is shorter than the reminder
		if not round_.reminded and add_days(round_.closes_on, -REMIND_DAYS) <= now and round_.opened_on <= add_days(now, -1):
			remind(round_)


# --- the next project ---------------------------------------------------------------------------------------------


def open_next():
	"""Open a round on the next past project and tell everyone; without one, tell the Implementation team once."""
	configuration = next_project()
	if not configuration:
		if not cint(frappe.db.get_single_value(SETTINGS, "estimate_rounds_ran_out")):
			frappe.db.set_single_value(SETTINGS, "estimate_rounds_ran_out", 1)
			notify(_team(), NONE_LEFT, CONFIGURATION, None, "/app/implementation-configuration")
		return None
	round_ = frappe.get_doc({"doctype": ROUND, "configuration": configuration}).insert(ignore_permissions=True)
	frappe.db.set_single_value(SETTINGS, "estimate_rounds_ran_out", 0)
	notify(employees(), OPENED, ROUND, round_.name, PAGE)
	return round_.name


def next_project():
	"""The oldest configuration of a past project that can be compared and was never put to anyone, or None."""
	used = frappe.get_all(ROUND, filters={"configuration": ["is", "set"]}, pluck="configuration")
	for row in frappe.get_all(CONFIGURATION, filters={"implementation": ["is", "set"], "start_date": ["is", "set"],
			"name": ["not in", used or [""]]}, pluck="name", order_by="creation asc, name asc"):
		if real_hours(frappe.get_doc(CONFIGURATION, row)):
			return row
	return None


def went_live_on(doc):
	"""The day the last module went live, or None while the date of any module is missing."""
	dates = [getdate(row.went_live_on) if row.went_live_on else None for row in doc.modules]
	return max(dates) if dates and all(dates) else None


def real_hours(doc):
	"""The booked hours of a past project, from its start to the day its last module went live. None without the dates."""
	end = went_live_on(doc)
	if not (doc.implementation and doc.start_date and end):
		return None
	record, project = frappe.qb.DocType("Timesheet Record"), frappe.qb.DocType("Project")
	[(seconds,)] = (
		frappe.qb.from_(record).join(project).on(project.name == record.project)
		.select(Sum(record.actual_time))
		.where(project.custom_implementation == doc.implementation)
		.where(record.docstatus == 1)
		.where(record.from_time >= getdate(doc.start_date))
		.where(record.from_time < add_days(end, 1))
	).run()
	return flt(seconds) / 3600


def worked_on(configuration, user):
	"""Whether the user booked time on the project a configuration describes, drafts included."""
	implementation = frappe.db.get_value(CONFIGURATION, configuration, "implementation")
	mine = frappe.get_all("Employee", filters={"user_id": user}, pluck="name") if user else []
	if not (implementation and mine):
		return False
	projects = frappe.get_all("Project", filters={"custom_implementation": implementation}, pluck="name")
	return bool(projects and frappe.db.exists("Timesheet Record",
		{"project": ["in", projects], "employee": ["in", mine], "docstatus": ["<", 2]}))


# --- telling people -----------------------------------------------------------------------------------------------


def employees():
	"""The users of all active employees."""
	users = frappe.get_all("Employee", filters={"status": "Active", "user_id": ["is", "set"]}, pluck="user_id")
	return frappe.get_all("User", filters={"name": ["in", users or [""]], "enabled": 1}, pluck="name")


def _team():
	holders = frappe.get_all("Has Role", filters={"role": TEAM, "parenttype": "User"}, pluck="parent")
	return frappe.get_all("User", filters={"name": ["in", holders or [""]], "enabled": 1}, pluck="name")


def remind(round_):
	"""One reminder, to those who can still estimate. Only the person sees it."""
	answered = set(frappe.get_all(ESTIMATE, filters={"round": round_.name}, pluck="user"))
	notify([user for user in employees() if user not in answered and not worked_on(round_.configuration, user)],
		REMINDER, ROUND, round_.name, PAGE)
	frappe.db.set_value(ROUND, round_.name, "reminded", 1)


def notify(users, text, doctype, name, link):
	"""Tell people in their language. The text never says which project it is."""
	for user in users:
		frappe.get_doc({"doctype": "Notification Log", "type": "Alert", "for_user": user, "document_type": doctype,
			"document_name": name, "link": link, "subject": _(text, lang=frappe.db.get_value("User", user, "language")),
		}).insert(ignore_permissions=True)
