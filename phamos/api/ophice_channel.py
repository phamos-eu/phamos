# Copyright (c) 2026, phamos GmbH and contributors
# For license information, please see license.txt

"""Channel spaces on the Ophice map: a space of any kind can show a Raven channel, read and
written from the map. Standing in the space opens the channel's chat; in a space with a meeting
the channel is the meeting's chat.

Both must allow it (#2442, #2418 Decision 7): you read and write an area's channel only if you may
enter the area and Raven lets you read the channel. An open area never widens Raven's rights. Writing from the map makes the writer a member, as writing in Raven does.

Threads work as in Raven: a reply to a message goes into that message's thread (a channel of its
own, named after the message), started on the first reply.

Messages written in Raven itself show up on the map too: the Raven Message hook below publishes
them to the people who may read the channel.
"""

import json
import random
import re
import time

import frappe
from frappe import _
from frappe.query_builder.functions import Count
from frappe.utils import escape_html

from phamos.api import ophice
from phamos.api import ophice_access as access
from phamos.api.ophice import _message_row, _require_user

EVENT_MESSAGE = "ophice_channel_message"
# A reaction given or taken back, on the map or in Raven (#2476): { message, reactions }.
EVENT_REACTED = "ophice_message_reacted"
MESSAGES_SHOWN = 40
THREAD_SHOWN = 100
MAX_MESSAGE_LENGTH = 2000
# The channels some space shows: the Raven hook runs on every message of the site, so it asks
# this small cached set first. Cleared when a space is saved or deleted; short-lived anyway.
CHANNELS_CACHE_KEY = "phamos:ophice:space_channels"
CHANNELS_CACHE_SECONDS = 300
# For trying it out (PM, 2026-12-20): with this site config on, the test chips (`ophice_dummies`)
# standing in a space answer Yes, No or Maybe to what someone writes there, in the channel or in a
# thread. Off everywhere else: they would write into real channels.
TEST_ANSWERS_CONF_KEY = "ophice_dummies_answer_in_channels"
# A test person thinks for a moment; several in a space do not answer at once.
TEST_ANSWER_DELAY = (0.5, 2.0)


def _channels():
	"""[(area, channel)] for every space with a Raven channel, oldest space first."""
	return [(a, a.raven_channel) for a in ophice._areas() if a.get("raven_channel")]


def _space_channels():
	"""{channel} of every space with one (cached)."""
	cached = frappe.cache().get_value(CHANNELS_CACHE_KEY)
	if cached is None:
		cached = sorted(set(frappe.get_all(ophice.AREA_DOCTYPE, filters={"raven_channel": ("is", "set")}, pluck="raven_channel")))
		frappe.cache().set_value(CHANNELS_CACHE_KEY, cached, expires_in_sec=CHANNELS_CACHE_SECONDS)
	return set(cached)


def clear_space_channels():
	frappe.cache().delete_value(CHANNELS_CACHE_KEY)


def _can_read(channel, user=None):
	if not frappe.db.exists("Raven Channel", channel):
		return False
	doc = frappe.get_cached_doc("Raven Channel", channel)
	return frappe.has_permission("Raven Channel", "read", doc=doc, user=user)


@frappe.whitelist()
def channel_choices(area=None):
	"""Raven channels a map editor can give a space (not DMs, threads or archived ones), and the
	channel the space has now (the map itself only knows that it has one)."""
	ophice._require_map_editor()
	channels = frappe.get_all(
		"Raven Channel",
		filters={"is_direct_message": 0, "is_thread": 0, "is_archived": 0},
		fields=["name", "channel_name", "type"],
		order_by="channel_name asc",
		limit=500,
	)
	current = frappe.db.get_value(ophice.AREA_DOCTYPE, area, "raven_channel") if area else None
	return {"channels": channels, "current": current or ""}


# Raven messages that are not text: a word for them, not an empty bubble.
NOT_TEXT = {"Image": "[Image]", "File": "[File]", "Poll": "[Poll]"}


def _row(message, replies=0, quotes=None):
	"""A message as the chats show it. `quotes`: {message: its row's quote} read for a whole list
	at once; without it, a reply reads the message it answers itself."""
	row = _message_row(message)
	if not row["text"] and message.get("message_type") in NOT_TEXT:
		row["text"] = _(NOT_TEXT[message.message_type])
	row["full_name"] = frappe.utils.get_fullname(row["owner"])
	row["replies"] = replies
	# Raven's reactions and replies (#2476), so the chats and Raven show the same.
	row["reactions"] = _reactions(message.get("message_reactions"))
	linked = message.get("linked_message")
	if linked:
		row["reply_to"] = (quotes if quotes is not None else _quotes([linked])).get(linked)
	return row


def _reactions(raw):
	"""Raven's message_reactions as [{emoji, count, users}], in the order they were first given.
	Custom (image) emoji are Raven's own; the chats leave them out."""
	try:
		reactions = json.loads(raw) if raw else {}
	except ValueError:
		return []
	return [
		{"emoji": r["reaction"], "count": r.get("count") or len(r.get("users") or []), "users": r.get("users") or []}
		for r in (reactions or {}).values()
		if isinstance(r, dict) and r.get("reaction") and not r.get("is_custom")
	]


QUOTE_LENGTH = 140


def _quotes(names):
	"""{message: {name, owner, full_name, text}} for the messages replies quote."""
	names = [n for n in set(names) if n]
	if not names:
		return {}
	rows = frappe.get_all("Raven Message", filters={"name": ("in", names)}, fields=["name", "owner", "text", "message_type"])
	quotes = {}
	for r in rows:
		text = _message_row(r)["text"] or _(NOT_TEXT.get(r.message_type, ""))
		quotes[r.name] = {
			"name": r.name,
			"owner": r.owner,
			"full_name": frappe.utils.get_fullname(r.owner),
			"text": text[:QUOTE_LENGTH],
		}
	return quotes


def _reply_counts(names):
	"""{message: number of replies in its thread} for the messages that started a thread."""
	if not names:
		return {}
	message = frappe.qb.DocType("Raven Message")
	rows = (
		frappe.qb.from_(message)
		.select(message.channel_id, Count(message.name))
		.where(message.channel_id.isin(list(names)) & (message.message_type != "System"))
		.groupby(message.channel_id)
	).run()
	return dict(rows)


def _messages(channel, limit=MESSAGES_SHOWN):
	rows = frappe.get_all(
		"Raven Message",
		filters={"channel_id": channel, "message_type": ("!=", "System")},
		fields=["name", "owner", "text", "creation", "is_thread", "message_type", "message_reactions", "linked_message"],
		order_by="creation desc",
		limit=limit,
	)
	counts = _reply_counts([r.name for r in rows if r.is_thread])
	quotes = _quotes([r.linked_message for r in rows])
	return [_row(r, counts.get(r.name, 0), quotes) for r in reversed(rows)]


@frappe.whitelist()
def get_channel_spaces():
	"""Every space with a channel I may read, with its latest messages (oldest first)."""
	from phamos.api.issue_chat import channel_url

	_require_user()
	spaces = []
	user = frappe.session.user
	for area, channel in _channels():
		if not access.may_enter(area, user) or not _can_read(channel):
			continue
		row = frappe.db.get_value("Raven Channel", channel, ["channel_name", "workspace"], as_dict=True)
		spaces.append(
			{
				"area": area.name,
				"title": area.title,
				"channel": channel,
				"channel_name": row.channel_name,
				"url": channel_url(row.workspace, channel),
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
def send_channel_message(area, text, reply_to=None, mentions=None):
	"""Write in a space's chat; `reply_to` quotes a message of it, `mentions` tags people (#2476)."""
	_require_user()
	space = next(((a, ch) for a, ch in _channels() if a.name == area), None)
	channel = space[1] if space and access.may_enter(space[0], frappe.session.user) else None
	if not channel or not _can_read(channel):
		frappe.throw(_("This space has no chat."))
	text = _clean_text(text)
	reply_to = _check_reply_to(channel, reply_to)
	_join(channel)
	return _row(_post(channel, text, mentions=_mention_readers(channel, mentions), reply_to=reply_to))


@frappe.whitelist(methods=["POST"])
def react_channel_message(message, emoji):
	"""Give or take back my reaction on a message of a space's chat, or of a thread in it (#2476)."""
	_require_user()
	_channel, main = _main_channel(message)
	user = frappe.session.user
	if not main or main not in {ch for a, ch in _channels() if access.may_enter(a, user)} or not _can_read(main):
		frappe.throw(_("This message is not in a chat on the map."), frappe.PermissionError)
	return _react(message, emoji)


def _thread_root(message):
	"""The message a thread hangs on, if it is in a space's channel I may read."""
	root = frappe.db.get_value("Raven Message", message, ["name", "owner", "text", "creation", "channel_id", "message_type"], as_dict=True)
	# A channel some area I may enter shows (#2442).
	user = frappe.session.user
	mine = {ch for a, ch in _channels() if access.may_enter(a, user)}
	if not root or root.channel_id not in mine or not _can_read(root.channel_id):
		frappe.throw(_("This message is not in a chat on the map."), frappe.PermissionError)
	return root


@frappe.whitelist()
def get_thread(message):
	"""A message and the replies in its thread (oldest first); no thread yet: no replies."""
	_require_user()
	root = _thread_root(message)
	thread = frappe.db.exists("Raven Channel", {"name": root.name, "is_thread": 1})
	replies = _messages(root.name, THREAD_SHOWN) if thread else []
	return {"root": _row(root, _reply_counts([root.name]).get(root.name, 0)), "messages": replies}


@frappe.whitelist(methods=["POST"])
def send_thread_reply(message, text, mentions=None):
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
	return _row(_post(root.name, text, mentions=_mention_readers(root.channel_id, mentions)))


def _join(channel):
	"""Make me a member before writing, as Raven does when one writes there (its rules decide)."""
	from raven.utils import is_channel_member

	if not is_channel_member(channel):
		frappe.get_doc({"doctype": "Raven Channel Member", "channel_id": channel, "user_id": frappe.session.user}).insert()


def _post(channel, text, ignore_permissions=False, mentions=(), reply_to=None):
	"""Write a message. `mentions`: users whose "@Full Name" in the text becomes Raven's mention, so
	Raven notifies them (#2476). `reply_to`: a message of the same channel it answers, quoted as
	Raven quotes it."""
	# The hook below publishes it.
	doc = {
		"doctype": "Raven Message",
		"channel_id": channel,
		"message_type": "Text",
		"text": "<p>{}</p>".format(_with_mentions(escape_html(text), mentions).replace("\n", "<br>")),
	}
	if reply_to:
		# Raven checks that it is in the same channel and fills in the quote (replied_message_details).
		doc.update({"is_reply": 1, "linked_message": reply_to})
	return frappe.get_doc(doc).insert(ignore_permissions=ignore_permissions)


def _mention_readers(channel, mentions):
	"""The users of `mentions` (a list, or JSON of one) who may read the chat: only they are tagged
	(#2476). An open channel's readers are its workspace's people, as Raven has it."""
	users = frappe.parse_json(mentions) if isinstance(mentions, str) else mentions
	if not users:
		return []
	readers = set(_readers(channel))
	return [u for u in users if isinstance(u, str) and u in readers]


def _check_reply_to(channel, reply_to):
	"""A quoted reply answers a message of the same chat (Raven checks it too, with a vaguer error)."""
	if reply_to and frappe.db.get_value("Raven Message", reply_to, "channel_id") != channel:
		frappe.throw(_("The message quoted is not in this chat."), frappe.PermissionError)
	return reply_to or None


def _main_channel(message):
	"""(the message's channel, the chat it belongs to): a reply in a thread belongs to the chat of
	the message the thread hangs on. (None, None) for a message that is gone."""
	channel = frappe.db.get_value("Raven Message", message, "channel_id")
	if not channel:
		return None, None
	if frappe.get_cached_value("Raven Channel", channel, "is_thread"):
		return channel, frappe.db.get_value("Raven Message", channel, "channel_id")
	return channel, channel


# The emoji a reaction may be: one system emoji, maybe with a skin tone or joined (👍🏽, 👨‍💻).
MAX_REACTION_LENGTH = 12


def _react(message, emoji):
	"""Give or take back my reaction with Raven's own reactions (seen in Raven too, #2476); the
	caller has checked that I may read the message's chat. Returns its reactions."""
	emoji = (emoji or "").strip()
	if not emoji or len(emoji) > MAX_REACTION_LENGTH or any(c.isalnum() or c in "<>&\"'" for c in emoji):
		frappe.throw(_("Pick an emoji to react with."))
	channel, main = _main_channel(message)
	_join(main)
	if channel != main:
		_join(channel)  # a thread: Raven wants its readers in it
	from raven.api.reactions import react as raven_react

	raven_react(message, emoji)
	return _reactions(frappe.db.get_value("Raven Message", message, "message_reactions"))


def _with_mentions(markup, mentions):
	"""The escaped text with "@Full Name" of each mentioned user as Raven's mention span. One pass,
	the longest names first, so "@Ann Lee" is never taken for "@Ann"."""
	labels = {}
	for user in set(mentions or ()):
		labels.setdefault("@" + escape_html(frappe.utils.get_fullname(user)), user)
	if not labels:
		return markup
	pattern = "|".join(re.escape(at) for at in sorted(labels, key=len, reverse=True))

	def span(match):
		at = match.group(0)
		return '<span class="mention" data-type="userMention" data-id="{}" data-label="{}">{}</span>'.format(
			escape_html(labels[at]), at[1:], at
		)

	return re.sub(pattern, span, markup)


def on_channel_trash(doc, method=None):
	"""Raven Channel on_trash: spaces showing it just lose their chat, so deleting the channel in
	Raven is not blocked by the link (Frappe checks links after on_trash)."""
	if doc.is_thread or doc.is_direct_message:
		return
	for area in frappe.get_all(ophice.AREA_DOCTYPE, filters={"raven_channel": doc.name}, pluck="name"):
		frappe.db.set_value(ophice.AREA_DOCTYPE, area, "raven_channel", None, update_modified=False)
	clear_space_channels()


def _readers(channel):
	"""Who may read a channel in Raven: an open channel's workspace members, else its members."""
	row = frappe.db.get_value("Raven Channel", channel, ["type", "workspace"], as_dict=True)
	if row and row.type in ("Open", "Public"):
		from raven.utils import get_workspace_members

		return list(get_workspace_members(row.workspace))
	return frappe.get_all("Raven Channel Member", filters={"channel_id": channel}, pluck="user_id")


def on_raven_message(doc, method=None):
	"""Raven Message after_insert: a message in a space's channel, or in a thread of one, from the
	map or from Raven, to the maps of the people who may read that channel.

	It runs inside every Raven message of the site: it must never stop one from being sent."""
	if doc.message_type == "System":
		return
	try:
		_publish_message(doc)
	except Exception:
		frappe.log_error(title="Ophice: channel message not sent to the map")
	# Chats opened from a selection (#2467): DMs and Private channels, to their members' boxes.
	try:
		from phamos.api.ophice_chat import publish_message

		publish_message(doc)
	except Exception:
		frappe.log_error(title="Ophice: chat message not sent to the map")


def _space_of(channel_id):
	"""(the space channel, the thread or None) a message in `channel_id` belongs to, or (None, None)
	when it is in no space's chat."""
	channels = _space_channels()
	if not channels:
		return None, None
	channel, thread = channel_id, None
	if channel not in channels:
		# Maybe a reply in a thread of such a channel: a thread is named after its message.
		if not frappe.get_cached_value("Raven Channel", channel, "is_thread"):
			return None, None
		thread, channel = channel, frappe.db.get_value("Raven Message", channel, "channel_id")
		if channel not in channels:
			return None, None
	return channel, thread


def _space_readers(channel):
	"""Who sees a space channel's chat on the map: its readers who may enter one of its spaces."""
	areas = [a for a, ch in _channels() if ch == channel]
	readers = _readers(channel) if areas else []
	return {r for r in readers if any(access.may_enter(a, r) for a in areas)}


def _publish_message(doc):
	channel, thread = _space_of(doc.channel_id)
	if not channel:
		return
	areas = [a for a, ch in _channels() if ch == channel]
	if not areas:
		return
	readers = _readers(channel)
	row = _row(doc)
	for area in areas:
		payload = {"area": area.name, "thread": thread, "message": row}
		# Only to readers who may enter the area too (#2442).
		for user in (r for r in readers if access.may_enter(area, r)):
			frappe.publish_realtime(EVENT_MESSAGE, payload, user=user, after_commit=True)
	_ask_test_people(doc, areas, thread or channel)


def on_reaction_insert(doc, method=None):
	"""Raven Message Reaction after_insert: a reaction given, on the map or in Raven (#2476)."""
	publish_reactions(doc.message)


def on_reaction_delete(message_id):
	"""Raven's raven_message_reaction_after_delete hook: a reaction taken back (#2476)."""
	publish_reactions(message_id)


def publish_reactions(message_id):
	"""A message's reactions, live to the maps of those who get its chat live: the readers of a
	space's chat, the members of a DM or Private chat. Others catch up with the next load.

	Read from Raven's reaction rows, as Raven has not counted them into the message yet. It runs
	inside every reaction of the site: it must never stop one."""
	try:
		channel_id = frappe.db.get_value("Raven Message", message_id, "channel_id")
		if not channel_id:
			return
		users = set()
		space, _thread = _space_of(channel_id)
		if space:
			users |= _space_readers(space)
		from phamos.api.ophice_chat import chat_members

		users |= set(chat_members(channel_id))
		if not users:
			return
		rows = frappe.get_all(
			"Raven Message Reaction",
			filters={"message": message_id, "is_custom": 0},
			fields=["reaction", "owner"],
			order_by="creation asc",
		)
		reactions = {}
		for row in rows:
			r = reactions.setdefault(row.reaction, {"emoji": row.reaction, "count": 0, "users": []})
			r["users"].append(row.owner)
			r["count"] += 1
		payload = {"message": message_id, "reactions": list(reactions.values())}
		for user in users:
			frappe.publish_realtime(EVENT_REACTED, payload, user=user, after_commit=True)
	except Exception:
		frappe.log_error(title="Ophice: reaction not sent to the map")


def _ask_test_people(doc, areas, where):
	"""Test chips standing in the space answer a real person's message, where it was written."""
	if not frappe.conf.get(TEST_ANSWERS_CONF_KEY) or doc.owner in ophice._dummy_users():
		return
	from phamos.api import ophice_shapes as shapes

	chips = ophice._dummies(None)
	for dummy in {c["user"] for a in areas for c in chips if shapes.contains(a, c["x"] + 0.5, c["y"] + 0.5)}:
		frappe.enqueue(
			"phamos.api.ophice_channel.test_answer",
			queue="short",
			enqueue_after_commit=True,
			channel=where,
			dummy=dummy,
			delay=random.uniform(*TEST_ANSWER_DELAY),
		)


def test_answer(channel, dummy, delay=1.0):
	"""Background job: a test chip answers Yes, No or Maybe (only with the site config on)."""
	if not frappe.conf.get(TEST_ANSWERS_CONF_KEY) or dummy not in ophice._dummy_users():
		return
	time.sleep(delay)
	# A thread needs its writers in the thread and in its channel, as Raven wants them.
	main = frappe.db.get_value("Raven Message", channel, "channel_id") if frappe.get_cached_value(
		"Raven Channel", channel, "is_thread"
	) else None
	for joined in filter(None, (main, channel)):
		if not frappe.db.exists("Raven Channel Member", {"channel_id": joined, "user_id": dummy}):
			frappe.get_doc({"doctype": "Raven Channel Member", "channel_id": joined, "user_id": dummy}).insert(
				ignore_permissions=True
			)
	frappe.set_user(dummy)
	# A background job commits when it ends: no commit here (a test calling it directly stays
	# inside its rollback).
	_post(channel, random.choice((_("Yes"), _("No"), _("Maybe"))), ignore_permissions=True)
