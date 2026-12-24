# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The chat page of every cockpit (#2470): one set of endpoints, named by the cockpit's key in
phamos.cockpits.cockpit_chat.CHAT_COCKPITS. Each call checks that the user may use that cockpit's
chat; the chats with one person (our direct message, shared channels) then follow Raven's
membership."""

import functools

import frappe
from frappe import _

from phamos.cockpits import cockpit_chat as cc


def _require_chat(fn):
	"""Refuse the call unless the user may use the named cockpit's chat.

	functools.wraps keeps the signature, which frappe uses to pick the request arguments."""

	@functools.wraps(fn)
	def wrapper(cockpit, *args, **kwargs):
		if not cc.may_use(cockpit, frappe.session.user):
			frappe.throw(_("You may not use this chat."), frappe.PermissionError)
		return fn(cockpit, *args, **kwargs)

	return wrapper


@frappe.whitelist(methods=["POST"])
@_require_chat
def open_cockpit_chat(cockpit):
	"""Start or join the cockpit's chat; its latest messages and its people."""
	return cc.open_chat(cockpit)


@frappe.whitelist()
@_require_chat
def get_cockpit_chat_messages(cockpit):
	"""The cockpit chat's latest messages and people (the page catches up)."""
	return cc.get_messages(cockpit)


@frappe.whitelist(methods=["POST"])
@_require_chat
def send_cockpit_chat_message(cockpit, text, reply_to=None, mentions=None):
	"""Write in the chat; `reply_to` quotes a message of it, `mentions` (JSON list of users in the
	chat) tags them as Raven does (#2476)."""
	return cc.send_message(cockpit, text, reply_to=reply_to, mentions=mentions)


@frappe.whitelist(methods=["POST"])
@_require_chat
def react_cockpit_chat_message(cockpit, message, emoji):
	"""Give or take back my reaction (an emoji) on a message of the chat or of a thread in it."""
	return cc.react(cockpit, message, emoji)


@frappe.whitelist()
@_require_chat
def get_cockpit_chat_thread(cockpit, message):
	return cc.get_thread(cockpit, message)


@frappe.whitelist(methods=["POST"])
@_require_chat
def send_cockpit_chat_reply(cockpit, message, text, mentions=None):
	return cc.send_thread_reply(cockpit, message, text, mentions=mentions)


@frappe.whitelist()
@_require_chat
def get_cockpit_chat_person(cockpit, user):
	"""My chats with someone in the cockpit's chat: our direct message and the channels we share."""
	return cc.get_person_chats(cockpit, user)


@frappe.whitelist()
@_require_chat
def get_cockpit_chat_conversation(cockpit, channel):
	return cc.get_conversation(channel)


@frappe.whitelist(methods=["POST"])
@_require_chat
def send_cockpit_chat_conversation_message(cockpit, text, channel=None, user=None, reply_to=None, mentions=None):
	return cc.send_to_conversation(cockpit, text, channel=channel, user=user, reply_to=reply_to, mentions=mentions)


@frappe.whitelist(methods=["POST"])
@_require_chat
def react_cockpit_chat_conversation_message(cockpit, message, emoji):
	"""My reaction on a message of a chat with someone (the person window), or of a thread in it."""
	return cc.react_in_conversation(message, emoji)


@frappe.whitelist()
@_require_chat
def get_cockpit_chat_conversation_thread(cockpit, message):
	return cc.get_conversation_thread(message)


@frappe.whitelist(methods=["POST"])
@_require_chat
def send_cockpit_chat_conversation_reply(cockpit, message, text, mentions=None):
	return cc.send_conversation_reply(message, text, mentions=mentions)
