# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The cockpit chat: at most one private Raven channel per cockpit, about what the cockpit is for.

The channel is linked to the cockpit's department (Cockpit Settings), so `issue_chat.find_channel`
finds the one chat and never makes a second. Opening the cockpit's Chat page starts the chat or
joins it; only those who may open the cockpit may be in it (Raven lets any member add others to a
private channel, `team_chat.check_channel_member` refuses them).

The page shows the chat as Ophice does (bubbles, a click on a message unfolds its thread), with
Ophice's message helpers; messages written in Raven show up there too.

Every cockpit's chat goes through the same endpoints (phamos.api.cockpit_chat), named by its key
in CHAT_COCKPITS. A department cockpit's chat is linked to its department (#2471, #2472); the
Team Cockpit shows the chat of the team it shows (#1978, #2474), whose people team_chat keeps in
step. Another cockpit gets its chat with an entry in CHAT_COCKPITS and a Chat item in its sidebar.
"""

import random
import re
import time

import frappe
from frappe import _

from phamos.api import issue_chat
from phamos.api import ophice_channel as oc
from phamos.cockpits.settings import COCKPIT_SETTINGS

# Raven's link of a cockpit chat: the cockpit's department.
COCKPIT_CHAT = issue_chat.COCKPIT_CHAT

TEAM_CHAT = issue_chat.TEAM_CHAT

# A cockpit that shows a channel picked in Cockpit Settings (the Personal Cockpit's Town Square,
# #2473) rather than one it makes for a record.
CHANNEL = "Raven Channel"

# A cockpit that shows one record of many, named in its key after a colon: the Implementation
# Cockpit's chat of the Implementation it shows, "implementation:<name>" (#2475).
IMPLEMENTATION_CHAT = issue_chat.IMPLEMENTATION_CHAT


def _department_cockpit(label, field, module):
	"""A department cockpit: its chat is linked to the department in Cockpit Settings. Its people
	are those with one of the cockpit's roles (`can_join_chat`), not everyone who can read Issues,
	so a department's chat (Human Resources!) stays among the department."""
	return {"label": label, "doctype": COCKPIT_CHAT, "department_field": field, "can_open": f"phamos.api.{module}.can_join_chat"}


# Cockpit key → its label, the record its chat is linked to (a Department from Cockpit Settings,
# or the Team the cockpit shows) and who may use it (a function of the user).
CHAT_COCKPITS = {
	"general-management": {
		"label": "General Management",
		"doctype": COCKPIT_CHAT,
		"department_field": "general_management_department",
		"can_open": "phamos.api.general_management_spa.can_open",
	},
	"sales": _department_cockpit("Sales", "sales_department", "sales_spa"),
	"human-resources": _department_cockpit("Human Resources", "human_resources_department", "human_resources_spa"),
	"accounting": _department_cockpit("Accounting", "accounting_department", "accounting_spa"),
	"project-management": _department_cockpit("Project Management", "project_management_department", "project_management_spa"),
	"software-development": _department_cockpit(
		"Software Development", "software_development_department", "software_development_spa"
	),
	# A channel picked in Cockpit Settings, e.g. the Town Square, for everyone (#2473)
	"personal": {
		"label": "Personal",
		"doctype": CHANNEL,
		"channel_field": "personal_chat_channel",
		"can_open": "phamos.api.personal_cockpit.can_open_chat",
	},
	# The Implementation the cockpit shows: its key is "implementation:<name>" (#2475)
	"implementation": {
		"label": "Implementation",
		"doctype": IMPLEMENTATION_CHAT,
		"per_record": True,
		"can_open": "phamos.api.implementation_cockpit.can_open_chat",
	},
	# The team the Team Cockpit shows (the user's active team); its chat is the team chat of #1978.
	"team": {"label": "Team", "doctype": TEAM_CHAT, "can_open": "phamos.api.team_cockpit.can_open_chat"},
}


def _split(key):
	"""("implementation", "IMP-0001") for "implementation:IMP-0001"; (key, None) for the others."""
	base, _sep, record = (key or "").partition(":")
	return base, record or None


def _cockpit(key):
	base, record = _split(key)
	cockpit = CHAT_COCKPITS.get(base)
	# a per-record cockpit needs its record, the others take none
	if not cockpit or bool(cockpit.get("per_record")) != bool(record):
		frappe.throw(_("This cockpit has no chat."))
	return cockpit


def may_use(key, user):
	"""Whether `user` may use this cockpit's chat."""
	cockpit = _cockpit(key)
	if cockpit.get("per_record"):
		return bool(frappe.get_attr(cockpit["can_open"])(user, _split(key)[1]))
	return bool(frappe.get_attr(cockpit["can_open"])(user))


def _record(key):
	"""The record the cockpit's chat is linked to: its department, or the team it shows."""
	cockpit = _cockpit(key)
	if cockpit["doctype"] == TEAM_CHAT:
		from phamos.cockpits import teams

		return teams.require_active_team()
	if cockpit["doctype"] == CHANNEL:
		return linked_channel(key)
	if cockpit.get("per_record"):
		return _split(key)[1]
	return cockpit_department(key)


def linked_channel(key, throw=True):
	"""The channel picked for the cockpit in Cockpit Settings, while it is a live chat (not archived,
	not a direct message); else refuses, or None with throw=False."""
	name = frappe.db.get_single_value(COCKPIT_SETTINGS, _cockpit(key)["channel_field"])
	row = name and frappe.db.get_value(CHANNEL, name, ["is_archived", "is_direct_message"], as_dict=True)
	if row and not row.is_archived and not row.is_direct_message:
		return name
	if throw:
		frappe.throw(_("No chat is linked to this cockpit yet."))
	return None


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
	if _cockpit(key)["doctype"] == TEAM_CHAT:
		return _("Chat of team {0}").format(_record(key))
	if _cockpit(key)["doctype"] == CHANNEL:
		return frappe.db.get_value(CHANNEL, _record(key), "channel_name")
	if _cockpit(key)["doctype"] == IMPLEMENTATION_CHAT:
		return _("Chat of {0}").format(_record(key))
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


def open_chat(key):
	"""Start the cockpit's chat or join it; with its latest messages (oldest first). The caller has
	checked that the user may open the cockpit."""
	if not issue_chat.is_enabled():
		return {"enabled": False}
	doctype = _cockpit(key)["doctype"]
	if doctype == CHANNEL:
		# An existing channel: opening the page joins it, as Raven's "Join" does for an open one.
		channel = frappe.db.get_value(CHANNEL, _record(key), ["name", "workspace"], as_dict=True)
		issue_chat._ensure_members(channel, [frappe.session.user])
		return _state(key, channel.name)
	doc = frappe.get_doc(doctype, _record(key))
	if doctype == COCKPIT_CHAT:
		# A cockpit moved back to a department whose chat was archived (on_cockpit_settings_update):
		# the chat and its history come back.
		old = issue_chat.find_channel(COCKPIT_CHAT, doc.name)
		if old and old.is_archived:
			issue_chat._set_archived(old.name, False)
	if doctype == IMPLEMENTATION_CHAT:
		# One chat per Implementation (#2475); a closed one's chat is archived and stays so.
		existing = issue_chat.find_channel(IMPLEMENTATION_CHAT, doc.name)
		if existing and existing.is_archived:
			frappe.throw(_("The chat of a closed implementation is archived; it can be read in Raven."))
		name = "implementation-" + re.sub(r"[^a-z0-9]+", "-", doc.name.lower()).strip("-")
		channel = issue_chat.ensure_chat(doc, intro=_title(key), channel_name=name)["channel_id"]
	elif doctype == TEAM_CHAT:
		# The team chat of #1978, made and named as the team's chat button makes it.
		channel = issue_chat.ensure_chat(doc)["channel_id"]
	else:
		channel = issue_chat.ensure_chat(doc, intro=_title(key), channel_name=_channel_name(key, doc.name))["channel_id"]
	return _state(key, channel)


def _channel_name(key, department):
	"""The name of a new department chat: "<key>-cockpit", or with the department in it when an
	earlier department of the cockpit still holds that name (its chat is archived, not deleted:
	Raven names channels "<workspace>-<name>", so a second one would clash)."""
	name = f"{key}-cockpit"
	if frappe.db.exists("Raven Channel", {"channel_name": name, "is_direct_message": 0}):
		name = f"{name}-{re.sub(r'[^a-z0-9]+', '-', department.lower()).strip('-')}"
	return name


def _channel(key):
	"""The cockpit's chat, if the user is in it (opening the page joins them)."""
	from raven.utils import is_channel_member

	issue_chat._require_enabled()
	if _cockpit(key)["doctype"] == CHANNEL:
		channel = frappe._dict(name=_record(key))
	else:
		channel = issue_chat.find_channel(_cockpit(key)["doctype"], _record(key))
	if not channel or not is_channel_member(channel.name):
		frappe.throw(_("Open the chat first."), frappe.PermissionError)
	return channel.name


def get_messages(key):
	"""The latest messages, for the page to catch up."""
	return _state(key, _channel(key))


def send_message(key, text, reply_to=None, mentions=None):
	"""A message in the cockpit's chat; `reply_to` a message of it to quote, `mentions` people in it
	(#2476)."""
	channel = _channel(key)
	if reply_to and frappe.db.get_value("Raven Message", reply_to, "channel_id") != channel:
		frappe.throw(_("This message is not in the cockpit's chat."), frappe.PermissionError)
	return oc._row(oc._post(channel, oc._clean_text(text), mentions=_mentions(channel, mentions), reply_to=reply_to))


def _mentions(channel, mentions):
	"""The users of `mentions` (a list, or JSON of one) who are in the chat: only they are tagged."""
	users = frappe.parse_json(mentions) if isinstance(mentions, str) else mentions
	if not users:
		return []
	members = set(frappe.get_all("Raven Channel Member", filters={"channel_id": channel}, pluck="user_id"))
	return [u for u in users if isinstance(u, str) and u in members]


# The emoji a reaction may be: one system emoji, maybe with a skin tone or joined (👍🏽, 👨‍💻).
MAX_REACTION_LENGTH = 12


def react(key, message, emoji):
	"""Give or take back my reaction on a message of the cockpit's chat or of a thread in it, with
	Raven's own reactions (seen in Raven too, #2476). Returns the message's reactions."""
	channel = _channel(key)
	row = frappe.db.get_value("Raven Message", message, ["channel_id"], as_dict=True)
	root_channel = row and (
		row.channel_id if row.channel_id == channel else frappe.db.get_value("Raven Message", row.channel_id, "channel_id")
	)
	if root_channel != channel:
		frappe.throw(_("This message is not in the cockpit's chat."), frappe.PermissionError)
	emoji = (emoji or "").strip()
	if not emoji or len(emoji) > MAX_REACTION_LENGTH or any(c.isalnum() or c in "<>&\"'" for c in emoji):
		frappe.throw(_("Pick an emoji to react with."))
	if row.channel_id != channel:
		oc._join(row.channel_id)  # a thread: Raven wants its readers in it
	from raven.api.reactions import react as raven_react

	raven_react(message, emoji)
	return oc._reactions(frappe.db.get_value("Raven Message", message, "message_reactions"))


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


def send_thread_reply(key, message, text, mentions=None):
	"""A reply in a message's thread; the first reply starts the thread, as in Raven."""
	root = _thread_root(key, message)
	text = oc._clean_text(text)
	if not frappe.db.exists("Raven Channel", {"name": root.name, "is_thread": 1}):
		from raven.api.threads import create_thread

		create_thread(root.name)
	oc._join(root.name)
	# Raven adds the people mentioned to the thread when they are in its channel.
	return oc._row(oc._post(root.name, text, mentions=_mentions(root.channel_id, mentions)))


# --- Chats with one person (a click on their chip): our direct message and the channels we share,
# read and written here as in Ophice. Raven's membership decides: only chats I am in.
RECENT_CHATS = 8


def _person_in_chat(key, user):
	"""Someone in the cockpit's chat other than me."""
	members = {m["user"] for m in _members(_channel(key))}
	if user not in members or user == frappe.session.user:
		frappe.throw(_("{0} is not in this chat.").format(frappe.utils.get_fullname(user)), frappe.PermissionError)


def _dm_with(user):
	me = frappe.session.user
	dm_1, dm_2 = (me, user) if me > user else (user, me)
	return frappe.db.get_value(
		"Raven Channel", {"is_direct_message": 1, "dm_user_1": dm_1, "dm_user_2": dm_2}, ["name", "last_message_timestamp"], as_dict=True
	)


def get_person_chats(key, user):
	"""My chats with someone in the cockpit's chat: our direct message (or None) and the channels we
	are both in, latest first (no threads, archived ones or Ophice encounters)."""
	_person_in_chat(key, user)
	me = frappe.session.user
	member = frappe.qb.DocType("Raven Channel Member")
	other = frappe.qb.DocType("Raven Channel Member").as_("other_member")
	channel = frappe.qb.DocType("Raven Channel")
	rows = (
		frappe.qb.from_(member)
		.join(other)
		.on(other.channel_id == member.channel_id)
		.join(channel)
		.on(channel.name == member.channel_id)
		.select(channel.name, channel.channel_name, channel.channel_description, channel.type, channel.last_message_timestamp)
		.where(member.user_id == me)
		.where(other.user_id == user)
		.where(channel.is_direct_message == 0)
		.where(channel.is_thread == 0)
		.where(channel.is_archived == 0)
		.where(channel.channel_name.not_like("encounter-%"))
		.orderby(channel.last_message_timestamp, order=frappe.qb.desc)
		.limit(RECENT_CHATS)
		.run(as_dict=True)
	)
	dm = _dm_with(user)
	return {
		"user": user,
		"full_name": frappe.utils.get_fullname(user),
		"dm": {"channel": dm.name, "last_message_at": str(dm.last_message_timestamp or "")} if dm else None,
		"chats": [
			{
				"channel": r.name,
				# Issue and other record chats describe themselves; others go by their name.
				"label": (r.channel_description or r.channel_name or "").strip()[:80],
				"type": r.type,
				"last_message_at": str(r.last_message_timestamp or ""),
			}
			for r in rows
		],
	}


def _my_chat(channel):
	"""A chat I am in (not a thread): Raven's membership is the permission."""
	from raven.utils import is_channel_member

	row = frappe.db.get_value("Raven Channel", channel, ["name", "is_thread", "workspace"], as_dict=True)
	if not row or row.is_thread or not is_channel_member(channel):
		frappe.throw(_("You are not in this chat."), frappe.PermissionError)
	return row


def get_conversation(channel):
	"""The latest messages of a chat I am in (oldest first)."""
	row = _my_chat(channel)
	workspace = row.workspace or issue_chat._resolve_workspace()
	return {"channel": row.name, "url": issue_chat.channel_url(workspace, row.name), "messages": oc._messages(row.name)}


def send_to_conversation(key, text, channel=None, user=None):
	"""Write in a chat I am in; or, with `user` (someone in the cockpit's chat) and no channel, start
	our direct message with it."""
	text = oc._clean_text(text)
	if not channel:
		from raven.api.raven_channel import create_direct_message_channel

		if not user:
			frappe.throw(_("Pick a chat first."))
		_person_in_chat(key, user)
		channel = create_direct_message_channel(user)
	_my_chat(channel)
	return {"channel": channel, "message": oc._row(oc._post(channel, text))}


def _conversation_root(message):
	root = frappe.db.get_value(
		"Raven Message", message, ["name", "owner", "text", "creation", "channel_id", "message_type"], as_dict=True
	)
	if not root:
		frappe.throw(_("This message is gone."), frappe.PermissionError)
	_my_chat(root.channel_id)
	return root


def get_conversation_thread(message):
	root = _conversation_root(message)
	thread = frappe.db.exists("Raven Channel", {"name": root.name, "is_thread": 1})
	replies = oc._messages(root.name, oc.THREAD_SHOWN) if thread else []
	return {"root": oc._row(root, oc._reply_counts([root.name]).get(root.name, 0)), "messages": replies}


def send_conversation_reply(message, text):
	root = _conversation_root(message)
	text = oc._clean_text(text)
	if not frappe.db.exists("Raven Channel", {"name": root.name, "is_thread": 1}):
		from raven.api.threads import create_thread

		create_thread(root.name)
	oc._join(root.name)
	return oc._row(oc._post(root.name, text))


def on_cockpit_settings_update(doc):
	"""A cockpit now points at another department (Cockpit Settings): the old department's chat is
	archived, read-only in Raven, unless another cockpit still uses that department (#2472). Opening
	the cockpit's chat again on that department restores it (open_chat)."""
	before = doc.get_doc_before_save()
	if not before or not issue_chat.is_raven_installed():
		return
	fields = [c["department_field"] for c in CHAT_COCKPITS.values() if c.get("department_field")]
	in_use = {doc.get(field) for field in fields}
	for field in fields:
		old = before.get(field)
		if not old or old == doc.get(field) or old in in_use:
			continue
		channel = issue_chat.find_channel(COCKPIT_CHAT, old)
		if channel and not channel.is_archived:
			issue_chat._set_archived(channel.name, True)


IMPLEMENTATION_CLOSED = ("Completed", "Cancelled")


def on_implementation_update(doc, method=None):
	"""Implementation on_update: a completed or cancelled Implementation's chat is archived, as a
	closed Issue's is; reopened, it comes back (#2475)."""
	if not doc.has_value_changed("status") or not issue_chat.is_raven_installed():
		return
	channel = issue_chat.find_channel(IMPLEMENTATION_CHAT, doc.name)
	if not channel:
		return
	closed = doc.status in IMPLEMENTATION_CLOSED
	if closed != bool(channel.is_archived):
		issue_chat._set_archived(channel.name, closed)


def may_join_implementation(implementation, user):
	"""Whether the user may be in the Implementation's chat (Raven's member guard, #2475)."""
	from phamos.api import implementation_cockpit

	return implementation_cockpit.can_open_chat(user, implementation)


def cockpits_of_department(department):
	"""The chat cockpits whose chat is linked to this department."""
	return [
		cockpit
		for cockpit in CHAT_COCKPITS.values()
		if cockpit.get("department_field")
		and frappe.db.get_single_value(COCKPIT_SETTINGS, cockpit["department_field"]) == department
	]


def may_join(department, user):
	"""Whether the user may be in the chat linked to this department: they may open its cockpit.
	A department no cockpit chat uses is not ours to guard (None)."""
	cockpits = cockpits_of_department(department)
	if not cockpits:
		return None
	return any(frappe.get_attr(cockpit["can_open"])(user) for cockpit in cockpits)


# --- Test people (local trials only) -------------------------------------------------------------
# With Ophice's test chips switched on to answer (site config `ophice_dummies_answer_in_channels`),
# the test chips (`ophice_dummies`) who are in a cockpit chat answer a real person's message there,
# in the chat or in the thread it was written in: each one or not, at random, after a moment. In a
# direct message with a real person they answer almost always. Off everywhere else: they would
# write into real chats.
TEST_ANSWER_CHANCE = 0.6
TEST_DM_ANSWER_CHANCE = 0.9
TEST_ANSWERS = (
	"Yes",
	"No",
	"Maybe",
	"Sounds good to me.",
	"Let me check and come back to you.",
	"Can we talk about it tomorrow?",
	"Agreed.",
	"I'm not sure about that.",
	"Thanks for the update!",
	"Good point.",
)


def _test_answerers(channel_id, dummies):
	"""{test person: chance to answer} for a message in this channel or in one of its threads: the
	test people in a cockpit chat, or the test person in a direct message. Nobody elsewhere."""
	fields = ["name", "is_thread", "linked_doctype", "is_direct_message", "dm_user_1", "dm_user_2"]
	row = frappe.db.get_value("Raven Channel", channel_id, fields, as_dict=True)
	if row and row.is_thread:
		parent = frappe.db.get_value("Raven Message", channel_id, "channel_id")
		row = frappe.db.get_value("Raven Channel", parent, fields, as_dict=True) if parent else None
	if not row:
		return {}
	if row.is_direct_message:
		return {u: TEST_DM_ANSWER_CHANCE for u in (row.dm_user_1, row.dm_user_2) if u in dummies}
	if row.linked_doctype == COCKPIT_CHAT:
		members = set(frappe.get_all("Raven Channel Member", filters={"channel_id": row.name}, pluck="user_id"))
		return {u: TEST_ANSWER_CHANCE for u in dummies & members}
	return {}


def on_raven_message(doc, method=None):
	"""Raven Message after_insert: test people in a cockpit chat or a direct message answer (local
	trials only). It runs
	inside every Raven message of the site: it must never stop one from being sent."""
	if doc.message_type == "System" or not frappe.conf.get(oc.TEST_ANSWERS_CONF_KEY):
		return
	try:
		from phamos.api import ophice

		dummies = ophice._dummy_users()
		if not dummies or doc.owner in dummies:
			return
		for dummy, chance in sorted(_test_answerers(doc.channel_id, dummies).items()):
			if random.random() < chance:
				frappe.enqueue(
					"phamos.cockpits.cockpit_chat.test_answer",
					queue="short",
					enqueue_after_commit=True,
					channel=doc.channel_id,
					dummy=dummy,
					delay=random.uniform(1.0, 6.0),
				)
	except Exception:
		frappe.log_error(title="Cockpit chat: test answer not sent")


def test_answer(channel, dummy, delay=1.0):
	"""Background job: a test person answers at random (only with the site config on)."""
	from phamos.api import ophice

	if not frappe.conf.get(oc.TEST_ANSWERS_CONF_KEY) or dummy not in ophice._dummy_users():
		return
	time.sleep(delay)
	if frappe.get_cached_value("Raven Channel", channel, "is_thread") and not frappe.db.exists(
		"Raven Channel Member", {"channel_id": channel, "user_id": dummy}
	):
		# A reply in a thread: the test person joins the thread, as Raven wants its writers there.
		frappe.get_doc({"doctype": "Raven Channel Member", "channel_id": channel, "user_id": dummy}).insert(
			ignore_permissions=True
		)
	frappe.set_user(dummy)
	# A background job commits when it ends.
	oc._post(channel, _(random.choice(TEST_ANSWERS)), ignore_permissions=True)
