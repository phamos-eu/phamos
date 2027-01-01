# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The configurator's step log (#2543): which stages visitors reach and how long they take.

One Configurator Step per stage a visitor leaves. A row must not lead back to a person, so it holds
- a code the page makes up when it opens and forgets when it closes, no user, no address, no answers
- the day, not the time of day: next to the time of a Lead, the time of a "Sent" row would name its session.
  For the same reason the row's name is random (Frappe's own "hash" names start with the time) and its
  owner is always Guest, also for staff.

Off until someone ticks "Step Log Enabled" in Configurator Settings. Old rows are deleted by Log Settings.
"""

import re

import frappe
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, get_datetime, nowdate

from phamos.configurator.web import has_access

DOCTYPE = "Configurator Step"

# Stage ids of spa_shared/configurator/screens.js and the names the rows carry (Select options), in order.
STAGES = {
	"A": "Start",
	"B": "Modules",
	"C": "Add-ons and apps",
	"D": "Hosting and support",
	"E": "Dates and priorities",
	"F": "What is special",
	"H": "Summary",
}
# How a stage ends (stepLog.js): on to a later one, back to an earlier one, page closed, answers sent to phamos.
OUTCOMES = ("Continued", "Went Back", "Left the Page", "Sent")
SESSION_CODE = re.compile(r"[0-9a-f]{32}")
# The page counts only the time it is visible; longer than this is a page somebody forgot.
MAX_SECONDS = 60 * 60


def step_log_enabled():
	return bool(cint(frappe.db.get_single_value("Configurator Settings", "step_log_enabled")))


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=120, seconds=60 * 60)
def log_step(session_code=None, stage=None, outcome=None, seconds=0, language=None):
	"""Store that a visitor left ``stage``. Anything the page would not send is dropped without an error:
	the visitor can't do anything about it, and an error could end up in a log with their address."""
	if not (step_log_enabled() and has_access()):
		return
	if not (
		isinstance(session_code, str)
		and SESSION_CODE.fullmatch(session_code)
		and isinstance(stage, str)
		and stage in STAGES
		and outcome in OUTCOMES
	):
		return
	day = nowdate()
	midnight = get_datetime(day)
	# db_insert: no version, no notification, and owner and times stay as set here.
	frappe.get_doc({
		"doctype": DOCTYPE,
		"name": frappe.generate_hash(length=16),
		"owner": "Guest",
		"modified_by": "Guest",
		"creation": midnight,
		"modified": midnight,
		"day": day,
		"session_code": session_code,
		"stage": STAGES[stage],
		"outcome": outcome,
		"seconds": max(0, min(cint(seconds), MAX_SECONDS)),
		"language": "de" if language == "de" else "en",
		"staff": int(frappe.session.user != "Guest"),
	}).db_insert()
