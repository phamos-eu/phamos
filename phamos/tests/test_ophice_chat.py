# Copyright (c) 2026, phamos GmbH and contributors
# For license information, please see license.txt

"""Chats with the people selected on the Ophice map (#2467)."""

from unittest import skipUnless
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice_chat as chat


# Raven channels and members; the CI site has no Raven (as for test_ophice).
NEEDS_RAVEN = skipUnless("raven" in frappe.get_installed_apps(), "Raven is not installed")

WORKSPACE = "Ophice Chat Test"


@NEEDS_RAVEN
class OphiceChatTestCase(FrappeTestCase):
	ME = "ophice-chat-me@example.com"
	A = "ophice-chat-anna@example.com"
	B = "ophice-chat-ben@example.com"
	C = "ophice-chat-carl@example.com"
	# A System User without the Raven User role.
	NO_RAVEN = "ophice-chat-noraven@example.com"

	def setUp(self):
		frappe.set_user("Administrator")
		for email, first in (
			(self.ME, "Wolf"),
			(self.A, "Anna"),
			(self.B, "Ben"),
			(self.C, "Carl"),
			(self.NO_RAVEN, "Nora"),
		):
			if not frappe.db.exists("User", email):
				user = frappe.get_doc(
					{"doctype": "User", "email": email, "first_name": first, "send_welcome_email": 0}
				).insert(ignore_permissions=True)
				# Raven User gives desk access; the one without it needs another desk role.
				user.add_roles("Raven User" if email != self.NO_RAVEN else "Employee")
		if not frappe.db.exists("Raven Workspace", WORKSPACE):
			frappe.get_doc(
				{"doctype": "Raven Workspace", "workspace_name": WORKSPACE, "type": "Private"}
			).insert(ignore_permissions=True)
		# Raven may make a Raven User for every System User; switched off, as when the role is gone.
		frappe.db.set_value("Raven User", {"user": self.NO_RAVEN}, "enabled", 0)
		frappe.cache().delete_value(f"raven:workspace_members:{WORKSPACE}")
		# New chats go into the test workspace, not the site's.
		self.workspace = patch("phamos.api.issue_chat._resolve_workspace", return_value=WORKSPACE)
		self.workspace.start()
		frappe.set_user(self.ME)

	def tearDown(self):
		self.workspace.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.cache().delete_value(f"raven:workspace_members:{WORKSPACE}")

	def _members(self, channel):
		return set(frappe.get_all("Raven Channel Member", filters={"channel_id": channel}, pluck="user_id"))

	def test_one_person_is_our_direct_message(self):
		opened = chat.open_chat([self.A])
		row = frappe.db.get_value(
			"Raven Channel", opened["channel"], ["is_direct_message", "dm_user_1", "dm_user_2"], as_dict=True
		)
		self.assertTrue(row.is_direct_message)
		self.assertEqual({row.dm_user_1, row.dm_user_2}, {self.ME, self.A})
		self.assertEqual(opened["label"], "Anna")
		self.assertEqual(chat.open_chat([self.A])["channel"], opened["channel"])

	def test_several_people_get_a_private_channel_of_exactly_us(self):
		opened = chat.open_chat([self.B, self.A])
		row = frappe.db.get_value(
			"Raven Channel",
			opened["channel"],
			["type", "is_direct_message", "workspace", "channel_description"],
			as_dict=True,
		)
		self.assertEqual((row.type, row.is_direct_message, row.workspace), ("Private", 0, WORKSPACE))
		self.assertEqual(self._members(opened["channel"]), {self.ME, self.A, self.B})
		# Named after the people, me last.
		self.assertEqual((row.channel_description, opened["label"]), ("Anna, Ben, Wolf", "Anna, Ben, Wolf"))
		self.assertEqual([p["user"] for p in opened["people"]], [self.A, self.B, self.ME])

	def test_the_same_people_get_the_same_channel(self):
		first = chat.open_chat([self.A, self.B])
		self.assertEqual(chat.open_chat([self.B, self.A])["channel"], first["channel"])

	def test_a_channel_with_one_more_or_one_less_is_not_reused(self):
		bigger = chat.open_chat([self.A, self.B, self.C])
		pair = chat.open_chat([self.A, self.B])
		self.assertNotEqual(pair["channel"], bigger["channel"])
		self.assertEqual(self._members(pair["channel"]), {self.ME, self.A, self.B})

	def test_the_newest_of_several_exact_channels_is_opened(self):
		first = chat.new_chat([self.A, self.B])
		second = chat.new_chat([self.A, self.B])
		frappe.db.set_value(
			"Raven Channel", first["channel"], "last_message_timestamp", "2026-12-01 10:00:00"
		)
		frappe.db.set_value(
			"Raven Channel", second["channel"], "last_message_timestamp", "2026-12-20 10:00:00"
		)
		self.assertEqual(chat.open_chat([self.A, self.B])["channel"], second["channel"])

	def test_archived_and_encounter_channels_are_not_reused(self):
		first = chat.open_chat([self.A, self.B])
		frappe.db.set_value("Raven Channel", first["channel"], "is_archived", 1)
		second = chat.open_chat([self.A, self.B])
		self.assertNotEqual(second["channel"], first["channel"])
		frappe.db.set_value("Raven Channel", second["channel"], "channel_name", "encounter-abc")
		self.assertNotIn(chat.open_chat([self.A, self.B])["channel"], (first["channel"], second["channel"]))

	def test_new_chat_makes_another_channel_with_a_unique_name(self):
		first = chat.open_chat([self.A, self.B])
		other = chat.new_chat([self.A, self.B])
		self.assertNotEqual(other["channel"], first["channel"])
		self.assertEqual(self._members(other["channel"]), {self.ME, self.A, self.B})
		names = frappe.get_all(
			"Raven Channel",
			filters={"name": ("in", [first["channel"], other["channel"]])},
			pluck="channel_name",
		)
		self.assertEqual(len(set(names)), 2)

	def test_a_name_with_umlauts_gives_a_plain_channel_name(self):
		frappe.db.set_value("User", self.A, "first_name", "Jürgen")
		opened = chat.new_chat([self.A, self.B])
		name, title = frappe.db.get_value(
			"Raven Channel", opened["channel"], ["channel_name", "channel_description"]
		)
		self.assertTrue(name.isascii() and "jurgen" in name, name)
		self.assertEqual(title, "Ben, Jürgen, Wolf")

	def test_a_name_has_only_letters_digits_and_dashes(self):
		from unittest.mock import patch

		with patch.object(chat, "chat_title", return_value="Anna, Ben O'Neil, Wolf +2"):
			opened = chat.new_chat([self.A, self.B])
		name = frappe.db.get_value("Raven Channel", opened["channel"], "channel_name")
		self.assertRegex(name, r"^[a-z0-9]+(-[a-z0-9]+)*$")

	def test_a_records_chat_with_exactly_us_is_not_reused(self):
		record_chat = chat.new_chat([self.A, self.B])["channel"]
		frappe.db.set_value(
			"Raven Channel", record_chat, {"linked_doctype": "User", "linked_document": self.A}
		)
		self.assertNotEqual(chat.open_chat([self.A, self.B])["channel"], record_chat)

	def test_new_chat_with_one_person_is_a_channel_not_the_dm(self):
		other = chat.new_chat([self.A])
		self.assertFalse(frappe.db.get_value("Raven Channel", other["channel"], "is_direct_message"))
		self.assertEqual(self._members(other["channel"]), {self.ME, self.A})

	def test_people_without_raven_are_left_out_and_named(self):
		opened = chat.open_chat([self.A, self.NO_RAVEN, self.B])
		self.assertEqual(opened["skipped"], ["Nora"])
		self.assertEqual(self._members(opened["channel"]), {self.ME, self.A, self.B})
		# Only one left with Raven: our DM.
		self.assertTrue(
			frappe.db.get_value(
				"Raven Channel", chat.open_chat([self.A, self.NO_RAVEN])["channel"], "is_direct_message"
			)
		)

	def test_nobody_with_raven_is_an_error(self):
		with self.assertRaises(frappe.ValidationError):
			chat.open_chat([self.NO_RAVEN])
		with self.assertRaises(frappe.ValidationError):
			chat.open_chat([self.ME])
		with self.assertRaises(frappe.ValidationError):
			chat.open_chat([])

	def test_one_person_without_raven_is_named(self):
		# The dialog of one person (#2468) shows this where their chats would be.
		for answer in (chat.open_chat, chat.new_chat, chat.get_shared_chats):
			with self.assertRaisesRegex(frappe.ValidationError, "Nora can't chat"):
				answer([self.NO_RAVEN])

	def test_an_enabled_raven_record_without_the_role_is_no_raven(self):
		frappe.set_user("Administrator")
		frappe.db.set_value("Raven User", {"user": self.NO_RAVEN}, "enabled", 1)
		frappe.set_user(self.ME)
		self.assertEqual(chat.open_chat([self.A, self.NO_RAVEN])["skipped"], ["Nora"])
		frappe.set_user(self.NO_RAVEN)
		with self.assertRaises(frappe.ValidationError):
			chat.open_chat([self.A])

	def test_i_need_raven_myself(self):
		frappe.set_user(self.NO_RAVEN)
		with self.assertRaises(frappe.ValidationError):
			chat.open_chat([self.A])

	def test_write_read_and_reply_in_the_chat_box(self):
		opened = chat.open_chat([self.A, self.B])
		root = chat.send_chat_message(opened["channel"], "Lunch?")
		frappe.set_user(self.A)
		data = chat.get_chat(opened["channel"])
		self.assertEqual([m["text"] for m in data["messages"]], ["Lunch?"])
		chat.send_chat_thread_reply(root["name"], "Yes")
		thread = chat.get_chat_thread(root["name"])
		self.assertEqual([m["text"] for m in thread["messages"]], ["Yes"])
		self.assertEqual(chat.get_chat(opened["channel"])["messages"][0]["replies"], 1)

	def test_who_is_not_in_the_chat_cannot_read_or_write_it(self):
		opened = chat.open_chat([self.A, self.B])
		root = chat.send_chat_message(opened["channel"], "Just us")
		frappe.set_user(self.C)
		for call in (
			lambda: chat.get_chat(opened["channel"]),
			lambda: chat.send_chat_message(opened["channel"], "Me too"),
			lambda: chat.get_chat_thread(root["name"]),
			lambda: chat.send_chat_thread_reply(root["name"], "Me too"),
		):
			with self.assertRaises(frappe.PermissionError):
				call()

	def test_a_message_goes_live_to_the_members_only(self):
		opened = chat.open_chat([self.A, self.B])
		with patch("frappe.publish_realtime") as publish:
			chat.send_chat_message(opened["channel"], "Hi")
		sent = {
			c.kwargs["user"] for c in publish.call_args_list if c.args and c.args[0] == chat.EVENT_MESSAGE
		}
		self.assertEqual(sent, {self.ME, self.A, self.B})

	def test_open_channels_are_not_published(self):
		channel = frappe.get_doc(
			{
				"doctype": "Raven Channel",
				"channel_name": "ophice-chat-open",
				"type": "Open",
				"workspace": WORKSPACE,
			}
		)
		channel.flags.do_not_add_member = True
		frappe.set_user("Administrator")
		channel.insert(ignore_permissions=True)
		message = frappe._dict(
			channel_id=channel.name,
			owner=self.ME,
			text="<p>Hi</p>",
			name="x",
			creation="2026-12-22 10:00:00",
			message_type="Text",
		)
		with patch("frappe.publish_realtime") as publish:
			chat.publish_message(message)
		publish.assert_not_called()

	# --- Shared chats (#2468)

	def _group(self, people, name=None, at=None):
		"""A Private channel of me and `people` (raven users = emails here)."""
		frappe.set_user("Administrator")
		channel = frappe.get_doc(
			{
				"doctype": "Raven Channel",
				"channel_name": name or frappe.generate_hash(length=8),
				"type": "Private",
				"workspace": WORKSPACE,
			}
		)
		channel.flags.do_not_add_member = True
		channel.insert(ignore_permissions=True)
		for user in (self.ME, *people):
			frappe.get_doc(
				{"doctype": "Raven Channel Member", "channel_id": channel.name, "user_id": user}
			).insert(ignore_permissions=True)
		if at:
			frappe.db.set_value("Raven Channel", channel.name, "last_message_timestamp", at)
		frappe.set_user(self.ME)
		return channel.name

	def _shared(self, users, **kwargs):
		data = chat.get_shared_chats(users, **kwargs)
		return [r["channel"] for r in data["only_us"]], [r["channel"] for r in data["with_others"]], data

	def test_shared_chats_split_only_us_and_with_others(self):
		only = self._group([self.A, self.B])
		more = self._group([self.A, self.B, self.C])
		self._group([self.A])  # B missing: not shared
		only_us, with_others, data = self._shared([self.A, self.B])
		self.assertEqual((only_us, with_others), ([only], [more]))
		row = data["with_others"][0]
		self.assertEqual(
			(row["others"]["count"], [p["user"] for p in row["others"]["people"]]), (1, [self.C])
		)
		self.assertEqual(data["only_us"][0]["others"]["count"], 0)

	def test_shared_chats_leave_out_archived_threads_and_encounters(self):
		archived = self._group([self.A, self.B])
		encounter = self._group([self.A, self.B], name="encounter-abc")
		frappe.db.set_value("Raven Channel", archived, "is_archived", 1)
		only_us, _with_others, _data = self._shared([self.A, self.B])
		self.assertNotIn(archived, only_us)
		self.assertNotIn(encounter, only_us)

	def test_one_person_shows_our_dm_first_but_does_not_make_it(self):
		self.assertEqual(self._shared([self.A])[0], [])
		self.assertFalse(
			frappe.db.exists(
				"Raven Channel",
				{
					"is_direct_message": 1,
					"dm_user_1": ("in", [self.ME, self.A]),
					"dm_user_2": ("in", [self.ME, self.A]),
				},
			)
		)
		dm = chat.open_chat([self.A])["channel"]
		group = self._group([self.A], at="2026-12-01 10:00:00")
		frappe.db.set_value("Raven Channel", dm, "last_message_timestamp", "2026-12-20 10:00:00")
		only_us, _others, data = self._shared([self.A])
		self.assertEqual(only_us, [dm, group])
		self.assertEqual(data["only_us"][0]["type"], "DM")

	def test_unread_first_then_newest(self):
		old = self._group([self.A, self.B], at="2026-12-01 10:00:00")
		new = self._group([self.A, self.B], at="2026-12-20 10:00:00")
		self.assertEqual(self._shared([self.A, self.B])[0], [new, old])
		frappe.set_user(self.A)
		chat.send_chat_message(old, "Still there?")
		frappe.set_user(self.ME)
		only_us, _others, data = self._shared([self.A, self.B])
		self.assertEqual(only_us[0], old)
		self.assertEqual(data["only_us"][0]["unread"], 1)

	def test_showing_a_chat_in_the_box_reads_it(self):
		group = self._group([self.A, self.B])
		frappe.set_user(self.A)
		chat.send_chat_message(group, "Hi")
		frappe.set_user(self.ME)
		self.assertEqual(self._shared([self.A, self.B])[2]["only_us"][0]["unread"], 1)
		chat.get_chat(group)
		self.assertEqual(self._shared([self.A, self.B])[2]["only_us"][0]["unread"], 0)

	def test_reading_never_joins_an_open_channel(self):
		frappe.set_user("Administrator")
		channel = frappe.get_doc(
			{
				"doctype": "Raven Channel",
				"channel_name": "ophice-chat-open-read",
				"type": "Open",
				"workspace": WORKSPACE,
			}
		)
		channel.flags.do_not_add_member = True
		channel.insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "Raven Workspace Member", "workspace": WORKSPACE, "user": self.ME}).insert(
			ignore_permissions=True
		)
		frappe.cache().delete_value(f"raven:workspace_members:{WORKSPACE}")
		frappe.set_user(self.ME)
		chat.get_chat(channel.name)
		self.assertFalse(
			frappe.db.exists("Raven Channel Member", {"channel_id": channel.name, "user_id": self.ME})
		)

	def test_ten_per_section_unless_all(self):
		for i in range(12):
			self._group([self.A, self.B], at=f"2026-12-{i + 1:02d} 10:00:00")
		only_us, _others, data = self._shared([self.A, self.B])
		self.assertEqual((len(only_us), data["total_only_us"]), (10, 12))
		self.assertEqual(len(self._shared([self.A, self.B], show_all=1)[0]), 12)

	def test_chats_i_am_not_in_never_show(self):
		frappe.set_user("Administrator")
		theirs = frappe.get_doc(
			{
				"doctype": "Raven Channel",
				"channel_name": "ophice-chat-theirs",
				"type": "Private",
				"workspace": WORKSPACE,
			}
		)
		theirs.flags.do_not_add_member = True
		theirs.insert(ignore_permissions=True)
		for user in (self.A, self.B):
			frappe.get_doc(
				{"doctype": "Raven Channel Member", "channel_id": theirs.name, "user_id": user}
			).insert(ignore_permissions=True)
		frappe.set_user(self.ME)
		only_us, with_others, _data = self._shared([self.A, self.B])
		self.assertNotIn(theirs.name, only_us + with_others)

	def test_quotes_mentions_and_reactions_in_the_chat_box(self):
		# #2476: as in the cockpit chats, stored as Raven stores them
		opened = chat.open_chat([self.A, self.B])
		root = chat.send_chat_message(opened["channel"], "Lunch?")
		name_a = frappe.utils.get_fullname(self.A)
		frappe.set_user(self.A)
		answer = chat.send_chat_message(
			opened["channel"], f"@{name_a} too", reply_to=root["name"], mentions=frappe.as_json([self.B, self.C])
		)
		self.assertEqual(answer["reply_to"]["name"], root["name"])
		self.assertEqual([m.user for m in frappe.get_doc("Raven Message", answer["name"]).mentions], [])
		tagged = chat.send_chat_thread_reply(root["name"], f"@{frappe.utils.get_fullname(self.B)} ok?", mentions=[self.B, self.C])
		self.assertEqual([m.user for m in frappe.get_doc("Raven Message", tagged["name"]).mentions], [self.B])
		self.assertEqual(chat.react_chat_message(root["name"], "🎉"), [{"emoji": "🎉", "count": 1, "users": [self.A]}])
		self.assertEqual(chat.react_chat_message(tagged["name"], "👍")[0]["users"], [self.A])  # in the thread
		frappe.set_user(self.C)
		with self.assertRaises(frappe.PermissionError):
			chat.react_chat_message(root["name"], "🎉")

	def test_reactions_go_live_to_the_members_of_a_chat(self):
		# #2476: a reaction in a chat of the people selected reaches its members' chat boxes
		opened = chat.open_chat([self.A, self.B])
		root = chat.send_chat_message(opened["channel"], "Lunch?")
		frappe.set_user(self.A)
		with patch("frappe.publish_realtime") as publish:
			chat.react_chat_message(root["name"], "🎉")
		sent = {c.kwargs["user"] for c in publish.call_args_list if c.args and c.args[0] == "ophice_message_reacted"}
		self.assertEqual(sent, {self.ME, self.A, self.B})
