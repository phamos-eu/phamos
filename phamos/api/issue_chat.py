# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Record chat: one Private Raven channel per Issue, Task, Idea up for vote or Accounting Receipt,
opened from the cockpits (#1614, #1779, #1842, #2300).

Raven's own UI shows the chat; this module only links a channel to the record (Raven's
`linked_doctype` / `linked_document`), keeps its members in step with the record's owner and
assignees (add-only: nobody is removed when unassigned) and reports unread counts.

Reading the record is what grants the chat. Callers check that first (the cockpit wrappers in
`department_cockpit`, or `get_list` for the batched states), so the Raven records below are
written with `ignore_permissions`. Raven is a soft dependency: without it every state says
`enabled: False` and the hooks do nothing.
"""

from datetime import timedelta
from urllib.parse import quote

import frappe
from frappe import _
from frappe.desk.form.load import get_assignments
from frappe.query_builder.functions import Count, Max, Min
from frappe.utils import cint, escape_html, get_datetime, get_fullname, strip_html_tags

from phamos.cockpits.defaults import IDEA_VOTE_OPEN
from phamos.cockpits.settings import COCKPIT_SETTINGS

RECEIPT = "Accounting Receipt"
CHAT_DOCTYPES = ("Issue", "Task", "Idea", RECEIPT)
# One chat per Team (#1978). Not in CHAT_DOCTYPES: a team chat has no assignees and no mentions that
# join people; its members are the team's people, kept in step by phamos.cockpits.team_chat.
TEAM_CHAT = "Team"
# One chat per cockpit, linked to the cockpit's department (phamos.cockpits.cockpit_chat). Its
# people join themselves; only those who may open the cockpit may.
COCKPIT_CHAT = "Department"
# Chats whose people are not the record's owner and assignees: no record card, no mention assigning.
# One chat per Implementation, in the Implementation Cockpit (#2475)
IMPLEMENTATION_CHAT = "Implementation"
GROUP_CHATS = (TEAM_CHAT, COCKPIT_CHAT, IMPLEMENTATION_CHAT)
# Record types a mention assigns to. Not Idea: an assignment shares the record with the person,
# which would keep a withdrawn idea readable for them (#1842).
ASSIGN_DOCTYPES = ("Issue", "Task")
# Most records a list may ask chat states for in one call (lists show up to 500).
MAX_STATE_NAMES = 500

# Statuses that close the record's work: its chat is archived (read-only in Raven) and comes back
# when the record is reopened (#1622, #1779).
ARCHIVE_STATUSES = {
	"Issue": ("Closed",),
	"Task": ("Completed", "Cancelled"),
	RECEIPT: ("Paid", "Cancelled", "Revoked"),
}
# Roles that work on receipts: their users are in every receipt's chat (#2300).
ACCOUNTING_ROLES = ("Accounts Manager", "Accounts User")

# Where each record opens in a cockpit.
RECORD_ROUTES = {"Issue": "issues/list", "Task": "tasks/gantt", "Idea": "ideas/vote"}

# Department settings field → cockpit route. Raven's record links open the record in the first
# cockpit whose department matches, otherwise in the Personal Cockpit.
COCKPIT_PATHS = (
	("sales_department", "/sales-cockpit"),
	("human_resources_department", "/human-resources-cockpit"),
	("accounting_department", "/accounting-cockpit"),
	("project_management_department", "/project-management-cockpit"),
	("software_development_department", "/software-development-cockpit"),
	("general_management_department", "/general-management-cockpit"),
)
PERSONAL_COCKPIT_PATH = "/personal-cockpit"
# Cockpits that only some users may open: a record there opens in the Personal Cockpit for the
# others, instead of a "Not Permitted" page (#1946).
GATED_COCKPITS = {"/general-management-cockpit": "phamos.api.general_management_spa.check_app_permission"}


def is_raven_installed():
	return "raven" in frappe.get_installed_apps()


def is_enabled():
	return is_raven_installed() and bool(
		cint(frappe.db.get_single_value("phamos Settings", "enable_issue_chat"))
	)


def _require_enabled():
	if not is_raven_installed():
		frappe.throw(_("Raven is not installed on this site."), title=_("Chat unavailable"))
	if not is_enabled():
		frappe.throw(_("Issue Chat is disabled in phamos Settings."), title=_("Chat unavailable"))


def _require_chat_doctype(doctype):
	if doctype not in CHAT_DOCTYPES and doctype not in GROUP_CHATS:
		frappe.throw(_("Chats are not available for {0}.").format(_(doctype)))


# Raven v3 web routes (apps/web/src/App.tsx), encoded as Raven's own links encode them.
def channel_url(workspace, channel_id):
	return f"/raven/{quote(workspace, safe='')}/{quote(channel_id, safe='')}"



def add_raven_indexes():
	"""after_migrate: index Raven Channel's link to its record, which every chat lookup filters on
	(Raven only indexes `workspace`, and every thread is a Raven Channel row too). add_index skips an
	existing index, so this is safe on every migrate and also covers Raven installed later (#1794)."""
	if is_raven_installed():
		frappe.db.add_index("Raven Channel", ["linked_doctype", "linked_document"])


def find_channel(doctype, name, for_update=False):
	"""The record's chat, or None. `for_update` reads the latest committed row and locks it, for
	callers that may create the chat (see ensure_chat)."""
	if not is_raven_installed():
		return None
	# An archived chat still belongs to its record (#1622): finding it keeps "Start chat" from
	# creating a second one for a closed Issue.
	return frappe.db.get_value(
		"Raven Channel",
		{
			"linked_doctype": doctype,
			"linked_document": name,
			"is_thread": 0,
			"is_direct_message": 0,
		},
		["name", "workspace", "is_archived"],
		as_dict=True,
		order_by="is_archived asc, creation asc",
		for_update=for_update,
	)


def _raven_user(user):
	if not user or user == "Guest":
		return None
	# Raven keeps the record but disables it when the user loses the "Raven User" role.
	return frappe.db.get_value("Raven User", {"user": user, "type": "User", "enabled": 1}, "name")


def _record_users(doc):
	"""The people a record's chat starts with: its creator, its Task Owner (custom field on Task,
	the person responsible in the cockpits) and its assignees."""
	if doc.doctype == TEAM_CHAT:
		# the team's people today; nobody else (#1978)
		from phamos.cockpits.teams import team_users

		return [row["name"] for row in team_users(doc.name)]
	if doc.doctype == COCKPIT_CHAT:
		# people join the cockpit chat themselves, by opening it
		return []
	if doc.doctype == RECEIPT:
		return _receipt_users(doc)
	users = [doc.owner, doc.get("custom_task_owner")]
	if doc.doctype == "Idea":
		# The idea's author; colleagues join themselves. While authors are hidden from voters, the
		# author is not added either, or Raven's "joined" line would name them (#1842).
		from phamos.api.personal_ideas import show_author

		users = [doc.user] if show_author() else []
	users += [row.get("owner") for row in get_assignments(doc.doctype, doc.name)]
	return list(dict.fromkeys(u for u in users if u and u != "Guest"))


def _receipt_users(doc):
	"""The employee whose receipt it is, and accounting (receipt_accountants)."""
	employee_user = doc.employee and frappe.db.get_value("Employee", doc.employee, "user_id")
	if employee_user and not _can_read(RECEIPT, doc.name, employee_user):
		employee_user = None  # left the company, or the page is switched off
	accounting = [user for user in receipt_accountants(doc) if user != employee_user]
	return ([employee_user] if employee_user else []) + accounting


def receipt_accountants(doc):
	"""Accounting people for the receipt's chat: a role alone is not enough, they must use Raven and
	may read the receipt. The others are left out silently."""
	from frappe.utils.user import get_users_with_role

	from phamos.phamos.doctype.accounting_receipt.accounting_receipt import ai_users

	users = {user for role in ACCOUNTING_ROLES for user in get_users_with_role(role)} - ai_users()
	return sorted(
		user
		for user in users
		if _raven_user(user) and frappe.has_permission(doc.doctype, "read", doc=doc.name, user=user)
	)


def _resolve_workspace():
	workspace = frappe.db.get_single_value("phamos Settings", "issue_chat_workspace")
	if workspace and frappe.db.exists("Raven Workspace", workspace):
		return workspace
	workspaces = frappe.get_all("Raven Workspace", pluck="name", order_by="creation asc", limit=1)
	if not workspaces:
		frappe.throw(_("No Raven Workspace found. Create one in Raven first."))
	return workspaces[0]


def _remove_members(channel, users):
	"""Take the users out of the channel (their messages stay). Returns the users removed."""
	removed = []
	for user in users:
		raven_user = frappe.db.get_value("Raven User", {"user": user, "type": "User"}, "name")
		member = raven_user and frappe.db.get_value(
			"Raven Channel Member", {"channel_id": channel.name, "user_id": raven_user}, "name"
		)
		if member:
			frappe.delete_doc("Raven Channel Member", member, ignore_permissions=True)
			removed.append(user)
	if removed:
		try:
			from raven.utils import delete_channel_members_cache

			delete_channel_members_cache(channel.name)
		except ImportError:
			pass
	return removed


def channel_member_users(channel):
	"""Frappe users of the channel's members."""
	raven_users = frappe.get_all("Raven Channel Member", filters={"channel_id": channel.name}, pluck="user_id")
	if not raven_users:
		return []
	return frappe.get_all("Raven User", filters={"name": ["in", raven_users], "type": "User"}, pluck="user")


def _ensure_members(channel, users, admin=None, silent=False):
	"""Add the users to the channel and its workspace; return the users without a Raven user.

	`silent` skips Raven's "X added Y" line, for callers that post their own.
	"""
	existing = set(
		frappe.get_all("Raven Channel Member", filters={"channel_id": channel.name}, pluck="user_id")
	)
	skipped = []
	for user in users:
		raven_user = _raven_user(user)
		if not raven_user:
			skipped.append(user)
			continue
		# Raven only lists a workspace's channels to its members (#1308).
		if not frappe.db.exists(
			"Raven Workspace Member", {"user": raven_user, "workspace": channel.workspace}
		):
			frappe.get_doc(
				{"doctype": "Raven Workspace Member", "user": raven_user, "workspace": channel.workspace}
			).insert(ignore_permissions=True)
		if raven_user in existing:
			continue
		member = frappe.get_doc(
			{
				"doctype": "Raven Channel Member",
				"channel_id": channel.name,
				"user_id": raven_user,
				"is_admin": int(user == admin),
			}
		)
		member.flags.ignore_system_message = silent
		member.insert(ignore_permissions=True)
		existing.add(raven_user)
	return skipped


def _unread_counts(channel_ids, with_first=False):
	"""Unread messages per channel for the session user since their last visit, not counting their
	own (the intro message of a chat they just started would otherwise count).

	`with_first` returns {channel: (count, creation of the oldest unread message)} instead, so a
	list finds where each chat opens without a query per chat (#1617, #1794).
	"""
	raven_user = _raven_user(frappe.session.user)
	if not raven_user or not channel_ids:
		return {}
	member = frappe.qb.DocType("Raven Channel Member")
	message = frappe.qb.DocType("Raven Message")
	rows = (
		frappe.qb.from_(member)
		.join(message)
		.on(message.channel_id == member.channel_id)
		.select(
			member.channel_id, Count(message.name).as_("unread"), Min(message.creation).as_("first_at")
		)
		.where(member.user_id == raven_user)
		.where(member.channel_id.isin(list(channel_ids)))
		.where(message.creation > member.last_visit)
		.where(message.message_type != "System")
		.where(message.owner != frappe.session.user)
		.groupby(member.channel_id)
	).run(as_dict=True)
	if with_first:
		return {row.channel_id: (row.unread, row.first_at) for row in rows}
	return {row.channel_id: row.unread for row in rows}


def _first_unread_messages(first_at):
	"""{channel: name of its oldest unread message} from {channel: that message's creation}."""
	if not first_at:
		return {}
	rows = frappe.get_all(
		"Raven Message",
		filters={"channel_id": ("in", list(first_at)), "creation": ("in", list(set(first_at.values())))},
		fields=["name", "channel_id", "creation"],
	)
	return {
		row.channel_id: row.name for row in rows if first_at.get(row.channel_id) == row.creation
	}


def _unread_thread_counts(channel_ids):
	"""Unread replies per chat in the threads of that chat the session user takes part in.

	Raven's own rule (raven.api.threads.get_unread_threads): per-thread last visit, no System
	messages, not counting the user's own. Raven shows these only on its Threads page, which the
	embedded chat hides, so the cockpit badges count them (#1623).
	"""
	raven_user = _raven_user(frappe.session.user)
	if not raven_user or not channel_ids:
		return {}
	thread = frappe.qb.DocType("Raven Channel")
	root = frappe.qb.DocType("Raven Message")
	member = frappe.qb.DocType("Raven Channel Member")
	reply = frappe.qb.DocType("Raven Message", alias="reply")
	rows = (
		frappe.qb.from_(thread)
		# A thread channel is named after the message it hangs off, which sits in the chat.
		.join(root)
		.on(root.name == thread.name)
		.join(member)
		.on((member.channel_id == thread.name) & (member.user_id == raven_user))
		.join(reply)
		.on(reply.channel_id == thread.name)
		.select(root.channel_id, Count(reply.name).as_("unread"))
		.where(thread.is_thread == 1)
		.where(root.channel_id.isin(list(channel_ids)))
		.where(reply.creation > member.last_visit)
		.where(reply.message_type != "System")
		.where(reply.owner != frappe.session.user)
		.groupby(root.channel_id)
	).run(as_dict=True)
	return {row.channel_id: row.unread for row in rows}


def _unread_mentions(channel_ids):
	"""Unread messages per chat that mention the session user, in the chat itself or in one of
	its threads (#1781). Same unread rules as the counts above; the mentions are Raven's own
	(Raven Mention rows on the message)."""
	raven_user = _raven_user(frappe.session.user)
	if not raven_user or not channel_ids:
		return {}
	member = frappe.qb.DocType("Raven Channel Member")
	message = frappe.qb.DocType("Raven Message")
	mention = frappe.qb.DocType("Raven Mention")
	in_chat = (
		frappe.qb.from_(member)
		.join(message)
		.on(message.channel_id == member.channel_id)
		.join(mention)
		.on((mention.parent == message.name) & (mention.user == raven_user))
		.select(member.channel_id, Count(message.name).as_("mentions"))
		.where(member.user_id == raven_user)
		.where(member.channel_id.isin(list(channel_ids)))
		.where(message.creation > member.last_visit)
		.where(message.owner != frappe.session.user)
		.groupby(member.channel_id)
	).run(as_dict=True)
	thread = frappe.qb.DocType("Raven Channel")
	root = frappe.qb.DocType("Raven Message", alias="root")
	in_threads = (
		frappe.qb.from_(thread)
		.join(root)
		.on(root.name == thread.name)
		.join(member)
		.on((member.channel_id == thread.name) & (member.user_id == raven_user))
		.join(message)
		.on(message.channel_id == thread.name)
		.join(mention)
		.on((mention.parent == message.name) & (mention.user == raven_user))
		.select(root.channel_id, Count(message.name).as_("mentions"))
		.where(thread.is_thread == 1)
		.where(root.channel_id.isin(list(channel_ids)))
		.where(message.creation > member.last_visit)
		.where(message.owner != frappe.session.user)
		.groupby(root.channel_id)
	).run(as_dict=True)
	counts = {}
	for row in in_chat + in_threads:
		counts[row.channel_id] = counts.get(row.channel_id, 0) + row.mentions
	return counts


def _unread_threads(channel_id, limit=50):
	"""The threads of one chat with unread replies for the session user, newest reply first:
	[{thread_id, unread, preview, last_sender}] for the hint above the chat and the marks on the
	thread pills (#1623)."""
	raven_user = _raven_user(frappe.session.user)
	if not raven_user:
		return []
	thread = frappe.qb.DocType("Raven Channel")
	root = frappe.qb.DocType("Raven Message")
	member = frappe.qb.DocType("Raven Channel Member")
	reply = frappe.qb.DocType("Raven Message", alias="reply")
	rows = (
		frappe.qb.from_(thread)
		.join(root)
		.on(root.name == thread.name)
		.join(member)
		.on((member.channel_id == thread.name) & (member.user_id == raven_user))
		.join(reply)
		.on(reply.channel_id == thread.name)
		.select(
			thread.name.as_("thread_id"),
			root.text.as_("root_text"),
			Count(reply.name).as_("unread"),
			Max(reply.creation).as_("last_reply"),
		)
		.where(thread.is_thread == 1)
		.where(root.channel_id == channel_id)
		.where(reply.creation > member.last_visit)
		.where(reply.message_type != "System")
		.where(reply.owner != frappe.session.user)
		.groupby(thread.name, root.text)
		.orderby(Max(reply.creation), order=frappe.qb.desc)
		.limit(limit)
	).run(as_dict=True)
	result = []
	for row in rows:
		last_owner = frappe.db.get_value(
			"Raven Message",
			{"channel_id": row.thread_id, "creation": row.last_reply},
			"owner",
		)
		preview = strip_html_tags(row.root_text or "").strip()
		result.append(
			{
				"thread_id": row.thread_id,
				"unread": row.unread,
				"preview": (preview[:80] + "…") if len(preview) > 80 else preview,
				"last_sender": _display_name(last_owner) if last_owner else "",
			}
		)
	return result


def _member_channels(channel_ids):
	raven_user = _raven_user(frappe.session.user)
	if not raven_user or not channel_ids:
		return set()
	return set(
		frappe.get_all(
			"Raven Channel Member",
			filters={"channel_id": ("in", list(channel_ids)), "user_id": raven_user},
			pluck="channel_id",
		)
	)


def get_chat(doc):
	"""Chat state of a record the caller may read (no chat yet: `channel_id` is None)."""
	_require_chat_doctype(doc.doctype)
	state = {
		"enabled": is_enabled(),
		"channel_id": None,
		"workspace": None,
		"url": None,
		"is_member": False,
		"archived": False,
		"unread": 0,
		"unread_threads": 0,
		"mentions": 0,
		# Messages in the chat, without Raven's system lines; for the cockpit's panel icon (#1915)
		"message_count": 0,
		"threads": [],
		"skipped_users": [],
	}
	if not state["enabled"]:
		return state

	state["skipped_users"] = [
		{"user": user, "full_name": get_fullname(user)}
		for user in _record_users(doc)
		if not _raven_user(user)
	]
	channel = find_channel(doc.doctype, doc.name)
	if not channel:
		return state

	state.update(
		channel_id=channel.name,
		workspace=channel.workspace,
		url=channel_url(channel.workspace, channel.name),
		archived=bool(channel.is_archived),
		is_member=channel.name in _member_channels([channel.name]),
		unread=_unread_counts([channel.name]).get(channel.name, 0),
		unread_threads=_unread_thread_counts([channel.name]).get(channel.name, 0),
		mentions=_unread_mentions([channel.name]).get(channel.name, 0),
	)
	if state["unread_threads"]:
		state["threads"] = _unread_threads(channel.name)
	# Only members see what is in the chat, its size included.
	if state["is_member"]:
		state["message_count"] = frappe.db.count(
			"Raven Message", {"channel_id": channel.name, "message_type": ("!=", "System")}
		)
	return state


def ensure_chat(doc, intro=None, channel_name=None):
	"""Get or create the record's chat and make the session user, owner and assignees members.

	"Start chat" and "Join chat" both end here, so it is safe to call again. `intro`: the first
	line of a new chat, instead of the one per record type (also its description). `channel_name`:
	the new chat's name in Raven, instead of "<doctype>-<name>".
	"""
	_require_chat_doctype(doc.doctype)
	_require_enabled()
	if not _raven_user(frappe.session.user):
		frappe.throw(_("You need to be a Raven user to chat."))
	if doc.get("is_template"):
		frappe.throw(_("Template Tasks have no chat."))
	if doc.doctype == "Idea" and doc.get("vote_status") != IDEA_VOTE_OPEN:
		# Withdrawn ideas are private again: their chat stays archived until the next hand-in.
		frappe.throw(_("The chat opens once the idea is handed in for a vote."))

	# Two people pressing "Start chat" at once: the record's row lock makes the second wait for
	# the first to commit, and the locking read below then sees the chat it created (#1794).
	frappe.db.get_value(doc.doctype, doc.name, "name", for_update=True)
	channel = find_channel(doc.doctype, doc.name, for_update=True)
	created = False
	if not channel:
		# a receipt's intro is the employee's own message, not a description of the chat
		channel = _create_channel(doc, name=channel_name, description=None if doc.doctype == RECEIPT else intro)
		created = True

	users = [frappe.session.user] + _record_users(doc)
	_ensure_members(
		channel,
		users,
		admin=frappe.session.user if created else None,
		# always the same people: "X added Y" lines would only push the employee's message down
		silent=doc.doctype == RECEIPT,
	)
	if created:
		intro = intro or _intro(doc)
		if doc.doctype == "Task" and doc.get("issue"):
			# The Issue's chat ends with "converted to Task …"; this keeps the thread findable.
			intro += " " + _("It follows on from Issue {0}.").format(doc.issue)
		if doc.doctype in GROUP_CHATS:
			# plain text: Raven's document card would need read permission on Team or Department
			frappe.get_doc(
				{"doctype": "Raven Message", "channel_id": channel.name, "message_type": "Text", "text": f"<p>{escape_html(intro)}</p>"}
			).insert(ignore_permissions=True)
		elif doc.doctype == "Idea":
			_post_idea_intro(channel.name, doc, intro)
		elif doc.doctype == RECEIPT:
			_post_receipt_intro(channel.name, doc, intro)
		else:
			_post_link_message(channel.name, doc, intro)
	return get_chat(doc)



def _intro(doc):
	"""The first line of a new chat."""
	if doc.doctype == TEAM_CHAT:
		return _("Team chat of {0}").format(doc.name)
	if doc.doctype == "Idea":
		return _("Chat about the idea {0}").format(_doc_title(doc))
	return _("Chat about {0}: {1}").format(doc.name, _doc_title(doc))


def post_bot_message(doc, bot_name, html, members=()):
	"""Post a bot's message in the record's chat, opening the chat first when it has none (#2111).

	For background jobs: no session user is needed. The record's owner and assignees join as with
	"Start chat"; the bot joins too, so its message shows as a member's. `members` join as well, before the
	message is posted (#2231). Returns the message name, or None when the record chat is off.
	"""
	_require_chat_doctype(doc.doctype)
	if not is_enabled():
		return None
	frappe.db.get_value(doc.doctype, doc.name, "name", for_update=True)
	channel = find_channel(doc.doctype, doc.name, for_update=True)
	if not channel:
		channel = _create_channel(doc)
		_ensure_members(channel, _record_users(doc))
		_post_link_message(channel.name, doc, _("Chat about {0}: {1}").format(doc.name, _doc_title(doc)))
	bot = frappe.get_doc("Raven Bot", bot_name)
	if bot.raven_user and not frappe.db.exists(
		"Raven Channel Member", {"channel_id": channel.name, "user_id": bot.raven_user}
	):
		member = frappe.get_doc(
			{"doctype": "Raven Channel Member", "channel_id": channel.name, "user_id": bot.raven_user}
		)
		member.flags.ignore_system_message = True
		member.insert(ignore_permissions=True)
	if members:
		# they join before the message, so it counts as unread for them (#2231)
		_ensure_members(channel, members, silent=True)
	return send_as_bot(bot, channel.name, html)


def send_as_bot(bot, channel_id, html):
	"""Send `html` (already escaped) as the bot to a channel or thread; returns the message name.

	Raven shows the message's owner as its sender, and a background job runs as the assistant's user, so the
	owner is set to the bot's Raven user. `bot`: a Raven Bot name or doc."""
	if isinstance(bot, str):
		bot = frappe.get_doc("Raven Bot", bot)
	message = bot.send_message(channel_id, html)
	if bot.raven_user:
		frappe.db.set_value("Raven Message", message, "owner", bot.raven_user, update_modified=False)
	return message

def _create_channel(doc, name=None, description=None):
	workspace = _resolve_workspace()
	channel = frappe.get_doc(
		{
			"doctype": "Raven Channel",
			"channel_name": name or f"{doc.doctype}-{doc.name}",
			"channel_description": (description or f"{doc.name}: {_doc_title(doc)}")[:140],
			"type": "Private",
			"workspace": workspace,
			"linked_doctype": doc.doctype,
			"linked_document": doc.name,
		}
	)
	# Members are added by _ensure_members, with the creator as admin.
	channel.flags.do_not_add_member = True
	channel.flags.record_chat = True  # see guard_receipt_channel
	try:
		channel.insert(ignore_permissions=True)
	except frappe.DuplicateEntryError:
		# Someone else created it a moment ago (ensure_chat's lock should prevent this).
		existing = find_channel(doc.doctype, doc.name, for_update=True)
		if not existing:
			raise
		return existing
	return frappe._dict(name=channel.name, workspace=channel.workspace)


def _doc_title(doc):
	return doc.get("subject") or doc.get("title") or doc.name


def _post_link_message(channel_id, doc, text):
	"""Post a Raven document-link message (Raven renders it as a card for the record)."""
	frappe.get_doc(
		{
			"doctype": "Raven Message",
			"channel_id": channel_id,
			"message_type": "Text",
			"text": f"<p>{escape_html(text)}</p>",
			"link_doctype": doc.doctype,
			"link_document": doc.name,
		}
	).insert(ignore_permissions=True)


def _post_idea_intro(channel_id, doc, text):
	"""An idea's first message: text and a plain link to its page in the vote list (#1842).

	No Raven document card: Raven loads it with the doctype's role permissions (Idea: System
	Manager only, so colleagues get an error), and it lists the author even when authors are
	hidden from voters."""
	url = record_cockpit_path("Idea", doc.name) + "/" + RECORD_ROUTES["Idea"] + "/" + quote(doc.name, safe="")
	frappe.get_doc(
		{
			"doctype": "Raven Message",
			"channel_id": channel_id,
			"message_type": "Text",
			"text": f'<p>{escape_html(text)}</p><p><a href="{escape_html(url)}">{escape_html(_("Open the idea"))}</a></p>',
		}
	).insert(ignore_permissions=True)


def _post_receipt_intro(channel_id, doc, text):
	"""A receipt's first message: what the employee wrote, and where each side opens the receipt (#2300).

	No Raven document card: Raven loads it with role permissions, and employees have none on
	Accounting Receipt."""
	body = escape_html(text).replace("\n", "<br>")
	name = quote(doc.name, safe="")
	frappe.get_doc(
		{
			"doctype": "Raven Message",
			"channel_id": channel_id,
			"message_type": "Text",
			"text": f"<p>{body}</p><p>"
			f'<a href="/personal-cockpit/receipts/{name}">{escape_html(_("My receipt"))}</a> · '
			f'<a href="/accounting-cockpit/receipts/{name}">{escape_html(_("In the Accounting Cockpit"))}</a></p>',
		}
	).insert(ignore_permissions=True)


def get_chat_states(doctype, names):
	"""Batched chat state for list views: {name: {channel_id, is_member, archived, unread,
	unread_threads, mentions, last_message_at, first_unread, first_unread_thread}}.

	Only records the session user may read and that have a chat are returned.
	"""
	_require_chat_doctype(doctype)
	names = frappe.parse_json(names) if isinstance(names, str) else names
	if not is_enabled() or not names:
		return {}
	if len(names) > MAX_STATE_NAMES:
		# Larger lists ask in parts (useIssueChatStates, #1797); this keeps one call bounded (#1794).
		frappe.throw(_("Too many records for chat states: {0}").format(len(names)))
	readable = frappe.get_list(
		doctype, filters={"name": ("in", list(names))}, pluck="name", limit_page_length=0
	)
	if not readable:
		return {}
	channels = frappe.get_all(
		"Raven Channel",
		filters={
			"linked_doctype": doctype,
			"linked_document": ("in", readable),
			"is_thread": 0,
			"is_direct_message": 0,
		},
		fields=["name", "linked_document", "is_archived", "last_message_timestamp"],
		order_by="is_archived desc",  # a live chat wins over an archived one below
	)
	channel_ids = [c.name for c in channels]
	members = _member_channels(channel_ids)
	unread_first = _unread_counts(channel_ids, with_first=True)
	unread = {channel: count for channel, (count, _first) in unread_first.items()}
	first_unread = _first_unread_messages({c: first for c, (_count, first) in unread_first.items()})
	unread_threads = _unread_thread_counts(channel_ids)
	mentions = _unread_mentions(channel_ids)
	states = {}
	for c in channels:
		state = {
			"channel_id": c.name,
			"is_member": c.name in members,
			"archived": bool(c.is_archived),
			"unread": unread.get(c.name, 0),
			"unread_threads": unread_threads.get(c.name, 0),
			# Unread messages that mention the user: the bubble turns red (#1781).
			"mentions": mentions.get(c.name, 0),
			# Lists sort chats with the same unread state by their latest message (#1796).
			"last_message_at": c.last_message_timestamp,
			# Where the chat opens from the list: the first new message, else the thread with
			# the newest unread reply (#1617).
			"first_unread": None,
			"first_unread_thread": None,
		}
		if state["unread"]:
			state["first_unread"] = first_unread.get(c.name)
		elif state["unread_threads"]:
			threads = _unread_threads(c.name, limit=1)
			state["first_unread_thread"] = threads[0]["thread_id"] if threads else None
		states[c.linked_document] = state
	return states


# --- Hooks -----------------------------------------------------------------------------------


def sync_assignee(doc, method=None):
	"""ToDo on_update: assignments of a record with a chat show up in it (#1614, #1621).

	A new assignee joins the chat, with one "assigned" line instead of Raven's "added" one.
	Unassigning posts a line and keeps them in the chat. Closing a ToDo (the work is done, or
	the record was closed) posts nothing. Never blocks the assignment when Raven fails.
	"""
	if doc.reference_type not in CHAT_DOCTYPES or not doc.allocated_to:
		return
	before = doc.get_doc_before_save()
	was_open = bool(before and before.status == "Open" and before.allocated_to == doc.allocated_to)
	assigned = doc.status == "Open" and not was_open
	unassigned = doc.status == "Cancelled" and was_open
	if not (assigned or unassigned) or not is_enabled():
		return
	channel = find_channel(doc.reference_type, doc.reference_name)
	if not channel:
		return
	actor, person = _display_name(frappe.session.user), _display_name(doc.allocated_to)
	try:
		if assigned:
			_ensure_members(channel, [doc.allocated_to], silent=True)
			_post_system_message(channel.name, _("{0} assigned {1}.").format(actor, person))
		else:
			_post_system_message(channel.name, _("{0} unassigned {1}.").format(actor, person))
	except Exception:
		frappe.log_error(title=f"Record chat: could not post the assignment of {doc.allocated_to}")


def on_record_update(doc, method=None):
	"""Issue / Task on_update: status changes show up in the record's chat. A status that closes
	the work (ARCHIVE_STATUSES) archives the chat; reopening brings it back (#1621, #1622, #1779).
	Never blocks the save when Raven fails."""
	if doc.doctype not in CHAT_DOCTYPES:
		return
	before = doc.get_doc_before_save()
	if doc.doctype == RECEIPT and before and before.employee and before.employee != doc.employee:
		_remove_former_employee(doc, before.employee)
	if not before or before.status == doc.status or not is_enabled():
		return
	channel = find_channel(doc.doctype, doc.name)
	if not channel:
		return
	closing = ARCHIVE_STATUSES.get(doc.doctype, ())
	try:
		if before.status in closing and doc.status not in closing and channel.is_archived:
			_set_archived(channel.name, False)
		if doc.doctype != "Issue":
			# an Issue's new card says it (post_card_on_change, #2234)
			_post_system_message(
				channel.name,
				_("{0} set the status to {1}.").format(_display_name(frappe.session.user), _(doc.status)),
			)
		if doc.status in closing and not channel.is_archived:
			_set_archived(channel.name, True)
	except Exception:
		frappe.log_error(title=f"Record chat: could not follow the status of {doc.doctype} {doc.name}")


def _remove_former_employee(doc, employee):
	"""Accounting corrected whose receipt it is: the person named before leaves the chat. Not in a
	try: the save must not go through while they could still read along. That holds with the chat
	switched off too, so only a site without Raven skips it."""
	if "raven" not in frappe.get_installed_apps():
		return
	user = frappe.db.get_value("Employee", employee, "user_id")
	channel = user and not _can_read(RECEIPT, doc.name, user) and find_channel(RECEIPT, doc.name)
	if channel:
		_remove_members(channel, [user])


def guard_receipt_channel(doc, method=None):
	"""Raven Channel validate: only this module links a channel to a receipt, and it stays private.

	Raven lets a channel's admin edit every field. Someone could otherwise link their own channel to a
	receipt that has no chat yet, and read along once the employee or accounting starts it (#2300).
	"""
	before = doc.get_doc_before_save()
	was_receipt = bool(before) and before.linked_doctype == RECEIPT
	if doc.linked_doctype != RECEIPT and not was_receipt:
		return
	same_link = (
		was_receipt
		and doc.linked_doctype == RECEIPT
		and doc.linked_document == before.linked_document
	)
	if doc.type != "Private" or not (same_link or doc.flags.record_chat):
		frappe.throw(_("The chat of a receipt is private and stays with its receipt."), frappe.PermissionError)


def on_receipt_revoked(name):
	"""The employee took the receipt back: say so and archive the chat. A revoke writes past
	on_update, so on_record_update does not see it. Never blocks the revoke when Raven fails."""
	channel = find_channel(RECEIPT, name) if is_enabled() else None
	if not channel:
		return
	try:
		_post_system_message(channel.name, _("{0} revoked the receipt.").format(_display_name(frappe.session.user)))
		_set_archived(channel.name, True)
	except Exception:
		frappe.log_error(title=f"Record chat: could not archive the chat of revoked receipt {name}")


def post_card_on_change(doc, method=None):
	"""Issue on_update: when a field shown on the chat's card changes, a new card is posted with what
	changed, so the chat shows the Issue's current state where people read (#2234). Runs before
	on_record_update archives a closed chat. Never blocks the save. The text is written in the language of
	whoever saved the Issue, like the grey status lines it replaces."""
	from phamos.setup.issue_chat_card import PREVIEW_FIELDS

	before = doc.get_doc_before_save()
	if not before or not is_enabled():
		return
	changes = [f for f in PREVIEW_FIELDS if doc.meta.has_field(f) and (before.get(f) or None) != (doc.get(f) or None)]
	if not changes:
		return
	channel = find_channel(doc.doctype, doc.name)
	if not channel:
		return
	try:
		# members only matter when a customer's record is named: status or priority saves stay cheap
		readers = _chat_readers(channel.name) if set(changes) & set(PRIVATE_LINKS) else ()
		rows = "".join(
			"<li>{0}: {1} → {2}</li>".format(
				escape_html(_(doc.meta.get_label(f))),
				_card_value_html(doc, f, before.get(f), readers),
				_card_value_html(doc, f, doc.get(f), readers),
			)
			for f in changes
		)
		who = escape_html(_("{0} changed:").format(_display_name(frappe.session.user)))
		message = frappe.get_doc(
			{
				"doctype": "Raven Message",
				"channel_id": channel.name,
				"message_type": "Text",
				"text": f"<p>{who}</p><ul>{rows}</ul>",
				"link_doctype": doc.doctype,
				"link_document": doc.name,
			}
		).insert(ignore_permissions=True)
		bot_user = _agent_bot_user(frappe.session.user)
		if bot_user:
			# an AI agent changed it: its bot is the sender Raven can show (#2111)
			frappe.db.set_value("Raven Message", message.name, "owner", bot_user, update_modified=False)
	except Exception:
		frappe.log_error(title=f"Record chat: could not post the new card of {doc.doctype} {doc.name}")


# The colours of Raven's own card badges (DocumentLinkRenderer: SELECT_VALUE_THEMES, PRIORITY_BADGES), so a
# status or priority in the change line looks like the pill on the card. Raven keeps inline styles and drops
# classes; its CSS variables switch for dark mode, the hex values are the fallback.
PILL_THEMES = {
	"Open": "blue", "In Progress": "blue", "Pending": "amber", "On Hold": "amber", "Closed": "gray",
	"Completed": "green", "Cancelled": "red", "Urgent": "red", "High": "red", "Medium": "amber", "Low": "gray",
}
PILL_FALLBACK = {
	"gray": ("#f3f3f3", "#525252"), "blue": ("#dbeafe", "#1e40af"), "green": ("#dcfce7", "#166534"),
	"amber": ("#fef3c7", "#92400e"), "red": ("#fee2e2", "#991b1b"),
}
PILL_FIELDS = ("status", "priority")
# card links that name a customer's records; master data (priority, issue type) is never hidden
PRIVATE_LINKS = ("customer", "custom_implementation", "project")


def _pill(text, value):
	theme = PILL_THEMES.get(value, "gray")
	background, ink = PILL_FALLBACK[theme]
	ink_step = 6 if theme == "gray" else 8
	style = (
		f"display:inline-block;padding:0 8px;border-radius:9999px;font-size:12px;font-weight:500;"
		f"background-color:var(--surface-{theme}-2, {background});color:var(--ink-{theme}-{ink_step}, {ink})"
	)
	return f'<span style="{style}">{escape_html(text)}</span>'


def _chat_readers(channel_id):
	"""The people in the chat: human members (Raven users of type User), not AI agents' users."""
	members = frappe.get_all("Raven Channel Member", filters={"channel_id": channel_id}, pluck="user_id")
	users = set(frappe.get_all("Raven User", filters={"name": ("in", members or [""]), "type": "User", "enabled": 1,
		"user": ("is", "set")}, pluck="user"))
	if frappe.db.exists("DocType", "AI Agent"):
		users -= set(frappe.get_all("AI Agent", filters={"user": ("is", "set")}, pluck="user"))
	return users


def _card_value_html(doc, fieldname, value, readers=()):
	"""A changed value for the card's message: status and priority as the card's pills, others in bold. A linked
	record only by name when everyone in the chat may read it (AI review on !1401; #2230 decision 1). Checked
	when the message is posted: someone who joins later sees it as it was written; Raven's card below the
	message checks each viewer's permissions itself."""
	field = doc.meta.get_field(fieldname)
	if value and fieldname in PRIVATE_LINKS and (not readers or not all(
		frappe.has_permission(field.options, "read", doc=value, user=user) for user in readers
	)):
		# nobody known in the chat: hidden too (fail closed, AI review on !1401)
		return escape_html(_("(hidden)"))
	text = _card_value(doc, fieldname, value)
	if value and fieldname in PILL_FIELDS:
		return _pill(text, value)
	return f"<strong>{escape_html(text)}</strong>" if value else escape_html(text)


def _card_value(doc, fieldname, value):
	"""A field's value as people read it: a link's title (customer name, project name), "–" when empty."""
	if not value:
		return "–"
	field = doc.meta.get_field(fieldname)
	if field.fieldtype == "Link" and field.options:
		title_field = frappe.get_meta(field.options).get_title_field()
		if title_field and title_field != "name":
			return frappe.db.get_value(field.options, value, title_field) or value
	if field.fieldtype == "Select":
		return _(value)
	return value


def _agent_bot_user(user):
	"""The Raven user of the bot of the AI agent that works as `user`, if any."""
	bot = frappe.db.get_value("AI Agent", {"user": user}, "raven_bot") if frappe.db.exists("DocType", "AI Agent") else None
	return frappe.db.get_value("Raven Bot", bot, "raven_user") if bot else None


def on_task_insert(doc, method=None):
	"""Task after_insert: an Issue converted to this Task says so in its chat (#1621)."""
	issue = doc.get("issue")
	if not issue or not is_enabled():
		return
	channel = find_channel("Issue", issue)
	if not channel or channel.is_archived:
		return
	try:
		_post_system_message(
			channel.name,
			_("{0} converted this Issue to Task {1}.").format(_display_name(frappe.session.user), doc.name),
		)
	except Exception:
		frappe.log_error(title=f"Issue chat: could not post the conversion of {issue}")


def _display_name(user):
	"""The name Raven shows for the user, so our lines match Raven's own."""
	return frappe.db.get_value("Raven User", {"user": user}, "full_name") or get_fullname(user)


def _post_system_message(channel_id, text):
	"""A grey Raven System line: shown to everyone, counted as unread by nobody."""
	frappe.get_doc(
		{"doctype": "Raven Message", "channel_id": channel_id, "message_type": "System", "text": text}
	).insert(ignore_permissions=True)


def _set_archived(channel_id, archived):
	"""Archive or restore a chat. Raven's own save only lets channel admins do this, while the
	record's status is what decides here, so the flag is written directly."""
	frappe.db.set_value("Raven Channel", channel_id, "is_archived", int(archived))
	frappe.clear_document_cache("Raven Channel", channel_id)
	# Again after commit: a request in between could cache the old row (Raven does the same for
	# its member cache, raven.utils.delete_channel_members_cache).
	frappe.db.after_commit.add(lambda: frappe.clear_document_cache("Raven Channel", channel_id))
	from raven.utils import get_raven_room

	frappe.publish_realtime(
		"channel_list_updated", {"channel_id": channel_id}, room=get_raven_room(), after_commit=True
	)


def add_mentioned_members(doc, method=None):
	"""Raven Message validate: people mentioned in a record chat (or one of its threads) join it.

	Runs after Raven has read the mentions from the HTML and before the insert, so Raven's own
	after_insert already treats them as members: it notifies them and adds them to the thread
	(it only adds people who are in the parent channel). Only people who can read the record
	are added; for anyone else Raven's "isn't in this channel" warning stays (#1620). A sender
	who can no longer read the record (members are never removed) brings nobody in (#1794).
	"""
	channel = _mention_chat(doc)
	if not channel or not _sender_can_read(channel):
		return
	members = set(
		frappe.get_all("Raven Channel Member", filters={"channel_id": channel.name}, pluck="user_id")
	)
	users = [u for u in _mentioned_readers(doc, channel) if _raven_user(u) not in members]
	if not users:
		return
	try:
		_ensure_members(channel, users)
	except Exception:
		frappe.log_error(title=f"Record chat: could not add mentioned users to {channel.name}")


def assign_mentioned(doc, method=None):
	"""Raven Message after_insert: people mentioned in a record chat (or one of its threads) are
	assigned to the record, so it shows up in their cockpit (#1784).

	Same rule as joining the chat: only people who can read the record. Frappe's assignment would
	share the record with anyone else, and a mention should not widen access. Runs after the
	insert, so a message that fails leaves no assignment behind; the assignment's own hook posts
	"X assigned Y." in the chat. Never blocks the message when the assignment fails.
	"""
	channel = _mention_chat(doc)
	if not channel or doc.get("is_bot_message") or channel.linked_doctype not in ASSIGN_DOCTYPES:
		return
	# Frappe's assignment checks the sender's read permission with frappe.throw, which queues its
	# error for the client even when caught below. A member who lost access just assigns nobody.
	if not _sender_can_read(channel):
		return
	assigned = {
		row.get("owner") for row in get_assignments(channel.linked_doctype, channel.linked_document)
	}
	users = [
		u for u in _mentioned_readers(doc, channel) if u not in assigned and u != doc.owner
	]
	if not users:
		return
	from frappe.desk.form.assign_to import add as add_assignment

	# One person's assignment failing half-way must not leave a stray ToDo behind.
	frappe.db.savepoint("assign_mentioned")
	try:
		add_assignment(
			{
				"assign_to": users,
				"doctype": channel.linked_doctype,
				"name": channel.linked_document,
				"description": _("{0} mentioned you in the chat of {1} {2}.").format(
					_display_name(doc.owner), _(channel.linked_doctype), channel.linked_document
				),
			}
		)
	except Exception:
		frappe.db.rollback(save_point="assign_mentioned")
		frappe.log_error(title=f"Record chat: could not assign mentioned users in {channel.name}")


def keep_mention_unread(doc, method=None):
	"""Raven Message after_insert: for people who joined the chat (or the thread) because this
	message mentions them, the message itself stays unread, so their bubble shows it in red (#1784).

	They join while the message is being saved, after its timestamp is set, and Raven stamps a new
	member's last visit with "now", so without this the mention counted as already read.
	"""
	channel = _mention_chat(doc)
	if not channel:
		return
	raven_users = [_raven_user(u) for u in _mentioned_readers(doc, channel)]
	joined = frappe.get_all(
		"Raven Channel Member",
		filters={
			"channel_id": doc.channel_id,
			"user_id": ("in", [u for u in raven_users if u]),
			"creation": (">=", doc.creation),
		},
		pluck="name",
	)
	try:
		before = get_datetime(doc.creation) - timedelta(microseconds=1)
		for name in joined:
			frappe.db.set_value(
				"Raven Channel Member", name, "last_visit", before, update_modified=False
			)
	except Exception:
		# Only the red bubble is lost; the message itself must still go out.
		frappe.log_error(title=f"Record chat: could not keep the mention unread in {doc.channel_id}")


def _can_read(doctype, name, user=None):
	"""Whether the user may read the chat's record. Ideas go by the cockpit's rule (#1842)."""
	if doctype == "Idea":
		from phamos.cockpits.permissions import can_read_idea

		return can_read_idea(name, user)
	if doctype == RECEIPT:
		from phamos.api.personal_receipts import can_read_receipt

		return can_read_receipt(name, user)
	return frappe.has_permission(doctype, "read", doc=name, user=user)


def _sender_can_read(channel):
	"""Whether the session user (the message's sender) may still read the chat's record."""
	return _can_read(channel.linked_doctype, channel.linked_document)


def _mention_chat(doc):
	"""The record chat a message with mentions was posted in (or in one of its threads), or None."""
	if not doc.get("mentions") or doc.message_type == "System" or not is_enabled():
		return None
	return _chat_channel_of(doc.channel_id)


def _mentioned_readers(doc, channel):
	"""The users a message mentions who are active Raven users and may read the chat's record."""
	users = []
	for raven_user in dict.fromkeys(m.user for m in doc.mentions if m.user):
		user = frappe.db.get_value("Raven User", {"name": raven_user, "type": "User", "enabled": 1}, "user")
		if user and _can_read(channel.linked_doctype, channel.linked_document, user):
			users.append(user)
	return users


def _chat_channel_of(channel_id):
	"""The record chat a channel belongs to: itself, or the parent channel of a thread."""
	fields = ["name", "workspace", "linked_doctype", "linked_document", "is_thread", "is_direct_message"]
	channel = frappe.db.get_value("Raven Channel", channel_id, fields, as_dict=True)
	if channel and channel.is_thread:
		# A thread channel is named after the message it hangs off.
		parent_id = frappe.db.get_value("Raven Message", channel_id, "channel_id")
		channel = frappe.db.get_value("Raven Channel", parent_id, fields, as_dict=True) if parent_id else None
	if not channel or channel.is_direct_message or channel.linked_doctype not in CHAT_DOCTYPES:
		return None
	return channel


def document_link(doctype, docname):
	"""raven_document_link_override: Raven opens Issue and Task links in the matching cockpit."""
	route = RECORD_ROUTES.get(doctype)
	if not route:
		return None
	return f"{record_cockpit_path(doctype, docname)}/{route}/{docname}"


def record_cockpit_path(doctype, name):
	"""The cockpit a record belongs to: the one whose department is the record's own department
	(Issue: custom_department, Task: department) or else its project's department; otherwise the
	Personal Cockpit. Ideas live in the Personal Cockpit only. A gated cockpit (GATED_COCKPITS) the
	session user may not open also falls back to the Personal Cockpit."""
	if doctype == "Idea":
		return PERSONAL_COCKPIT_PATH
	department_field = "custom_department" if doctype == "Issue" else "department"
	fields = ["project"]
	if frappe.get_meta(doctype).has_field(department_field):
		fields.append(department_field)
	record = frappe.db.get_value(doctype, name, fields, as_dict=True) or frappe._dict()
	department = record.get(department_field)
	if not department and record.project:
		department = frappe.db.get_value("Project", record.project, "department")
	if department:
		settings_meta = frappe.get_meta(COCKPIT_SETTINGS)
		for fieldname, path in COCKPIT_PATHS:
			if settings_meta.has_field(fieldname) and (
				frappe.db.get_single_value(COCKPIT_SETTINGS, fieldname) == department
			):
				gate = GATED_COCKPITS.get(path)
				if gate and not frappe.get_attr(gate)():
					return PERSONAL_COCKPIT_PATH
				return path
	return PERSONAL_COCKPIT_PATH


def on_idea_vote_change(doc):
	"""Idea on_update, when its vote status changed (#1842): withdrawing archives the idea's chat,
	handing it in again brings it back. Never blocks the save when Raven fails."""
	if not is_enabled():
		return
	channel = find_channel("Idea", doc.name)
	if not channel:
		return
	is_open = doc.vote_status == IDEA_VOTE_OPEN
	actor = _display_name(frappe.session.user)
	try:
		if is_open:
			if channel.is_archived:
				_set_archived(channel.name, False)
			_post_system_message(channel.name, _("{0} handed the idea in for a vote again.").format(actor))
		else:
			_post_system_message(channel.name, _("{0} withdrew the idea from the vote.").format(actor))
			if not channel.is_archived:
				_set_archived(channel.name, True)
	except Exception:
		frappe.log_error(title=f"Record chat: could not follow the vote of Idea {doc.name}")
