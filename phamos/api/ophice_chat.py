# Copyright (c) 2026, phamos GmbH and contributors
# For license information, please see license.txt

"""Chats with the people selected on the Ophice map (#2467).

"Chat" in the selection bar opens the chat with exactly the people selected, in a floating chat
box over the map, without walking there:

- one person: our direct message (Raven makes it if it does not exist yet);
- several: the newest Private channel whose members are exactly me and them; none yet: a new one,
  named after the people. "New chat" always makes another one, for a separate topic.

Raven decides who may read: the box shows any channel I may read in Raven, with its threads.
Guests and people without Raven are left out of a chat, and named.

Messages in a DM or Private channel (and their threads) are sent live to the boxes of the members;
an open channel's box catches up by polling.
"""

import frappe
from frappe import _

from phamos.api import ophice_channel as channels
from phamos.api.ophice import _require_user


EVENT_MESSAGE = "ophice_chat_message"
# A chat is named after its people: the first names, at most this many before "+N".
NAMES_IN_TITLE = 4


def _raven_user(user):
	"""The user's Raven User, if they can really chat: an enabled record **and** the Raven User
	role. A record can stay enabled after the role is gone (seen on dev.localhost); Raven then
	refuses to make or read their channels."""
	from phamos.api.issue_chat import _raven_user

	raven_user = _raven_user(user)
	if raven_user and (
		user == "Administrator"
		or frappe.db.exists("Has Role", {"parent": user, "parenttype": "User", "role": "Raven User"})
	):
		return raven_user
	return None


def _chat_people(users):
	"""(raven users of the people asked for, without me; full names of those left out).

	Left out: guests, users without (enabled) Raven, duplicates and me."""
	me = frappe.session.user
	if isinstance(users, str):
		users = frappe.parse_json(users)
	if not isinstance(users, list | tuple):
		frappe.throw(_("Choose the people to chat with."))
	people, skipped = [], []
	for user in dict.fromkeys(u for u in users if isinstance(u, str) and u and u != me):
		raven_user = _raven_user(user)
		if raven_user:
			people.append(raven_user)
		else:
			skipped.append(frappe.utils.get_fullname(user) if frappe.db.exists("User", user) else user)
	if not people:
		frappe.throw(_("None of them can chat in Raven."))
	return people, skipped


def _require_raven():
	me = _raven_user(frappe.session.user)
	if not me:
		frappe.throw(_("You can't chat: no Raven access."))
	return me


def _exact_channel(members):
	"""The newest Private group channel whose members are exactly `members` (raven users)."""
	member = frappe.qb.DocType("Raven Channel Member")
	channel = frappe.qb.DocType("Raven Channel")
	from frappe.query_builder import Case
	from frappe.query_builder.functions import Count, Sum

	in_set = Case().when(member.user_id.isin(list(members)), 1).else_(0)
	rows = (
		frappe.qb.from_(member)
		.join(channel)
		.on(channel.name == member.channel_id)
		.select(channel.name)
		.where(channel.type == "Private")
		.where(channel.is_direct_message == 0)
		.where(channel.is_thread == 0)
		.where(channel.is_archived == 0)
		.where(channel.channel_name.not_like("encounter-%"))
		.groupby(channel.name, channel.last_message_timestamp, channel.creation)
		.having(Count(member.user_id) == len(members))
		.having(Sum(in_set) == len(members))
		.orderby(channel.last_message_timestamp, order=frappe.qb.desc)
		.orderby(channel.creation, order=frappe.qb.desc)
		.limit(1)
		.run()
	)
	return rows[0][0] if rows else None


def chat_title(users):
	"""The people's first names, sorted, me last: "Anna, Ben, Wolfram" (more: "+N")."""
	me = frappe.session.user
	first = lambda u: (frappe.db.get_value("User", u, "first_name") or frappe.utils.get_fullname(u)).strip()  # noqa: E731
	names = sorted((first(u) for u in users if u != me), key=str.casefold)
	shown = names[:NAMES_IN_TITLE]
	more = len(names) - len(shown)
	title = ", ".join([*shown, first(me)])
	return f"{title} +{more}" if more else title


def _new_channel(people):
	"""A new Private channel with me and `people`, named after us."""
	from phamos.api.issue_chat import _ensure_members, _resolve_workspace

	me = frappe.session.user
	users = [frappe.db.get_value("Raven User", p, "user") or p for p in people]
	title = chat_title(users)
	workspace = _resolve_workspace()
	# Raven wants a unique name per workspace and makes it lower case with dashes; the title stays
	# readable in the description, which the map shows.
	base = frappe.scrub(title.replace(",", "")).replace("_", "-")[:60].strip("-") or "chat"
	slug, number = base, 1
	# Raven's record name is "<workspace>-<name>"; a renamed channel can still hold it.
	while frappe.db.exists(
		"Raven Channel", {"channel_name": slug, "workspace": workspace}
	) or frappe.db.exists("Raven Channel", f"{workspace}-{slug}"):
		number += 1
		slug = f"{base}-{number}"
	channel = frappe.get_doc(
		{
			"doctype": "Raven Channel",
			"channel_name": slug,
			"channel_description": title,
			"type": "Private",
			"workspace": workspace,
		}
	)
	channel.flags.do_not_add_member = True
	channel.insert(ignore_permissions=True)
	_ensure_members(channel, [me, *users], admin=me, silent=True)
	return channel.name


def _chat(channel_id, skipped):
	from phamos.api.issue_chat import channel_url

	row = frappe.db.get_value(
		"Raven Channel",
		channel_id,
		["name", "channel_name", "channel_description", "workspace", "is_direct_message", "type"],
		as_dict=True,
	)
	if row.is_direct_message:
		url = f"/raven/dm-channel/{row.name}"
	else:
		url = channel_url(row.workspace, row.name)
	return {
		"channel": row.name,
		"label": _label(row),
		"people": _members(row.name),
		"url": url,
		"skipped": skipped,
	}


def _label(row):
	if row.is_direct_message:
		me = frappe.session.user
		others = [u for u in _members(row.name) if u["user"] != me]
		return others[0]["full_name"] if others else frappe.utils.get_fullname(me)
	return (row.channel_description or row.channel_name or "").strip()[:80]


def _members(channel):
	"""[{user, full_name, user_image}] of a channel's members, me last."""
	raven_users = frappe.get_all("Raven Channel Member", filters={"channel_id": channel}, pluck="user_id")
	users = frappe.get_all(
		"Raven User",
		filters={"name": ("in", raven_users or [""])},
		fields=["user", "full_name", "user_image"],
	)
	me = frappe.session.user
	people = [
		{
			"user": u.user,
			"full_name": u.full_name or frappe.utils.get_fullname(u.user),
			"user_image": u.user_image,
		}
		for u in users
		if u.user
	]
	return sorted(people, key=lambda p: (p["user"] == me, (p["full_name"] or "").casefold()))


@frappe.whitelist(methods=["POST"])
def open_chat(users):
	"""The chat with exactly the people asked for (and me): our DM for one, else the newest
	Private channel of exactly us, made if missing."""
	_require_user()
	me = _require_raven()
	people, skipped = _chat_people(users)
	if len(people) == 1:
		from raven.api.raven_channel import create_direct_message_channel

		user = frappe.db.get_value("Raven User", people[0], "user") or people[0]
		return _chat(create_direct_message_channel(user), skipped)
	channel = _exact_channel({me, *people}) or _new_channel(people)
	return _chat(channel, skipped)


@frappe.whitelist(methods=["POST"])
def new_chat(users):
	"""Another chat with the same people: always a new Private channel (one person too)."""
	_require_user()
	_require_raven()
	people, skipped = _chat_people(users)
	return _chat(_new_channel(people), skipped)


def _require_readable(channel):
	if not channel or not channels._can_read(channel):
		frappe.throw(_("You can't read this chat."), frappe.PermissionError)
	return channel


@frappe.whitelist()
def get_chat(channel):
	"""A chat's latest messages (oldest first), its people, and where it is in Raven."""
	_require_user()
	_require_readable(channel)
	data = _chat(channel, [])
	data["messages"] = channels._messages(channel)
	return data


@frappe.whitelist(methods=["POST"])
def send_chat_message(channel, text):
	_require_user()
	_require_readable(channel)
	text = channels._clean_text(text)
	channels._join(channel)
	return channels._row(channels._post(channel, text))


def _chat_root(message):
	"""The message a thread hangs on, if I may read its chat."""
	root = frappe.db.get_value(
		"Raven Message",
		message,
		["name", "owner", "text", "creation", "channel_id", "message_type"],
		as_dict=True,
	)
	if not root or not channels._can_read(root.channel_id):
		frappe.throw(_("You can't read this chat."), frappe.PermissionError)
	return root


@frappe.whitelist()
def get_chat_thread(message):
	"""A message and the replies in its thread (oldest first); no thread yet: no replies."""
	_require_user()
	root = _chat_root(message)
	thread = frappe.db.exists("Raven Channel", {"name": root.name, "is_thread": 1})
	replies = channels._messages(root.name, channels.THREAD_SHOWN) if thread else []
	return {
		"root": channels._row(root, channels._reply_counts([root.name]).get(root.name, 0)),
		"messages": replies,
	}


@frappe.whitelist(methods=["POST"])
def send_chat_thread_reply(message, text):
	"""A reply in a message's thread; the first reply starts the thread, as in Raven."""
	_require_user()
	root = _chat_root(message)
	text = channels._clean_text(text)
	channels._join(root.channel_id)
	if not frappe.db.exists("Raven Channel", {"name": root.name, "is_thread": 1}):
		from raven.api.threads import create_thread

		create_thread(root.name)
	channels._join(root.name)
	return channels._row(channels._post(root.name, text))


def _kind(channel):
	if not channel or not frappe.db.exists("Raven Channel", channel):
		return None
	return frappe._dict(
		zip(
			("is_thread", "is_direct_message", "type"),
			frappe.get_cached_value("Raven Channel", channel, ["is_thread", "is_direct_message", "type"]),
			strict=True,
		)
	)


def publish_message(doc):
	"""A message in a DM or Private channel (or a thread of one) to the chat boxes of its members.

	Called from the Raven Message hook of channel spaces; open channels are left to polling, so a
	message does not go to a whole workspace."""
	# It runs on every Raven message of the site: cached reads (a channel's kind does not change).
	channel, thread = doc.channel_id, None
	row = _kind(channel)
	if not row:
		return
	if row.is_thread:
		thread, channel = channel, frappe.get_cached_value("Raven Message", channel, "channel_id")
		row = _kind(channel)
		if not row:
			return
	if not (row.is_direct_message or row.type == "Private"):
		return
	members = frappe.get_all("Raven Channel Member", filters={"channel_id": channel}, pluck="user_id")
	users = frappe.get_all(
		"Raven User", filters={"name": ("in", members or [""]), "type": "User"}, pluck="user"
	)
	payload = {"channel": channel, "thread": thread, "message": channels._row(doc)}
	for user in users:
		frappe.publish_realtime(EVENT_MESSAGE, payload, user=user, after_commit=True)
