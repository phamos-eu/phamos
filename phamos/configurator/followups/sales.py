# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""What Sales can do with a configuration's follow-up chain (#1793), from Desk and the Sales Cockpit.

- **Send now** (Planned / Paused): sends at once, the stop rules and a paused chain still apply.
- **Skip** (open): the set is Skipped `by_sales`, its open parts too; the chain moves on; the ToDo is closed.
- **Resend** (Sent / Opened / Started): the invite again; it is the set's reminder, so at most `max_reminders`.
- **Ask again** (Completed): a new row of the same part, the next sequence, sent at once; the old row stays.
- **Pick reference** (reading set Skipped `no_matching_reference`): Sales sets a published reference, the row is
  sent, consent permitting; the ToDo is closed.
- **Pause / Resume chain** (`followups_paused` on the configuration): nothing is sent or reminded meanwhile.

Every action needs write permission on the configuration: a Sales User who may only read it gets PermissionError.
"""

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from phamos.configurator.followups import REFERENCE_SET, get_set
from phamos.configurator.followups import engine
from phamos.configurator.followups.engine import DOCTYPE, OPEN, WAITING

ACTIONS = ("send_now", "skip", "resend", "ask_again", "pick_reference")


def check_write(configuration):
	if not frappe.has_permission("Implementation Configuration", "write", doc=configuration):
		raise frappe.PermissionError(_("You may not change the follow-up questions of {0}.").format(configuration))


def available_actions(row):
	"""The actions that fit the row's status, for the buttons."""
	actions = []
	if row.status in ("Planned", "Paused"):
		actions.append("send_now")
	if row.status in OPEN:
		actions.append("skip")
	if row.status in WAITING:
		actions.append("resend")
	if row.status == "Completed" and row.question_set != engine.KICKOFF:
		actions.append("ask_again")
	if row.question_set == REFERENCE_SET and row.status == "Skipped" and row.skip_reason == "no_matching_reference":
		actions.append("pick_reference")
	return actions


def run(name, action, reference=None):
	"""Run `action` on the follow-up row `name`; returns the row it leaves to look at."""
	if action not in ACTIONS:
		frappe.throw(_("Unknown action."))
	# Lock the row: the scheduler or a second click at the same moment must wait, not act twice.
	frappe.db.get_value(DOCTYPE, name, "name", for_update=True)
	row = frappe.get_doc(DOCTYPE, name)
	check_write(row.configuration)
	if action not in available_actions(row):
		frappe.throw(_("This can't be done with follow-up questions in status {0}.").format(_(row.status)))
	return {"send_now": send_now, "skip": skip, "resend": resend, "ask_again": ask_again,
		"pick_reference": lambda row: pick_reference(row, reference)}[action](row)


def send_now(row):
	if not engine.send_invite(row):
		_cannot_send(row)
	return row


def _cannot_send(row):
	config = engine._config(row.configuration)
	row.reload()
	if cint(config.followups_paused):
		frappe.throw(_("The follow-up questions of this configuration are paused. Resume them first."))
	frappe.throw(_("These questions can't be sent: {0}.").format(
		_(row.status) + (f" ({row.skip_reason})" if row.skip_reason else "")))


def skip(row):
	"""The set is left out: this row and its other open parts. The chain moves on as after a completed set."""
	config = engine._config(row.configuration)
	for name in frappe.get_all(DOCTYPE, filters={"configuration": config.name, "question_set": row.question_set,
			"sequence": row.sequence, "status": ["in", OPEN]}, pluck="name"):
		engine._close(frappe.get_doc(DOCTYPE, name), "Skipped", "by_sales")
	row.reload()
	move_on(row, config)
	return row


def move_on(row, config):
	"""After a set ends without answers: the next remaining set, or the end of the chain when nothing is open."""
	if frappe.db.exists(DOCTYPE, {"configuration": config.name, "status": ["in", OPEN]}):
		return
	remaining = engine.remaining_sets(config)
	if remaining:
		engine.schedule_set(config, remaining[0], now=False)
	elif frappe.db.exists(DOCTYPE, {"configuration": config.name, "status": "Completed",
			"question_set": ["!=", engine.KICKOFF]}):
		engine.complete_chain(row, config)


def resend(row):
	"""The invite again, as the set's reminder: it counts against max_reminders, like the scheduler's."""
	config = engine._config(row.configuration)
	if cint(row.reminder_count) >= cint(engine.settings().max_reminders):
		frappe.throw(_("The reminder for these questions was already sent."))
	if engine._stopped(row, config):
		_cannot_send(row)
	if cint(config.followups_paused):
		_cannot_send(row)
	engine.send_mail(row, config, "invite")
	row.reminder_count = cint(row.reminder_count) + 1
	row.last_reminder_on = now_datetime()
	row.save(ignore_permissions=True)
	return row


def ask_again(row):
	"""A new row of the same part, sent at once. The old row and its answers stay as they are."""
	config = engine._config(row.configuration)
	if not get_set(row.question_set):
		frappe.throw(_("This question set no longer exists."))
	sequence = cint(frappe.db.get_value(DOCTYPE, {"configuration": config.name}, "sequence",
		order_by="sequence desc")) + 1
	new = engine._new_row(config, row.question_set, sequence, row.part, row.part_count)
	if row.reference:
		new.db_set("reference", row.reference)
	if not engine.send_invite(new):
		_cannot_send(new)
	return new


def pick_reference(row, reference):
	"""Sales picks the reference by hand after the picker found none; then the row is sent."""
	config = engine._config(row.configuration)
	if not cint(config.reference_consent):
		frappe.throw(_("The prospect has not agreed to receive customer references."))
	published, status = frappe.db.get_value("Implementation Web Profile", reference or "",
		["published", "implementation_status"]) or (0, None)
	if not (published and status != "Cancelled"):
		frappe.throw(_("Please pick a published customer reference."))
	engine._close_todo(row)
	row.update({"reference": reference, "status": "Planned", "skip_reason": None, "scheduled_on": None})
	row.save(ignore_permissions=True)
	if not engine.send_invite(row):
		_cannot_send(row)
	return row


def set_paused(configuration, paused):
	"""Pause or resume the whole chain. On resume, what fell due meanwhile goes out with the next daily run."""
	check_write(configuration)
	frappe.db.set_value("Implementation Configuration", configuration, "followups_paused", 1 if cint(paused) else 0)
	return bool(cint(paused))
