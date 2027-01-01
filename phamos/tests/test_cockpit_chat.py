# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The cockpit chat: one private Raven channel per cockpit, linked to its department, for those
who may open the cockpit. First cockpit: General Management."""

from unittest import skipUnless

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import cockpit_chat as api
from phamos.setup.general_management import GENERAL_MANAGEMENT_ROLE

MANAGER = "cockpit-chat-manager@example.com"
COLLEAGUE = "cockpit-chat-colleague@example.com"
OUTSIDER = "cockpit-chat-outsider@example.com"  # Raven user without the cockpit's role
SELLER = "cockpit-chat-seller@example.com"  # in the Sales Cockpit's chat (#2472)
SALES_DEPARTMENT_NAME = "Cockpit Chat Sales Test"
GM = "general-management"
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
		_ensure_user(SELLER, ("Raven User", "Sales User"))
		self._settings = {
			(doctype, field): frappe.db.get_single_value(doctype, field)
			for doctype, field in (
				("phamos Settings", "enable_issue_chat"),
				("phamos Settings", "issue_chat_workspace"),
				("Cockpit Settings", "general_management_department"),
				("Cockpit Settings", "sales_department"),
				("Cockpit Settings", "personal_chat_channel"),
			)
		}
		if not frappe.db.exists("Raven Workspace", WORKSPACE):
			frappe.get_doc({"doctype": "Raven Workspace", "workspace_name": WORKSPACE, "type": "Private"}).insert(
				ignore_permissions=True
			)
		company = frappe.db.get_value("Company", "phamos", "name") or (frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name"))
		self.department = self._department(DEPARTMENT_NAME, company)
		self.sales_department = self._department(SALES_DEPARTMENT_NAME, company)
		frappe.db.set_single_value("phamos Settings", "enable_issue_chat", 1)
		frappe.db.set_single_value("phamos Settings", "issue_chat_workspace", WORKSPACE)
		frappe.db.set_single_value("Cockpit Settings", "general_management_department", self.department)
		frappe.db.set_single_value("Cockpit Settings", "sales_department", self.sales_department)

	@staticmethod
	def _department(name, company):
		return frappe.db.get_value("Department", {"department_name": name, "company": company}) or (
			frappe.get_doc({"doctype": "Department", "department_name": name, "company": company})
			.insert(ignore_permissions=True)
			.name
		)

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
			api.get_cockpit_chat_messages(GM)  # not opened yet
		state = api.open_cockpit_chat(GM)
		channel = frappe.get_doc("Raven Channel", state["channel"])
		self.assertEqual(channel.type, "Private")
		# "-<department>" added when the site already has a chat of that name
		self.assertTrue(channel.channel_name.startswith("general-management-cockpit"))
		self.assertEqual((channel.linked_doctype, channel.linked_document), ("Department", self.department))
		self.assertEqual(_members(channel.name), {MANAGER})
		self.assertEqual([m["text"] for m in state["messages"]], ["Chat of the General Management Cockpit"])

		frappe.set_user(COLLEAGUE)
		state = api.open_cockpit_chat(GM)
		self.assertEqual(state["channel"], channel.name)
		self.assertEqual(_members(channel.name), {MANAGER, COLLEAGUE})
		self.assertEqual({m["user"] for m in state["members"]}, {MANAGER, COLLEAGUE})
		self.assertEqual(frappe.db.count("Raven Channel", {"linked_doctype": "Department", "linked_document": self.department}), 1)

	def test_messages_and_threads(self):
		frappe.set_user(MANAGER)
		api.open_cockpit_chat(GM)
		sent = api.send_cockpit_chat_message(GM, "Board meeting moves to Friday")
		self.assertEqual(sent["text"], "Board meeting moves to Friday")

		frappe.set_user(COLLEAGUE)
		api.open_cockpit_chat(GM)
		reply = api.send_cockpit_chat_reply(GM, sent["name"], "Fine with me")
		thread = api.get_cockpit_chat_thread(GM, sent["name"])
		self.assertEqual([m["name"] for m in thread["messages"]], [reply["name"]])
		latest = api.get_cockpit_chat_messages(GM)["messages"]
		self.assertEqual(latest[-1]["replies"], 1)

	def test_only_the_cockpit_chat_and_only_its_people(self):
		frappe.set_user(MANAGER)
		channel_id = api.open_cockpit_chat(GM)["channel"]
		other = frappe.get_all("Raven Message", filters={"channel_id": ("!=", channel_id)}, pluck="name", limit=1)
		if other:
			with self.assertRaises(frappe.PermissionError):
				api.get_cockpit_chat_thread(GM, other[0])

		frappe.set_user(OUTSIDER)
		with self.assertRaises(frappe.PermissionError):
			api.open_cockpit_chat(GM)

		# nor can a member add them in Raven
		frappe.set_user("Administrator")
		outsider = frappe.db.get_value("Raven User", {"user": OUTSIDER}, "name")
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc({"doctype": "Raven Channel Member", "channel_id": channel_id, "user_id": outsider}).insert(
				ignore_permissions=True
			)

	def test_status_and_chats_with_the_people_in_it(self):
		frappe.set_user(COLLEAGUE)
		api.open_cockpit_chat(GM)
		frappe.set_user(MANAGER)
		people = {m["user"]: m for m in api.open_cockpit_chat(GM)["members"]}
		self.assertEqual(set(people), {MANAGER, COLLEAGUE})
		self.assertIn("online", people[COLLEAGUE])
		self.assertIn("status", people[COLLEAGUE])
		self.assertFalse(people[COLLEAGUE]["has_dm"])
		chats = api.get_cockpit_chat_person(GM, COLLEAGUE)
		self.assertIsNone(chats["dm"])
		# the cockpit chat itself is one we share
		cockpit = api.get_cockpit_chat_messages(GM)["channel"]
		self.assertIn(cockpit, [c["channel"] for c in chats["chats"]])

		# the first message starts our direct message; then it is written and read like any chat
		sent = api.send_cockpit_chat_conversation_message(GM, "Lunch?", user=COLLEAGUE)
		dm = sent["channel"]
		self.assertEqual(api.get_cockpit_chat_person(GM, COLLEAGUE)["dm"]["channel"], dm)
		self.assertTrue({m["user"]: m for m in api.get_cockpit_chat_messages(GM)["members"]}[COLLEAGUE]["has_dm"])
		api.send_cockpit_chat_conversation_message(GM, "At 12?", channel=dm)
		self.assertEqual([m["text"] for m in api.get_cockpit_chat_conversation(GM, dm)["messages"]], ["Lunch?", "At 12?"])
		reply = api.send_cockpit_chat_conversation_reply(GM, sent["message"]["name"], "Or 13:00")
		self.assertEqual(
			[m["name"] for m in api.get_cockpit_chat_conversation_thread(GM, sent["message"]["name"])["messages"]], [reply["name"]]
		)

		# only people in this chat, not myself, and only chats I am in
		with self.assertRaises(frappe.PermissionError):
			api.get_cockpit_chat_person(GM, OUTSIDER)
		with self.assertRaises(frappe.PermissionError):
			api.get_cockpit_chat_person(GM, MANAGER)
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
				api.get_cockpit_chat_conversation(GM, foreign)

	def test_a_direct_message_starts_only_with_someone_in_the_cockpit_chat(self):
		for user in (COLLEAGUE, MANAGER):
			frappe.set_user(user)
			api.open_cockpit_chat(GM)
		with self.assertRaises(frappe.PermissionError):
			api.send_cockpit_chat_conversation_message(GM, "Hi", user=OUTSIDER)
		self.assertTrue(api.send_cockpit_chat_conversation_message(GM, "Hi", user=COLLEAGUE)["channel"])

	def test_test_people_answer_only_with_the_site_config(self):
		from unittest.mock import patch

		from phamos.cockpits import cockpit_chat

		frappe.set_user(COLLEAGUE)
		api.open_cockpit_chat(GM)
		frappe.set_user(MANAGER)
		api.open_cockpit_chat(GM)
		channel = api.get_cockpit_chat_messages(GM)["channel"]
		dummies = {"ophice_dummies": [{"user": COLLEAGUE, "x": 1, "y": 1}]}
		answers = "phamos.cockpits.cockpit_chat.test_answer"
		with patch.dict(frappe.conf, {**dummies, "ophice_dummies_answer_in_channels": 0}), patch("frappe.enqueue") as enqueue:
			api.send_cockpit_chat_message(GM, "Off")
			self.assertNotIn(answers, [c.args[0] for c in enqueue.call_args_list])  # the answers are off
		with patch.dict(frappe.conf, {**dummies, "ophice_dummies_answer_in_channels": 1}):
			with patch("frappe.enqueue") as enqueue, patch("random.random", return_value=0):
				api.send_cockpit_chat_message(GM, "Who joins on Friday?")
			ours = [c for c in enqueue.call_args_list if c.args[0] == answers]
			self.assertEqual([c.kwargs["dummy"] for c in ours], [COLLEAGUE])
			cockpit_chat.test_answer(channel, COLLEAGUE, delay=0)
		frappe.set_user(MANAGER)
		last = api.get_cockpit_chat_messages(GM)["messages"][-1]
		self.assertEqual(last["owner"], COLLEAGUE)
		self.assertIn(last["text"], cockpit_chat.TEST_ANSWERS)

	def test_test_people_answer_in_direct_messages(self):
		from unittest.mock import patch

		from phamos.cockpits import cockpit_chat

		frappe.set_user(COLLEAGUE)
		api.open_cockpit_chat(GM)
		frappe.set_user(MANAGER)
		api.open_cockpit_chat(GM)
		answers = "phamos.cockpits.cockpit_chat.test_answer"
		conf = {"ophice_dummies": [{"user": COLLEAGUE, "x": 1, "y": 1}], "ophice_dummies_answer_in_channels": 1}
		with patch.dict(frappe.conf, conf):
			with patch("frappe.enqueue") as enqueue, patch("random.random", return_value=0):
				dm = api.send_cockpit_chat_conversation_message(GM, "Lunch?", user=COLLEAGUE)["channel"]
			ours = [c for c in enqueue.call_args_list if c.args[0] == answers]
			self.assertEqual([(c.kwargs["dummy"], c.kwargs["channel"]) for c in ours], [(COLLEAGUE, dm)])
			cockpit_chat.test_answer(dm, COLLEAGUE, delay=0)
		frappe.set_user(MANAGER)
		last = api.get_cockpit_chat_conversation(GM, dm)["messages"][-1]
		self.assertEqual(last["owner"], COLLEAGUE)
		self.assertIn(last["text"], cockpit_chat.TEST_ANSWERS)

	def test_a_department_cockpit_has_its_own_chat_among_its_roles(self):
		frappe.set_user(SELLER)
		state = api.open_cockpit_chat("sales")
		channel = frappe.get_doc("Raven Channel", state["channel"])
		self.assertEqual((channel.linked_doctype, channel.linked_document), ("Department", self.sales_department))
		self.assertTrue(channel.channel_name.startswith("sales-cockpit"))
		self.assertEqual(state["title"], "Chat of the Sales Cockpit")
		api.send_cockpit_chat_message("sales", "Pipeline review at 10?")
		self.assertEqual(api.get_cockpit_chat_messages("sales")["messages"][-1]["text"], "Pipeline review at 10?")
		# not the General Management chat
		with self.assertRaises(frappe.PermissionError):
			api.open_cockpit_chat(GM)

		# The General Management people have no Sales role: not in the Sales chat, and Raven's own
		# "add member" refuses them too.
		frappe.set_user(MANAGER)
		with self.assertRaises(frappe.PermissionError):
			api.open_cockpit_chat("sales")
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc({"doctype": "Raven Channel Member", "channel_id": channel.name, "user_id": MANAGER}).insert()

		with self.assertRaises(frappe.ValidationError):
			api.open_cockpit_chat("no-such-cockpit")

	def test_the_team_cockpit_shows_the_chat_of_its_team(self):
		from unittest.mock import patch

		team = frappe.db.exists("Team", "Cockpit Chat Test Team") or (
			frappe.get_doc({"doctype": "Team", "team_name": "Cockpit Chat Test Team"}).insert(ignore_permissions=True).name
		)
		teams = "phamos.cockpits.teams"
		# General Management may open every team's chat (#1978); the team has no people of its own here.
		with patch(f"{teams}.available_teams", return_value=[team]), patch(f"{teams}.active_team", return_value=team):
			frappe.set_user(MANAGER)
			state = api.open_cockpit_chat("team")
			channel = frappe.get_doc("Raven Channel", state["channel"])
			# the team chat of #1978: the same channel the team's chat button opens
			self.assertEqual((channel.linked_doctype, channel.linked_document), ("Team", team))
			self.assertEqual(state["title"], f"Chat of team {team}")
			api.send_cockpit_chat_message("team", "Stand-up moved to 9:30")
			self.assertEqual(api.get_cockpit_chat_messages("team")["messages"][-1]["text"], "Stand-up moved to 9:30")
		# someone with no team may not use it
		with patch(f"{teams}.available_teams", return_value=[]):
			frappe.set_user(OUTSIDER)
			with self.assertRaises(frappe.PermissionError):
				api.open_cockpit_chat("team")

	def test_a_department_chat_is_archived_when_its_cockpit_moves_to_another_department(self):
		frappe.set_user(SELLER)
		channel = api.open_cockpit_chat("sales")["channel"]
		frappe.set_user("Administrator")
		other = self._department("Cockpit Chat Sales Test 2", frappe.db.get_value("Department", self.sales_department, "company"))

		def move_sales_to(department):
			settings = frappe.get_doc("Cockpit Settings")
			settings.sales_department = department
			settings.save()

		move_sales_to(other)
		self.assertTrue(frappe.db.get_value("Raven Channel", channel, "is_archived"))
		# the new department gets its own chat, though the old one still holds "sales-cockpit"
		frappe.set_user(SELLER)
		new = frappe.get_doc("Raven Channel", api.open_cockpit_chat("sales")["channel"])
		self.assertNotEqual(new.name, channel)
		self.assertEqual(new.linked_document, other)
		frappe.set_user("Administrator")
		# back on the old department: opening the chat restores it, with its history
		move_sales_to(self.sales_department)
		frappe.set_user(SELLER)
		self.assertEqual(api.open_cockpit_chat("sales")["channel"], channel)
		self.assertFalse(frappe.db.get_value("Raven Channel", channel, "is_archived"))

	def _open_channel(self, name):
		return (
			frappe.get_doc(
				{"doctype": "Raven Channel", "channel_name": name, "type": "Open", "workspace": WORKSPACE}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def test_the_personal_cockpit_shows_the_channel_linked_in_its_settings(self):
		from phamos.api import personal_cockpit

		# nothing linked: no Chat item, and the chat refuses
		frappe.db.set_single_value("Cockpit Settings", "personal_chat_channel", None)
		frappe.set_user(OUTSIDER)
		self.assertFalse(personal_cockpit.has_chat())
		self.assertRaises(frappe.ValidationError, api.open_cockpit_chat, "personal")

		frappe.set_user("Administrator")
		square = self._open_channel("cockpit-chat-town-square")
		frappe.db.set_single_value("Cockpit Settings", "personal_chat_channel", square)
		# any System User, without a cockpit role: opening the page joins the channel
		frappe.set_user(OUTSIDER)
		self.assertTrue(personal_cockpit.has_chat())
		state = api.open_cockpit_chat("personal")
		self.assertEqual(state["channel"], square)
		self.assertEqual(state["title"], "cockpit-chat-town-square")
		self.assertIn(OUTSIDER, _members(square))
		message = api.send_cockpit_chat_message("personal", "Hello square")
		self.assertEqual(message["text"], "Hello square")
		self.assertIn(message["name"], [m["name"] for m in api.get_cockpit_chat_messages("personal")["messages"]])

	def test_the_personal_cockpit_chat_is_never_a_direct_message_or_for_customers(self):
		from phamos.api import personal_cockpit

		self.assertFalse(personal_cockpit.can_open_chat("Guest"))
		website_user = "cockpit-chat-customer@example.com"
		if not frappe.db.exists("User", website_user):
			frappe.get_doc(
				{"doctype": "User", "email": website_user, "first_name": "Customer", "user_type": "Website User", "send_welcome_email": 0}
			).insert(ignore_permissions=True)
		self.assertFalse(personal_cockpit.can_open_chat(website_user))
		self.assertTrue(personal_cockpit.can_open_chat(OUTSIDER))

		from raven.api.raven_channel import create_direct_message_channel

		frappe.set_user(MANAGER)
		dm = create_direct_message_channel(COLLEAGUE)
		frappe.set_user("Administrator")
		settings = frappe.get_doc("Cockpit Settings")
		settings.personal_chat_channel = dm
		self.assertRaises(frappe.ValidationError, settings.validate)
		# linked by hand anyway: the cockpit treats it as no chat
		frappe.db.set_single_value("Cockpit Settings", "personal_chat_channel", dm)
		self.assertFalse(personal_cockpit.has_chat())

	def _implementation(self):
		# only what the chat needs, as test_configurator_catalog makes one
		doc = frappe.get_doc(
			{"doctype": "Implementation", "name": "CC-CHAT-TEST", "customer": frappe.db.get_value("Customer", {}, "name"), "status": "Open"}
		)
		doc.db_insert()
		return doc

	@staticmethod
	def _set_status(implementation, status):
		"""As a save does, without the Implementation's other on_update work."""
		from phamos.cockpits import cockpit_chat

		doc = frappe.get_doc("Implementation", implementation)
		doc._doc_before_save = frappe.copy_doc(doc)
		doc.status = status
		doc.db_update()
		cockpit_chat.on_implementation_update(doc)

	def test_an_implementation_has_its_own_chat_for_phamos_staff(self):
		from phamos.setup.implementation_cockpit import IMPLEMENTATION_ROLE

		consultant = "cockpit-chat-consultant@example.com"
		_ensure_user(consultant, ("Raven User", IMPLEMENTATION_ROLE))
		implementation = self._implementation()
		key = f"implementation:{implementation.name}"
		# without its Implementation, or with a record where none belongs, there is no chat
		self.assertRaises(frappe.ValidationError, api.open_cockpit_chat, "implementation")
		self.assertRaises(frappe.ValidationError, api.open_cockpit_chat, f"sales:{implementation.name}")

		frappe.set_user(consultant)
		state = api.open_cockpit_chat(key)
		channel = frappe.get_doc("Raven Channel", state["channel"])
		self.assertEqual((channel.linked_doctype, channel.linked_document), ("Implementation", implementation.name))
		self.assertEqual(channel.type, "Private")
		self.assertIn(consultant, _members(channel.name))
		self.assertEqual(api.open_cockpit_chat(key)["channel"], channel.name)  # one per Implementation

		# staff without the cockpit role: neither the page nor Raven's "add member" lets them in
		frappe.set_user(OUTSIDER)
		self.assertRaises(frappe.PermissionError, api.open_cockpit_chat, key)
		frappe.set_user("Administrator")
		self.assertRaises(
			frappe.PermissionError,
			frappe.get_doc({"doctype": "Raven Channel Member", "channel_id": channel.name, "user_id": OUTSIDER}).insert,
			ignore_permissions=True,
		)

	def test_a_closed_implementation_archives_its_chat(self):
		from phamos.setup.implementation_cockpit import IMPLEMENTATION_ROLE

		consultant = "cockpit-chat-consultant@example.com"
		_ensure_user(consultant, ("Raven User", IMPLEMENTATION_ROLE))
		implementation = self._implementation()
		frappe.set_user(consultant)
		channel = api.open_cockpit_chat(f"implementation:{implementation.name}")["channel"]
		frappe.set_user("Administrator")

		self.assertIn(
			"phamos.cockpits.cockpit_chat.on_implementation_update",
			frappe.get_hooks("doc_events")["Implementation"]["on_update"],
		)
		self._set_status(implementation.name, "Completed")
		self.assertTrue(frappe.db.get_value("Raven Channel", channel, "is_archived"))
		frappe.set_user(consultant)
		self.assertRaises(frappe.ValidationError, api.open_cockpit_chat, f"implementation:{implementation.name}")

		frappe.set_user("Administrator")
		self._set_status(implementation.name, "Reactivated")
		self.assertFalse(frappe.db.get_value("Raven Channel", channel, "is_archived"))

	def test_replies_quote_mentions_tag_and_reactions_are_ravens(self):
		frappe.set_user(COLLEAGUE)
		api.open_cockpit_chat(GM)
		frappe.set_user(MANAGER)
		channel = api.open_cockpit_chat(GM)["channel"]
		first = api.send_cockpit_chat_message(GM, "Who takes the audit?")

		# a reply quotes the message, as Raven does
		colleague = frappe.utils.get_fullname(COLLEAGUE)
		answer = api.send_cockpit_chat_message(
			GM, f"@{colleague} could you?", reply_to=first["name"], mentions=frappe.as_json([COLLEAGUE, OUTSIDER])
		)
		self.assertEqual(answer["reply_to"]["name"], first["name"])
		self.assertEqual(answer["reply_to"]["text"], "Who takes the audit?")
		doc = frappe.get_doc("Raven Message", answer["name"])
		self.assertTrue(doc.is_reply)
		# only people in the chat are tagged; Raven notifies them
		self.assertEqual([m.user for m in doc.mentions], [COLLEAGUE])
		self.assertIn('data-type="userMention"', doc.text)
		self.assertEqual(answer["text"], f"@{colleague} could you?")

		# a reply to a message of another chat is refused
		other = frappe.get_doc(
			{"doctype": "Raven Channel", "channel_name": "cockpit-chat-elsewhere", "type": "Open", "workspace": WORKSPACE}
		).insert(ignore_permissions=True)
		elsewhere = frappe.get_doc(
			{"doctype": "Raven Message", "channel_id": other.name, "message_type": "Text", "text": "<p>x</p>"}
		).insert(ignore_permissions=True)
		self.assertRaises(frappe.PermissionError, api.send_cockpit_chat_message, GM, "hi", reply_to=elsewhere.name)

		# reactions: Raven's own; a second click takes mine back
		self.assertEqual(api.react_cockpit_chat_message(GM, first["name"], "👍"), [{"emoji": "👍", "count": 1, "users": [MANAGER]}])
		frappe.set_user(COLLEAGUE)
		self.assertEqual(api.react_cockpit_chat_message(GM, first["name"], "👍")[0]["count"], 2)
		shown = next(m for m in api.get_cockpit_chat_messages(GM)["messages"] if m["name"] == first["name"])
		self.assertEqual(sorted(shown["reactions"][0]["users"]), sorted([MANAGER, COLLEAGUE]))
		self.assertEqual(api.react_cockpit_chat_message(GM, first["name"], "👍")[0]["users"], [MANAGER])
		self.assertRaises(frappe.ValidationError, api.react_cockpit_chat_message, GM, first["name"], "<b>")
		self.assertRaises(frappe.PermissionError, api.react_cockpit_chat_message, GM, elsewhere.name, "👍")
		self.assertEqual(channel, frappe.db.get_value("Raven Message", first["name"], "channel_id"))

	def test_the_person_window_quotes_and_reacts_too(self):
		for user in (COLLEAGUE, MANAGER):
			frappe.set_user(user)
			api.open_cockpit_chat(GM)
		first = api.send_cockpit_chat_conversation_message(GM, "Hi", user=COLLEAGUE)
		dm = first["channel"]
		answer = api.send_cockpit_chat_conversation_message(GM, "Still there?", channel=dm, reply_to=first["message"]["name"])
		self.assertEqual(answer["message"]["reply_to"]["name"], first["message"]["name"])
		self.assertEqual(api.react_cockpit_chat_conversation_message(GM, first["message"]["name"], "👀")[0]["users"], [MANAGER])
		frappe.set_user(SELLER)  # not in our direct message
		with self.assertRaises(frappe.PermissionError):
			api.react_cockpit_chat_conversation_message(GM, first["message"]["name"], "👀")
