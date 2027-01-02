# Copyright (c) 2026, phamos GmbH and contributors
# For license information, please see license.txt

"""Channel spaces on the Ophice map: a space shows a Raven channel, with its threads."""

from unittest import skipUnless
from unittest.mock import patch
from urllib.parse import quote

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice
from phamos.api import ophice_channel as channels

# Raven channels, members and threads; the CI site has no Raven (as for test_ophice).
NEEDS_RAVEN = skipUnless("raven" in frappe.get_installed_apps(), "Raven is not installed")

WORKSPACE = "Ophice Channel Test"


@NEEDS_RAVEN
class OphiceChannelTestCase(FrappeTestCase):
	A = "ophice-channel-a@example.com"
	B = "ophice-channel-b@example.com"
	# Not in the channel's workspace: may not read it in Raven.
	C = "ophice-channel-c@example.com"

	def setUp(self):
		frappe.set_user("Administrator")
		for email in (self.A, self.B, self.C):
			if not frappe.db.exists("User", email):
				user = frappe.get_doc(
					{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
				).insert(ignore_permissions=True)
				user.add_roles("Raven User")
		if not frappe.db.exists("Raven Workspace", WORKSPACE):
			frappe.get_doc({"doctype": "Raven Workspace", "workspace_name": WORKSPACE, "type": "Private"}).insert(
				ignore_permissions=True
			)
		for user in (self.A, self.B):
			if not frappe.db.exists("Raven Workspace Member", {"workspace": WORKSPACE, "user": user}):
				frappe.get_doc({"doctype": "Raven Workspace Member", "workspace": WORKSPACE, "user": user}).insert(
					ignore_permissions=True
				)
		frappe.cache().delete_value(f"raven:workspace_members:{WORKSPACE}")
		self.channel = self._channel("ophice-channel-test", "Open")
		# Independent of the site's map (rolled back).
		frappe.db.delete(ophice.AREA_DOCTYPE)
		# Spaces too (#2436): areas lie inside them; rolled back like the areas.
		frappe.db.delete("Ophice Space Owner")
		frappe.db.delete("Ophice Space")
		channels.clear_space_channels()
		self.area = self._space("Kitchen", self.channel)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.cache().delete_value(f"raven:workspace_members:{WORKSPACE}")
		channels.clear_space_channels()

	def _channel(self, name, type_):
		channel = frappe.get_doc(
			{"doctype": "Raven Channel", "channel_name": name, "type": type_, "workspace": WORKSPACE}
		).insert(ignore_permissions=True)
		return channel.name

	def _space(self, title, channel):
		return frappe.get_doc(
			{
				"doctype": ophice.AREA_DOCTYPE,
				"title": title,
				"kind": "Meeting",
				"x": 2,
				"y": 2,
				"width": 6,
				"height": 4,
				"raven_channel": channel,
			}
		).insert(ignore_permissions=True).name

	def _say(self, user, text, area=None):
		frappe.set_user(user)
		return channels.send_channel_message(area or self.area, text)

	def test_a_meeting_space_needs_no_link_and_takes_a_channel(self):
		with patch.object(ophice, "_require_map_editor"):
			ophice.save_area(title="Garden", x=10, y=10, width=4, height=4, kind="Meeting", meeting_url="", raven_channel=self.channel)
		area = frappe.get_all(ophice.AREA_DOCTYPE, filters={"title": "Garden"}, fields=["jitsi_room", "raven_channel"])[0]
		self.assertEqual((area.jitsi_room or "", area.raven_channel), ("", self.channel))

	def test_no_dm_or_thread_or_archived_channel(self):
		root = self._say(self.A, "Lunch?")
		frappe.set_user(self.B)
		channels.send_thread_reply(root["name"], "Yes")
		frappe.set_user("Administrator")
		archived = self._channel("ophice-channel-old", "Open")
		frappe.db.set_value("Raven Channel", archived, "is_archived", 1)
		for channel in (root["name"], archived, "no-such-channel"):
			with patch.object(ophice, "_require_map_editor"), self.assertRaises(frappe.ValidationError):
				ophice.save_area(title="Bad", x=10, y=10, width=4, height=4, kind="Meeting", raven_channel=channel)

	def test_writing_from_the_map_joins_and_everyone_who_may_read_sees_it(self):
		self._say(self.A, "Good morning")
		self.assertTrue(frappe.db.exists("Raven Channel Member", {"channel_id": self.channel, "user_id": self.A}))
		frappe.set_user(self.B)
		[space] = channels.get_channel_spaces()
		self.assertEqual((space["area"], [m["text"] for m in space["messages"]]), (self.area, ["Good morning"]))
		# "Open in Raven" in the chat's top bar.
		self.assertTrue(space["url"].startswith("/raven/") and space["url"].endswith("/" + quote(self.channel)), space["url"])

	def test_who_may_not_read_the_channel_gets_no_chat(self):
		self._say(self.A, "Good morning")
		frappe.set_user(self.C)
		self.assertEqual(channels.get_channel_spaces(), [])
		with self.assertRaises(frappe.ValidationError):
			channels.send_channel_message(self.area, "Hello?")

	def test_a_private_channel_only_for_its_members(self):
		frappe.set_user("Administrator")
		private = self._channel("ophice-channel-private", "Private")
		frappe.get_doc({"doctype": "Raven Channel Member", "channel_id": private, "user_id": self.A}).insert(
			ignore_permissions=True
		)
		area = self._space("Board", private)
		channels.clear_space_channels()
		frappe.set_user(self.A)
		self.assertIn(area, [s["area"] for s in channels.get_channel_spaces()])
		frappe.set_user(self.B)
		self.assertNotIn(area, [s["area"] for s in channels.get_channel_spaces()])

	def test_the_first_reply_starts_a_thread_and_counts_on_the_message(self):
		root = self._say(self.A, "Lunch at 12?")
		frappe.set_user(self.B)
		reply = channels.send_thread_reply(root["name"], "Count me in")
		self.assertTrue(frappe.db.get_value("Raven Channel", root["name"], "is_thread"))
		self.assertEqual(frappe.db.get_value("Raven Message", reply["name"], "channel_id"), root["name"])
		frappe.set_user(self.A)
		thread = channels.get_thread(root["name"])
		self.assertEqual((thread["root"]["name"], [m["text"] for m in thread["messages"]]), (root["name"], ["Count me in"]))
		# The reply stays in the thread, and the message shows how many it has.
		[space] = channels.get_channel_spaces()
		self.assertEqual([(m["text"], m["replies"]) for m in space["messages"]], [("Lunch at 12?", 1)])

	def test_a_message_without_a_thread_has_no_replies(self):
		root = self._say(self.A, "Anyone?")
		self.assertEqual(channels.get_thread(root["name"])["messages"], [])

	def test_no_thread_for_who_may_not_read_or_off_the_map(self):
		root = self._say(self.A, "Lunch?")
		frappe.set_user(self.C)
		with self.assertRaises(frappe.PermissionError):
			channels.get_thread(root["name"])
		with self.assertRaises(frappe.PermissionError):
			channels.send_thread_reply(root["name"], "Me too")
		# A message in a channel no space shows.
		frappe.set_user("Administrator")
		other = self._channel("ophice-channel-elsewhere", "Open")
		frappe.db.set_value(ophice.AREA_DOCTYPE, self.area, "raven_channel", other)
		channels.clear_space_channels()
		frappe.set_user(self.A)
		with self.assertRaises(frappe.PermissionError):
			channels.get_thread(root["name"])

	def test_messages_and_replies_go_live_to_the_readers_only(self):
		root = self._say(self.A, "Lunch?")
		frappe.set_user(self.B)
		with patch.object(channels.frappe, "publish_realtime") as publish:
			channels.send_thread_reply(root["name"], "Yes")
		sent = [(c.kwargs["user"], c.args[1]["thread"]) for c in publish.call_args_list if c.args[0] == channels.EVENT_MESSAGE]
		readers = {u for u, _t in sent}
		self.assertTrue({self.A, self.B} <= readers)
		self.assertNotIn(self.C, readers)
		self.assertEqual({t for _u, t in sent}, {root["name"]})

	def test_a_channel_space_has_no_meeting_batch_chat(self):
		with self.assertRaises(frappe.ValidationError):
			ophice._require_inside(self.area)

	def test_a_broken_map_never_stops_a_raven_message(self):
		with patch.object(channels, "_readers", side_effect=RuntimeError("map broken")), patch.object(channels.frappe, "log_error") as logged:
			message = self._say(self.A, "Still sent")
		self.assertTrue(frappe.db.exists("Raven Message", message["name"]))
		logged.assert_called_once()

	def test_moving_a_space_keeps_its_channel(self):
		with patch.object(ophice, "_require_map_editor"):
			ophice.save_area(title="Kitchen", x=3, y=2, width=6, height=4, kind="Meeting", name=self.area)
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, self.area, "raven_channel"), self.channel)
		with patch.object(ophice, "_require_map_editor"):
			ophice.save_area(title="Kitchen", x=3, y=2, width=6, height=4, kind="Start", name=self.area, raven_channel="")
		self.assertFalse(frappe.db.get_value(ophice.AREA_DOCTYPE, self.area, "raven_channel"))

	def test_the_map_says_that_a_space_has_a_channel_not_which(self):
		[area] = ophice._public_areas()
		self.assertEqual(area["has_channel"], 1)
		self.assertNotIn("raven_channel", area)
		self.assertNotIn(self.channel, frappe.as_json(area))

	def test_messages_in_other_channels_are_not_looked_at(self):
		frappe.set_user("Administrator")
		other = self._channel("ophice-channel-elsewhere", "Open")
		with patch.object(channels, "_channels") as spaces:
			frappe.get_doc({"doctype": "Raven Message", "channel_id": other, "message_type": "Text", "text": "<p>Hi</p>"}).insert()
		spaces.assert_not_called()

	def test_a_meeting_space_needs_a_link_or_a_channel(self):
		with patch.object(ophice, "_require_map_editor"), self.assertRaises(frappe.ValidationError):
			ophice.save_area(title="Empty", x=10, y=10, width=4, height=4, kind="Meeting", meeting_url="", raven_channel="")

	def test_a_space_edited_anywhere_clears_the_channel_cache(self):
		self.assertIn(self.channel, channels._space_channels())
		frappe.get_doc(ophice.AREA_DOCTYPE, self.area).delete(ignore_permissions=True)
		self.assertNotIn(self.channel, channels._space_channels())

	def test_an_image_shows_as_a_word_not_an_empty_bubble(self):
		frappe.set_user("Administrator")
		row = channels._row(frappe._dict(name="x", owner=self.A, text="", creation="2026-12-20 10:00:00", message_type="Image"))
		self.assertEqual(row["text"], "[Image]")

	def test_test_people_answer_only_with_the_site_config(self):
		chips = [{"user": self.B, "x": 3, "y": 3}]
		off = {ophice.DUMMIES_CONF_KEY: chips, channels.TEST_ANSWERS_CONF_KEY: 0}
		with patch.dict(frappe.conf, off), patch.object(channels.frappe, "enqueue") as enqueue:
			self._say(self.A, "Lunch?")
		enqueue.assert_not_called()
		with patch.dict(frappe.conf, {ophice.DUMMIES_CONF_KEY: chips, channels.TEST_ANSWERS_CONF_KEY: 1}), patch.object(
			channels.frappe, "enqueue"
		) as enqueue:
			root = self._say(self.A, "Lunch?")
			frappe.set_user(self.A)
			channels.send_thread_reply(root["name"], "At 12?")
		# Asked in the channel, then in the thread (where the reply was written).
		self.assertEqual([c.kwargs["channel"] for c in enqueue.call_args_list], [self.channel, root["name"]])
		self.assertEqual({c.kwargs["dummy"] for c in enqueue.call_args_list}, {self.B})

	def test_a_test_person_answers_in_the_thread(self):
		chips = [{"user": self.C, "x": 3, "y": 3}]
		root = self._say(self.A, "Lunch?")
		frappe.set_user(self.A)
		channels.send_thread_reply(root["name"], "At 12?")
		with patch.dict(frappe.conf, {ophice.DUMMIES_CONF_KEY: chips, channels.TEST_ANSWERS_CONF_KEY: 1}):
			channels.test_answer(root["name"], self.C, delay=0)
		owners = frappe.get_all("Raven Message", filters={"channel_id": root["name"]}, pluck="owner")
		self.assertIn(self.C, owners)

	def test_a_room_that_is_not_saved_gets_no_channel(self):
		for mode in ("Not saved", "Confidential"):
			with patch.object(ophice, "_require_map_editor"), self.assertRaises(frappe.ValidationError):
				ophice.save_area(title="Kitchen", x=2, y=2, width=6, height=4, kind="Meeting", name=self.area, chat_mode=mode)

	def test_saving_again_keeps_a_channel_archived_since(self):
		frappe.db.set_value("Raven Channel", self.channel, "is_archived", 1)
		with patch.object(ophice, "_require_map_editor"):
			ophice.save_area(title="Kitchen", x=3, y=2, width=6, height=4, kind="Meeting", name=self.area, raven_channel=self.channel)
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, self.area, "raven_channel"), self.channel)

	def test_deleting_the_channel_in_raven_frees_the_space(self):
		frappe.set_user("Administrator")
		frappe.delete_doc("Raven Channel", self.channel, ignore_permissions=True)
		self.assertFalse(frappe.db.get_value(ophice.AREA_DOCTYPE, self.area, "raven_channel"))

	def _close_to_accountants(self):
		"""The space is for "Accounts User" only (#2442); A has the role, B does not."""
		from phamos.api import ophice_access

		frappe.set_user("Administrator")
		frappe.get_doc("User", self.A).add_roles("Accounts User")
		frappe.get_doc("User", self.B).remove_roles("Accounts User")
		doc = frappe.get_doc(ophice.AREA_DOCTYPE, self.area)
		doc.who_may_enter = ophice_access.ROLES
		doc.set("enter_roles", [{"role": "Accounts User"}])
		doc.save(ignore_permissions=True)
		ophice_access.clear_cache()

	def test_a_closed_space_needs_both_area_and_raven(self):
		root = self._say(self.A, "Good morning")
		self._close_to_accountants()
		# B may read the channel in Raven but may not enter the space: nothing of it on the map.
		frappe.set_user(self.B)
		self.assertEqual(channels.get_channel_spaces(), [])
		with self.assertRaises(frappe.ValidationError):
			channels.send_channel_message(self.area, "Hello?")
		with self.assertRaises(frappe.PermissionError):
			channels.get_thread(root["name"])
		frappe.set_user(self.A)
		self.assertEqual([s["area"] for s in channels.get_channel_spaces()], [self.area])

	def test_messages_of_a_closed_space_reach_only_who_may_enter(self):
		self._close_to_accountants()
		with patch.object(channels.frappe, "publish_realtime") as publish:
			self._say(self.A, "Only for us")
			channels._publish_message(frappe.get_last_doc("Raven Message", filters={"channel_id": self.channel}))
		reached = {c.kwargs["user"] for c in publish.call_args_list if c.args[0] == channels.EVENT_MESSAGE}
		self.assertIn(self.A, reached)
		self.assertNotIn(self.B, reached)

	def test_quotes_and_reactions_in_a_space_chat(self):
		# #2476: the space chat quotes and reacts with Raven's own replies and reactions
		root = self._say(self.A, "Lunch?")
		answer = self._say(self.B, "Yes", )
		frappe.set_user(self.B)
		quoted = channels.send_channel_message(self.area, "Where?", reply_to=root["name"])
		self.assertEqual(quoted["reply_to"]["text"], "Lunch?")
		self.assertEqual(channels.react_channel_message(root["name"], "👍"), [{"emoji": "👍", "count": 1, "users": [self.B]}])
		self.assertEqual(channels.react_channel_message(root["name"], "👍"), [])
		frappe.set_user(self.C)
		with self.assertRaises(frappe.PermissionError):
			channels.react_channel_message(answer["name"], "👍")

	def test_reactions_go_live_to_the_readers_of_a_space_chat(self):
		# #2476: given and taken back, on the map or in Raven, live to those who see the chat
		root = self._say(self.A, "Lunch?")
		frappe.set_user(self.B)
		for expected in ([{"emoji": "👍", "count": 1, "users": [self.B]}], []):
			with patch("frappe.publish_realtime") as publish:
				channels.react_channel_message(root["name"], "👍")
			sent = [c for c in publish.call_args_list if c.args and c.args[0] == channels.EVENT_REACTED]
			self.assertTrue(sent)
			self.assertEqual({c.kwargs["user"] for c in sent} & {self.C}, set())  # C may not read it
			self.assertIn(self.A, {c.kwargs["user"] for c in sent})
			self.assertEqual(sent[0].args[1], {"message": root["name"], "reactions": expected})
