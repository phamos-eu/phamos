# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The cockpit chat: at most one private Raven channel per cockpit, about what the cockpit is for.

The channel is linked to the cockpit's department (Cockpit Settings), so `issue_chat.find_channel`
finds the one chat and never makes a second. Opening the cockpit's Chat page starts the chat or
joins it; only those who may open the cockpit may be in it (Raven lets any member add others to a
private channel, `team_chat.check_channel_member` refuses them).

The page shows the chat as Ophice does (bubbles, a click on a message unfolds its thread), with
Ophice's message helpers; messages written in Raven show up there too.

First cockpit: General Management. Another cockpit gets its chat with an entry in CHAT_COCKPITS,
five endpoints and a Chat item in its sidebar.
"""

import frappe
from frappe import _

from phamos.api import issue_chat
from phamos.api import ophice_channel as oc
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


def _title(key):
	return _("Chat of the {0} Cockpit").format(_(_cockpit(key)["label"]))


def _state(key, channel):
	return {
		"enabled": True,
		"title": _title(key),
		"channel": channel,
		"url": issue_chat.channel_url(frappe.db.get_value("Raven Channel", channel, "workspace"), channel),
		"messages": oc._messages(channel),
		"members": _members(channel),
	}


def _members(channel):
	"""The people in the chat (no bots), by name: their chips beside it, with their status as in
	Ophice (online, away or be right back) and whether I have a direct message with them."""
	from phamos.api import ophice

	raven_users = frappe.get_all("Raven Channel Member", filters={"channel_id": channel}, pluck="user_id")
	if not raven_users:
		return []
	people = frappe.get_all(
		"Raven User",
		filters={"name": ("in", raven_users), "type": "User"},
		fields=["user", "full_name", "user_image"],
	)
	# Online: on the Ophice map or in a cockpit (its heartbeat, as Ophice's people list reads it);
	# I am, looking at this page.
	online = {chip["user"] for chip in ophice._online()} | set(ophice._cockpits_now()) | {frappe.session.user}
	with_dm = _dm_partners()
	return sorted(
		(
			{
				"user": p.user,
				"full_name": p.full_name or p.user,
				"image": p.user_image or "",
				"online": p.user in online,
				"status": ophice._status_of(p.user),
				"has_dm": p.user in with_dm,
			}
			for p in people
		),
		key=lambda p: p["full_name"].lower(),
	)


def _dm_partners():
	"""The people I have a direct message with in Raven."""
	me = frappe.session.user
	rows = frappe.get_all(
		"Raven Channel",
		filters={"is_direct_message": 1},
		or_filters={"dm_user_1": me, "dm_user_2": me},
		fields=["dm_user_1", "dm_user_2"],
	)
	return {r.dm_user_2 if r.dm_user_1 == me else r.dm_user_1 for r in rows}


def get_direct_messages(key, user):
	"""My existing direct message with someone in the cockpit's chat: its latest messages (oldest
	first), or none. Read only; it opens in Raven to write."""
	channel = _channel(key)
	members = {m["user"] for m in _members(channel)}
	me = frappe.session.user
	if user not in members or user == me:
		frappe.throw(_("{0} is not in this chat.").format(frappe.utils.get_fullname(user)), frappe.PermissionError)
	dm_1, dm_2 = (me, user) if me > user else (user, me)
	dm = frappe.db.get_value(
		"Raven Channel", {"is_direct_message": 1, "dm_user_1": dm_1, "dm_user_2": dm_2}, ["name", "workspace"], as_dict=True
	)
	if not dm:
		return {"user": user, "full_name": frappe.utils.get_fullname(user), "channel": None, "messages": []}
	return {
		"user": user,
		"full_name": frappe.utils.get_fullname(user),
		"channel": dm.name,
		# a DM has no workspace; Raven opens it under any
		"url": issue_chat.channel_url(dm.workspace or frappe.db.get_value("Raven Channel", channel, "workspace"), dm.name),
		"messages": oc._messages(dm.name),
	}


def open_chat(key):
	"""Start the cockpit's chat or join it; with its latest messages (oldest first). The caller has
	checked that the user may open the cockpit."""
	if not issue_chat.is_enabled():
		return {"enabled": False}
	doc = frappe.get_doc(COCKPIT_CHAT, cockpit_department(key))
	channel = issue_chat.ensure_chat(doc, intro=_title(key), channel_name=f"{key}-cockpit")["channel_id"]
	return _state(key, channel)


def _channel(key):
	"""The cockpit's chat, if the user is in it (opening the page joins them)."""
	from raven.utils import is_channel_member

	issue_chat._require_enabled()
	channel = issue_chat.find_channel(COCKPIT_CHAT, cockpit_department(key))
	if not channel or not is_channel_member(channel.name):
		frappe.throw(_("Open the chat first."), frappe.PermissionError)
	return channel.name


def get_messages(key):
	"""The latest messages, for the page to catch up."""
	return _state(key, _channel(key))


def send_message(key, text):
	channel = _channel(key)
	return oc._row(oc._post(channel, oc._clean_text(text)))


def _thread_root(key, message):
	"""The message a thread hangs on, if it is in the cockpit's chat."""
	root = frappe.db.get_value(
		"Raven Message", message, ["name", "owner", "text", "creation", "channel_id", "message_type"], as_dict=True
	)
	if not root or root.channel_id != _channel(key):
		frappe.throw(_("This message is not in the cockpit's chat."), frappe.PermissionError)
	return root


def get_thread(key, message):
	"""A message and the replies in its thread (oldest first); no thread yet: no replies."""
	root = _thread_root(key, message)
	thread = frappe.db.exists("Raven Channel", {"name": root.name, "is_thread": 1})
	replies = oc._messages(root.name, oc.THREAD_SHOWN) if thread else []
	return {"root": oc._row(root, oc._reply_counts([root.name]).get(root.name, 0)), "messages": replies}


def send_thread_reply(key, message, text):
	"""A reply in a message's thread; the first reply starts the thread, as in Raven."""
	root = _thread_root(key, message)
	text = oc._clean_text(text)
	if not frappe.db.exists("Raven Channel", {"name": root.name, "is_thread": 1}):
		from raven.api.threads import create_thread

		create_thread(root.name)
	oc._join(root.name)
	return oc._row(oc._post(root.name, text))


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
