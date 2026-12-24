# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The cockpit chat: one private Raven channel per cockpit, linked to its department, for those
who may open the cockpit. First cockpit: General Management."""

from unittest import skipUnless

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.api import general_management_spa as gm
from phamos.setup.general_management import GENERAL_MANAGEMENT_ROLE

MANAGER = "cockpit-chat-manager@example.com"
COLLEAGUE = "cockpit-chat-colleague@example.com"
OUTSIDER = "cockpit-chat-outsider@example.com"  # Raven user without the cockpit's role
WORKSPACE = "cockpit-chat-test"
DEPARTMENT_NAME = "Cockpit Chat Test"


def _ensure_user(email, roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	missing = set(roles) - set(frappe.get_roles(email))
	if missing:
		frappe.get_doc("User", email).add_roles(*missing)


def _members(channel_id):
	return set(frappe.get_all("Raven Channel Member", filters={"channel_id": channel_id}, pluck="user_id"))


@skipUnless("raven" in frappe.get_installed_apps(), "Raven is not installed")
class TestCockpitChat(FrappeTestCase):
	def setUp(self):
		_ensure_user(MANAGER, ("Raven User", GENERAL_MANAGEMENT_ROLE))
		_ensure_user(COLLEAGUE, ("Raven User", GENERAL_MANAGEMENT_ROLE))
		_ensure_user(OUTSIDER, ("Raven User",))
		self._settings = {
			(doctype, field): frappe.db.get_single_value(doctype, field)
			for doctype, field in (
				("phamos Settings", "enable_issue_chat"),
				("phamos Settings", "issue_chat_workspace"),
				("Cockpit Settings", "general_management_department"),
			)
		}
		if not frappe.db.exists("Raven Workspace", WORKSPACE):
			frappe.get_doc({"doctype": "Raven Workspace", "workspace_name": WORKSPACE, "type": "Private"}).insert(
				ignore_permissions=True
			)
		company = frappe.db.get_value("Company", "phamos", "name") or frappe.db.get_value("Company", {}, "name")
		self.department = frappe.db.get_value("Department", {"department_name": DEPARTMENT_NAME, "company": company})
		if not self.department:
			self.department = (
				frappe.get_doc({"doctype": "Department", "department_name": DEPARTMENT_NAME, "company": company})
				.insert(ignore_permissions=True)
				.name
			)
		frappe.db.set_single_value("phamos Settings", "enable_issue_chat", 1)
		frappe.db.set_single_value("phamos Settings", "issue_chat_workspace", WORKSPACE)
		frappe.db.set_single_value("Cockpit Settings", "general_management_department", self.department)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		# as in test_issue_chat: a DDL statement may have committed the settings
		changed = {key: value for key, value in self._settings.items() if frappe.db.get_single_value(*key) != value}
		if changed:
			for (doctype, field), value in changed.items():
				frappe.db.set_single_value(doctype, field, value)
			frappe.db.commit()  # nosemgrep: undoing what a DDL statement committed

	def test_one_private_channel_for_the_cockpit_and_people_join_by_opening_it(self):
		frappe.set_user(MANAGER)
		with self.assertRaises(frappe.PermissionError):
			gm.get_cockpit_chat_messages()  # not opened yet
		state = gm.open_cockpit_chat()
		channel = frappe.get_doc("Raven Channel", state["channel"])
		self.assertEqual(channel.type, "Private")
		self.assertEqual(channel.channel_name, "general-management-cockpit")
		self.assertEqual((channel.linked_doctype, channel.linked_document), ("Department", self.department))
		self.assertEqual(_members(channel.name), {MANAGER})
		self.assertEqual([m["text"] for m in state["messages"]], ["Chat of the General Management Cockpit"])

		frappe.set_user(COLLEAGUE)
		state = gm.open_cockpit_chat()
		self.assertEqual(state["channel"], channel.name)
		self.assertEqual(_members(channel.name), {MANAGER, COLLEAGUE})
		self.assertEqual({m["user"] for m in state["members"]}, {MANAGER, COLLEAGUE})
		self.assertEqual(frappe.db.count("Raven Channel", {"linked_doctype": "Department", "linked_document": self.department}), 1)

	def test_messages_and_threads(self):
		frappe.set_user(MANAGER)
		gm.open_cockpit_chat()
		sent = gm.send_cockpit_chat_message("Board meeting moves to Friday")
		self.assertEqual(sent["text"], "Board meeting moves to Friday")

		frappe.set_user(COLLEAGUE)
		gm.open_cockpit_chat()
		reply = gm.send_cockpit_chat_reply(sent["name"], "Fine with me")
		thread = gm.get_cockpit_chat_thread(sent["name"])
		self.assertEqual([m["name"] for m in thread["messages"]], [reply["name"]])
		latest = gm.get_cockpit_chat_messages()["messages"]
		self.assertEqual(latest[-1]["replies"], 1)

	def test_only_the_cockpit_chat_and_only_its_people(self):
		frappe.set_user(MANAGER)
		channel_id = gm.open_cockpit_chat()["channel"]
		other = frappe.get_all("Raven Message", filters={"channel_id": ("!=", channel_id)}, pluck="name", limit=1)
		if other:
			with self.assertRaises(frappe.PermissionError):
				gm.get_cockpit_chat_thread(other[0])

		frappe.set_user(OUTSIDER)
		with self.assertRaises(frappe.PermissionError):
			gm.open_cockpit_chat()

		# nor can a member add them in Raven
		frappe.set_user("Administrator")
		outsider = frappe.db.get_value("Raven User", {"user": OUTSIDER}, "name")
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc({"doctype": "Raven Channel Member", "channel_id": channel_id, "user_id": outsider}).insert(
				ignore_permissions=True
			)

	def test_status_and_chats_with_the_people_in_it(self):
		frappe.set_user(COLLEAGUE)
		gm.open_cockpit_chat()
		frappe.set_user(MANAGER)
		people = {m["user"]: m for m in gm.open_cockpit_chat()["members"]}
		self.assertEqual(set(people), {MANAGER, COLLEAGUE})
		self.assertIn("online", people[COLLEAGUE])
		self.assertIn("status", people[COLLEAGUE])
		self.assertFalse(people[COLLEAGUE]["has_dm"])
		chats = gm.get_cockpit_chat_person(COLLEAGUE)
		self.assertIsNone(chats["dm"])
		# the cockpit chat itself is one we share
		cockpit = gm.get_cockpit_chat_messages()["channel"]
		self.assertIn(cockpit, [c["channel"] for c in chats["chats"]])

		# the first message starts our direct message; then it is written and read like any chat
		sent = gm.send_cockpit_chat_conversation_message("Lunch?", user=COLLEAGUE)
		dm = sent["channel"]
		self.assertEqual(gm.get_cockpit_chat_person(COLLEAGUE)["dm"]["channel"], dm)
		self.assertTrue({m["user"]: m for m in gm.get_cockpit_chat_messages()["members"]}[COLLEAGUE]["has_dm"])
		gm.send_cockpit_chat_conversation_message("At 12?", channel=dm)
		self.assertEqual([m["text"] for m in gm.get_cockpit_chat_conversation(dm)["messages"]], ["Lunch?", "At 12?"])
		reply = gm.send_cockpit_chat_conversation_reply(sent["message"]["name"], "Or 13:00")
		self.assertEqual(
			[m["name"] for m in gm.get_cockpit_chat_conversation_thread(sent["message"]["name"])["messages"]], [reply["name"]]
		)

		# only people in this chat, not myself, and only chats I am in
		with self.assertRaises(frappe.PermissionError):
			gm.get_cockpit_chat_person(OUTSIDER)
		with self.assertRaises(frappe.PermissionError):
			gm.get_cockpit_chat_person(MANAGER)
		frappe.set_user(OUTSIDER)
		frappe.set_user(MANAGER)
		others = frappe.get_all(
			"Raven Channel",
			filters={"is_thread": 0, "name": ("not in", [dm, cockpit])},
			pluck="name",
		)
		from raven.utils import is_channel_member

		foreign = next((c for c in others if not is_channel_member(c)), None)
		if foreign:
			with self.assertRaises(frappe.PermissionError):
				gm.get_cockpit_chat_conversation(foreign)

	def test_a_direct_message_starts_only_with_someone_in_the_cockpit_chat(self):
		for user in (COLLEAGUE, MANAGER):
			frappe.set_user(user)
			gm.open_cockpit_chat()
		with self.assertRaises(frappe.PermissionError):
			gm.send_cockpit_chat_conversation_message("Hi", user=OUTSIDER)
		self.assertTrue(gm.send_cockpit_chat_conversation_message("Hi", user=COLLEAGUE)["channel"])

	def test_test_people_answer_only_with_the_site_config(self):
		from unittest.mock import patch

		from phamos.cockpits import cockpit_chat

		frappe.set_user(COLLEAGUE)
		gm.open_cockpit_chat()
		frappe.set_user(MANAGER)
		gm.open_cockpit_chat()
		channel = gm.get_cockpit_chat_messages()["channel"]
		dummies = {"ophice_dummies": [{"user": COLLEAGUE, "x": 1, "y": 1}]}
		answers = "phamos.cockpits.cockpit_chat.test_answer"
		with patch.dict(frappe.conf, {**dummies, "ophice_dummies_answer_in_channels": 0}), patch("frappe.enqueue") as enqueue:
			gm.send_cockpit_chat_message("Off")
			self.assertNotIn(answers, [c.args[0] for c in enqueue.call_args_list])  # the answers are off
		with patch.dict(frappe.conf, {**dummies, "ophice_dummies_answer_in_channels": 1}):
			with patch("frappe.enqueue") as enqueue, patch("random.random", return_value=0):
				gm.send_cockpit_chat_message("Who joins on Friday?")
			ours = [c for c in enqueue.call_args_list if c.args[0] == answers]
			self.assertEqual([c.kwargs["dummy"] for c in ours], [COLLEAGUE])
			cockpit_chat.test_answer(channel, COLLEAGUE, delay=0)
		frappe.set_user(MANAGER)
		last = gm.get_cockpit_chat_messages()["messages"][-1]
		self.assertEqual(last["owner"], COLLEAGUE)
		self.assertIn(last["text"], cockpit_chat.TEST_ANSWERS)

	def test_test_people_answer_in_direct_messages(self):
		from unittest.mock import patch

		from phamos.cockpits import cockpit_chat

		frappe.set_user(COLLEAGUE)
		gm.open_cockpit_chat()
		frappe.set_user(MANAGER)
		gm.open_cockpit_chat()
		answers = "phamos.cockpits.cockpit_chat.test_answer"
		conf = {"ophice_dummies": [{"user": COLLEAGUE, "x": 1, "y": 1}], "ophice_dummies_answer_in_channels": 1}
		with patch.dict(frappe.conf, conf):
			with patch("frappe.enqueue") as enqueue, patch("random.random", return_value=0):
				dm = gm.send_cockpit_chat_conversation_message("Lunch?", user=COLLEAGUE)["channel"]
			ours = [c for c in enqueue.call_args_list if c.args[0] == answers]
			self.assertEqual([(c.kwargs["dummy"], c.kwargs["channel"]) for c in ours], [(COLLEAGUE, dm)])
			cockpit_chat.test_answer(dm, COLLEAGUE, delay=0)
		frappe.set_user(MANAGER)
		last = gm.get_cockpit_chat_conversation(dm)["messages"][-1]
		self.assertEqual(last["owner"], COLLEAGUE)
		self.assertIn(last["text"], cockpit_chat.TEST_ANSWERS)
