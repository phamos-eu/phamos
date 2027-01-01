# Copyright (c) 2026, phamos GmbH and contributors
# For license information, please see license.txt

"""Chats with the people selected on the Ophice map (#2467).

"Chat" in the dialog of one or several people opens the chat with exactly the people selected, in a
floating chat box over the map, without walking there:

- one person: our direct message (Raven makes it if it does not exist yet);
- several: the newest Private channel whose members are exactly me and them; none yet: a new one,
  named after the people. "New chat" always makes another one, for a separate topic.

Raven decides who may read: the box shows any channel I may read in Raven, with its threads.
Guests and people without Raven are left out of a chat, and named.

Messages in a DM or Private channel (and their threads) are sent live to the boxes of the members;
an open channel's box catches up by polling.
"""

import re
import unicodedata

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
		if len(skipped) == 1:
			frappe.throw(_("{0} can't chat: no Raven access.").format(skipped[0]))
		frappe.throw(_("None of them can chat in Raven."))
	return people, skipped


def _require_raven():
	me = _raven_user(frappe.session.user)
	if not me:
		frappe.throw(_("You can't chat: no Raven access."))
	return me


def _exact_channel(members):
	"""The newest Private group channel whose members are exactly `members` (raven users).

	Never a record's chat (Issue, Task, Team, cockpit …): others may join it later and read all."""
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
		.where(channel.linked_doctype.isnull() | (channel.linked_doctype == ""))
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
	# readable in the description, which the map shows. ASCII only: the name is part of the address.
	ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
	base = re.sub(r"[^a-z0-9]+", "-", ascii_title.lower())[:60].strip("-") or "chat"
	slug, number = base, 1
	# Raven's record name is "<workspace>-<name>", lower case with dashes; a renamed channel can still hold it.
	prefix = workspace.lower().replace(" ", "-")
	while frappe.db.exists(
		"Raven Channel", {"channel_name": slug, "workspace": workspace}
	) or frappe.db.exists("Raven Channel", f"{prefix}-{slug}"):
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
	"""A chat's latest messages (oldest first), its people, and where it is in Raven.

	Shown in the box = read: a member's last visit moves to now, as opening it in Raven does, so
	unread numbers (#2468, #2469) clear. Reading never joins a channel."""
	_require_user()
	_require_readable(channel)
	data = _chat(channel, [])
	data["messages"] = channels._messages(channel)
	_mark_read(channel)
	return data


def _mark_read(channel):
	member = _my_membership(channel)
	if member:
		frappe.db.set_value(
			"Raven Channel Member", member, "last_visit", frappe.utils.now(), update_modified=False
		)
		# Frappe commits only POST-like requests; a GET of get_chat must keep the read too. A flag,
		# not frappe.db.commit(), so tests stay inside their transaction.
		frappe.local.flags.commit = True


def _my_membership(channel):
	me = _raven_user(frappe.session.user)
	return me and frappe.db.get_value("Raven Channel Member", {"channel_id": channel, "user_id": me}, "name")


@frappe.whitelist(methods=["POST"])
def send_chat_message(channel, text, reply_to=None, mentions=None):
	"""Write in a chat I may read; `reply_to` quotes a message of it, `mentions` tags people (#2476)."""
	_require_user()
	_require_readable(channel)
	text = channels._clean_text(text)
	reply_to = channels._check_reply_to(channel, reply_to)
	channels._join(channel)
	return channels._row(
		channels._post(channel, text, mentions=channels._mention_readers(channel, mentions), reply_to=reply_to)
	)


@frappe.whitelist(methods=["POST"])
def react_chat_message(message, emoji):
	"""Give or take back my reaction on a message of a chat I may read, or of a thread in it (#2476)."""
	_require_user()
	_channel, main = channels._main_channel(message)
	if not main or not channels._can_read(main):
		frappe.throw(_("You can't read this chat."), frappe.PermissionError)
	return channels._react(message, emoji)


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
def send_chat_thread_reply(message, text, mentions=None):
	"""A reply in a message's thread; the first reply starts the thread, as in Raven."""
	_require_user()
	root = _chat_root(message)
	text = channels._clean_text(text)
	channels._join(root.channel_id)
	if not frappe.db.exists("Raven Channel", {"name": root.name, "is_thread": 1}):
		from raven.api.threads import create_thread

		create_thread(root.name)
	channels._join(root.name)
	return channels._row(channels._post(root.name, text, mentions=channels._mention_readers(root.channel_id, mentions)))


def _kind(channel):
	fields = ("is_thread", "is_direct_message", "type")
	values = frappe.get_cached_value("Raven Channel", channel, fields) if channel else None
	return frappe._dict(zip(fields, values, strict=True)) if values else None


def _main_chat(channel_id):
	"""(the chat, the thread or None) of a message in `channel_id`."""
	if frappe.get_cached_value("Raven Channel", channel_id, "is_thread"):
		return frappe.get_cached_value("Raven Message", channel_id, "channel_id"), channel_id
	return channel_id, None


def _live_members(channel):
	"""The people a DM or Private chat goes to live; none for open channels (they poll)."""
	# It runs on every Raven message of the site: cached reads (a channel's kind does not change).
	row = _kind(channel)
	if not row or not (row.is_direct_message or row.type == "Private"):
		return []
	members = frappe.get_all("Raven Channel Member", filters={"channel_id": channel}, pluck="user_id")
	return frappe.get_all("Raven User", filters={"name": ("in", members or [""]), "type": "User"}, pluck="user")


def chat_members(channel_id):
	"""Who gets the chat of a message in `channel_id` (maybe a thread) live in their chat box."""
	return _live_members(_main_chat(channel_id)[0])


def publish_message(doc):
	"""A message in a DM or Private channel (or a thread of one) to the chat boxes of its members.

	Called from the Raven Message hook of channel spaces; open channels are left to polling, so a
	message does not go to a whole workspace."""
	channel, thread = _main_chat(doc.channel_id)
	users = _live_members(channel)
	if not users:
		return
	payload = {"channel": channel, "thread": thread, "message": channels._row(doc)}
	for user in users:
		frappe.publish_realtime(EVENT_MESSAGE, payload, user=user, after_commit=True)


# --- Shared chats (#2468): every chat all of the people selected and I are in.

SHARED_SHOWN = 10
# Others beyond us shown as avatars on a row; the rest only counted.
OTHERS_SHOWN = 5


@frappe.whitelist()
def get_shared_chats(users, show_all=0):
	"""Every chat I share with all the people selected: "Only us" (members exactly me and them)
	and "Also with others" (more members). Same rules as the chat menu (`get_chat_options`): not
	threads, not archived, not encounter chats. With one person, our DM is the first "Only us" row.

	Each section: unread first, then newest message; at most SHARED_SHOWN unless `show_all`.
	Only chats I am a member of, so only chats I may read in Raven."""
	_require_user()
	me = _require_raven()
	people, skipped = _chat_people(users)
	us = {me, *people}
	member = frappe.qb.DocType("Raven Channel Member")
	channel = frappe.qb.DocType("Raven Channel")
	from frappe.query_builder import Case
	from frappe.query_builder.functions import Count, Sum

	in_us = Case().when(member.user_id.isin(list(us)), 1).else_(0)
	# Only my channels are looked at, not every membership of the site.
	mine = frappe.qb.DocType("Raven Channel Member").as_("mine")
	my_channels = frappe.qb.from_(mine).select(mine.channel_id).where(mine.user_id == me)
	rows = (
		frappe.qb.from_(member)
		.join(channel)
		.on(channel.name == member.channel_id)
		.select(
			channel.name,
			channel.channel_name,
			channel.channel_description,
			channel.workspace,
			channel.type,
			channel.last_message_timestamp,
			Count(member.user_id).as_("members"),
		)
		.where(member.channel_id.isin(my_channels))
		.where(channel.is_direct_message == 0)
		.where(channel.is_thread == 0)
		.where(channel.is_archived == 0)
		.where(channel.channel_name.not_like("encounter-%"))
		.groupby(
			channel.name,
			channel.channel_name,
			channel.channel_description,
			channel.workspace,
			channel.type,
			channel.last_message_timestamp,
		)
		.having(Sum(in_us) == len(us))
		.run(as_dict=True)
	)
	if len(people) == 1:
		dm_1, dm_2 = sorted((frappe.session.user, _user_of(people[0])), reverse=True)
		dm = frappe.db.get_value(
			"Raven Channel",
			{"is_direct_message": 1, "dm_user_1": dm_1, "dm_user_2": dm_2},
			["name", "channel_name", "channel_description", "workspace", "type", "last_message_timestamp"],
			as_dict=True,
		)
		if dm:
			rows.append(frappe._dict(dm, members=2, is_dm=1))
	unread = _unread([r.name for r in rows])
	others = _others([r.name for r in rows if r.members > len(us)], us)
	only_us, with_others = [], []
	for r in rows:
		row = _shared_row(r, unread.get(r.name, 0), others.get(r.name))
		(with_others if r.members > len(us) else only_us).append(row)
	return {
		"only_us": _first(only_us, show_all),
		"with_others": _first(with_others, show_all),
		"total_only_us": len(only_us),
		"total_with_others": len(with_others),
		"skipped": skipped,
	}


def _user_of(raven_user):
	return frappe.db.get_value("Raven User", raven_user, "user") or raven_user


def _first(rows, show_all):
	# Unread on top, then the newest message; a chat without messages last (sorts are stable).
	rows.sort(key=lambda r: r["_newest"], reverse=True)
	rows.sort(key=lambda r: r["unread"] == 0)
	for r in rows:
		del r["_newest"]
	return rows if frappe.utils.cint(show_all) else rows[:SHARED_SHOWN]


def _shared_row(r, unread, others):
	from phamos.api.issue_chat import channel_url
	from phamos.api.ophice import _as_instant

	is_dm = bool(r.get("is_dm"))
	return {
		"channel": r.name,
		"label": _label(frappe._dict(r, is_direct_message=is_dm)),
		"type": "DM" if is_dm else r.type,
		"last_message_at": _as_instant(r.last_message_timestamp),
		"unread": unread,
		"others": others or {"count": 0, "people": []},
		"url": f"/raven/dm-channel/{r.name}" if is_dm else channel_url(r.workspace, r.name),
		"_newest": str(r.last_message_timestamp or ""),
	}


def _unread(channel_ids):
	"""{channel: my unread messages}: not System, after my last visit (Raven's rule)."""
	if not channel_ids:
		return {}
	from frappe.query_builder.functions import Coalesce, Count

	me = _raven_user(frappe.session.user)
	member = frappe.qb.DocType("Raven Channel Member")
	message = frappe.qb.DocType("Raven Message")
	rows = (
		frappe.qb.from_(message)
		.join(member)
		.on((member.channel_id == message.channel_id) & (member.user_id == me))
		.select(message.channel_id, Count(message.name).as_("unread"))
		.where(message.channel_id.isin(channel_ids))
		.where(message.message_type != "System")
		.where(message.creation > Coalesce(member.last_visit, "2000-01-01"))
		.groupby(message.channel_id)
		.run(as_dict=True)
	)
	return {r.channel_id: r.unread for r in rows}


def _others(channel_ids, us):
	"""{channel: {count, people}} of the members beyond us (people: the first OTHERS_SHOWN)."""
	if not channel_ids:
		return {}
	rows = frappe.get_all(
		"Raven Channel Member",
		filters={"channel_id": ("in", channel_ids), "user_id": ("not in", list(us))},
		fields=["channel_id", "user_id"],
		order_by="creation asc",
	)
	names = {
		u.name: u
		for u in frappe.get_all(
			"Raven User",
			filters={"name": ("in", list({r.user_id for r in rows}) or [""])},
			fields=["name", "user", "full_name", "user_image"],
		)
	}
	result = {}
	for r in rows:
		entry = result.setdefault(r.channel_id, {"count": 0, "people": []})
		entry["count"] += 1
		u = names.get(r.user_id)
		if u and len(entry["people"]) < OTHERS_SHOWN:
			entry["people"].append({"user": u.user, "full_name": u.full_name, "user_image": u.user_image})
	return result
