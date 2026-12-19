# Copyright (c) 2026, phamos GmbH and contributors
# For license information, please see license.txt

"""Channel spaces on the Ophice map: a space of any kind can show a Raven channel, read and
written from the map. Standing in the space opens the channel's chat; in a space with a meeting
the channel is the meeting's chat.

Raven decides who may read and write: whoever cannot read a channel in Raven gets no chat on the
map either. Writing from the map makes the writer a member, as writing in Raven does.

Threads work as in Raven: a reply to a message goes into that message's thread (a channel of its
own, named after the message), started on the first reply.

Messages written in Raven itself show up on the map too: the Raven Message hook below publishes
them to the people who may read the channel.
"""

import frappe
from frappe import _
from frappe.utils import escape_html

from phamos.api import ophice
from phamos.api.ophice import _message_row, _require_user

EVENT_MESSAGE = "ophice_channel_message"
MESSAGES_SHOWN = 40
THREAD_SHOWN = 100
MAX_MESSAGE_LENGTH = 2000


def _channels():
	"""[(area, channel)] for every space with a Raven channel, oldest space first."""
	return [(a, a.raven_channel) for a in ophice._areas() if a.get("raven_channel")]


def _can_read(channel, user=None):
	if not frappe.db.exists("Raven Channel", channel):
		return False
	doc = frappe.get_cached_doc("Raven Channel", channel)
	return frappe.has_permission("Raven Channel", "read", doc=doc, user=user)


@frappe.whitelist()
def channel_choices():
	"""Raven channels a map editor can give a space: not DMs, threads or archived ones."""
	ophice._require_map_editor()
	return frappe.get_all(
		"Raven Channel",
		filters={"is_direct_message": 0, "is_thread": 0, "is_archived": 0},
		fields=["name", "channel_name", "type"],
		order_by="channel_name asc",
		limit=500,
	)


def _row(message, replies=0):
	row = _message_row(message)
	row["full_name"] = frappe.utils.get_fullname(row["owner"])
	row["replies"] = replies
	return row


def _reply_counts(names):
	"""{message: number of replies in its thread} for the messages that started a thread."""
	if not names:
		return {}
	rows = frappe.get_all(
		"Raven Message",
		filters={"channel_id": ("in", list(names)), "message_type": ("!=", "System")},
		fields=["channel_id", "count(name) as replies"],
		group_by="channel_id",
	)
	return {r.channel_id: r.replies for r in rows}


def _messages(channel, limit=MESSAGES_SHOWN):
	rows = frappe.get_all(
		"Raven Message",
		filters={"channel_id": channel, "message_type": ("!=", "System")},
		fields=["name", "owner", "text", "creation", "is_thread"],
		order_by="creation desc",
		limit=limit,
	)
	counts = _reply_counts([r.name for r in rows if r.is_thread])
	return [_row(r, counts.get(r.name, 0)) for r in reversed(rows)]


@frappe.whitelist()
def get_channel_spaces():
	"""Every space with a channel I may read, with its latest messages (oldest first)."""
	_require_user()
	spaces = []
	for area, channel in _channels():
		if not _can_read(channel):
			continue
		spaces.append(
			{
				"area": area.name,
				"title": area.title,
				"channel": channel,
				"channel_name": frappe.db.get_value("Raven Channel", channel, "channel_name"),
				"messages": _messages(channel),
			}
		)
	return spaces


def _clean_text(text):
	text = (text or "").strip()
	if not text:
		frappe.throw(_("Write something first."))
	if len(text) > MAX_MESSAGE_LENGTH:
		frappe.throw(_("A message can be at most {0} characters.").format(MAX_MESSAGE_LENGTH))
	return text


@frappe.whitelist(methods=["POST"])
def send_channel_message(area, text):
	_require_user()
	channel = next((ch for a, ch in _channels() if a.name == area), None)
	if not channel or not _can_read(channel):
		frappe.throw(_("This space has no chat."))
	text = _clean_text(text)
	_join(channel)
	return _row(_post(channel, text))


def _thread_root(message):
	"""The message a thread hangs on, if it is in a space's channel I may read."""
	root = frappe.db.get_value("Raven Message", message, ["name", "owner", "text", "creation", "channel_id"], as_dict=True)
	if not root or root.channel_id not in {ch for _a, ch in _channels()} or not _can_read(root.channel_id):
		frappe.throw(_("This message is not in a chat on the map."), frappe.PermissionError)
	return root


@frappe.whitelist()
def get_thread(message):
	"""A message and the replies in its thread (oldest first); no thread yet: no replies."""
	_require_user()
	root = _thread_root(message)
	thread = frappe.db.exists("Raven Channel", {"name": root.name, "is_thread": 1})
	replies = _messages(root.name, THREAD_SHOWN) if thread else []
	return {"root": _row(root, len(replies)), "messages": replies}


@frappe.whitelist(methods=["POST"])
def send_thread_reply(message, text):
	"""A reply in a message's thread; the first reply starts the thread, as in Raven."""
	_require_user()
	root = _thread_root(message)
	text = _clean_text(text)
	# Raven lets members of the main channel start a thread and join it.
	_join(root.channel_id)
	if not frappe.db.exists("Raven Channel", {"name": root.name, "is_thread": 1}):
		from raven.api.threads import create_thread

		create_thread(root.name)
	_join(root.name)
	return _row(_post(root.name, text))


def _join(channel):
	"""Make me a member before writing, as Raven does when one writes there (its rules decide)."""
	from raven.utils import is_channel_member

	if not is_channel_member(channel):
		frappe.get_doc({"doctype": "Raven Channel Member", "channel_id": channel, "user_id": frappe.session.user}).insert()


def _post(channel, text):
	# The hook below publishes it.
	return frappe.get_doc(
		{
			"doctype": "Raven Message",
			"channel_id": channel,
			"message_type": "Text",
			"text": "<p>{}</p>".format(escape_html(text).replace("\n", "<br>")),
		}
	).insert()


def _readers(channel):
	"""Who may read a channel in Raven: an open channel's workspace members, else its members."""
	row = frappe.db.get_value("Raven Channel", channel, ["type", "workspace"], as_dict=True)
	if row and row.type in ("Open", "Public"):
		from raven.utils import get_workspace_members

		return list(get_workspace_members(row.workspace))
	return frappe.get_all("Raven Channel Member", filters={"channel_id": channel}, pluck="user_id")


def on_raven_message(doc, method=None):
	"""Raven Message after_insert: a message in a space's channel, or in a thread of one, from the
	map or from Raven, to the maps of the people who may read that channel."""
	if doc.message_type == "System":
		return
	spaces = _channels()
	if not spaces:
		return
	channel, thread = doc.channel_id, None
	if frappe.db.get_value("Raven Channel", doc.channel_id, "is_thread"):
		# A thread is named after the message it hangs on.
		thread, channel = doc.channel_id, frappe.db.get_value("Raven Message", doc.channel_id, "channel_id")
	areas = [a for a, ch in spaces if ch == channel]
	if not areas:
		return
	readers = _readers(channel)
	row = _row(doc)
	for area in areas:
		payload = {"area": area.name, "thread": thread, "message": row}
		for user in readers:
			frappe.publish_realtime(EVENT_MESSAGE, payload, user=user, after_commit=True)
