# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The cockpit chat: at most one private Raven channel per cockpit, about what the cockpit is for.

The channel is linked to the cockpit's department (Cockpit Settings), so `issue_chat.find_channel`
finds the one chat and never makes a second. People join by opening the cockpit's Chat page; only
those who may open the cockpit may join (Raven lets any member add others to a private channel).

First cockpit: General Management. Another cockpit gets its chat with an entry in CHAT_COCKPITS,
two endpoints and a Chat item in its sidebar.
"""

import frappe
from frappe import _

from phamos.api import issue_chat
from phamos.cockpits.settings import COCKPIT_SETTINGS

# Raven's link of a cockpit chat: the cockpit's department.
COCKPIT_CHAT = issue_chat.COCKPIT_CHAT

# Cockpit key → its department field in Cockpit Settings, its label, and who may open it
# (a function of the user).
CHAT_COCKPITS = {
	"general-management": {
		"label": "General Management",
		"department_field": "general_management_department",
		"can_open": "phamos.api.general_management_spa.can_open",
	},
}


def _cockpit(key):
	cockpit = CHAT_COCKPITS.get(key)
	if not cockpit:
		frappe.throw(_("This cockpit has no chat."))
	return cockpit


def cockpit_department(key):
	"""The department the cockpit's chat is linked to; refuses while none is set."""
	cockpit = _cockpit(key)
	department = frappe.db.get_single_value(COCKPIT_SETTINGS, cockpit["department_field"])
	if not department:
		frappe.throw(
			_("Set the {0} department in Cockpit Settings first.").format(_(cockpit["label"])),
			title=_("Chat unavailable"),
		)
	return department


def _department_doc(key, name):
	"""The cockpit's department; `name` must be it (the chat button sends the record name)."""
	department = cockpit_department(key)
	if name != department:
		frappe.throw(_("This is not the chat of this cockpit."), frappe.PermissionError)
	return frappe.get_doc(COCKPIT_CHAT, department)


def get_chat(key, name):
	"""Chat state of the cockpit's channel. The caller has checked that the user may open the cockpit."""
	return issue_chat.get_chat(_department_doc(key, name))


def ensure_chat(key, name):
	"""Create or join the cockpit's chat. The caller has checked that the user may open the cockpit."""
	return issue_chat.ensure_chat(
		_department_doc(key, name),
		intro=_("Chat of the {0} Cockpit").format(_(_cockpit(key)["label"])),
		channel_name=f"{key}-cockpit",
	)


def cockpits_of_department(department):
	"""The chat cockpits whose chat is linked to this department."""
	return [
		cockpit
		for cockpit in CHAT_COCKPITS.values()
		if frappe.db.get_single_value(COCKPIT_SETTINGS, cockpit["department_field"]) == department
	]


def may_join(department, user):
	"""Whether the user may be in the chat linked to this department: they may open its cockpit.
	A department no cockpit chat uses is not ours to guard (None)."""
	cockpits = cockpits_of_department(department)
	if not cockpits:
		return None
	return any(frappe.get_attr(cockpit["can_open"])(user) for cockpit in cockpits)
