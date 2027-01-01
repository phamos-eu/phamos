# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""phamos Issue Assistant, part one (#2111): setup, intake, assignment, the AI gate and the brief."""

from unittest.mock import patch

import frappe
from frappe.utils import cstr
from phamos.tests.compat import FrappeTestCase

from phamos.ai_agents import runner
from phamos.ai_agents.agents import issue as assistant
from phamos.setup import issue_assistant as setup
from phamos.tests.utils import without_raven_bots

CUSTOMER = "Issue Assistant Test Customer"
DESK_USER = "issue-assistant-desk@example.com"
WEBSITE_USER = "issue-assistant-web@example.com"


def make_user(email, user_type):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"user_type": user_type,
				"send_welcome_email": 0,
				"roles": [{"role": "Support Team"}] if user_type == "System User" else [],
			}
		).insert(ignore_permissions=True)
	return email


def link_test_bot():
	"""Migrate creates no Raven Bot: the bot is made by hand and linked on the AI Agent. The tests use
	the one linked on the site, or make one (rolled back with the test)."""
	agent = frappe.get_doc("AI Agent", setup.ASSISTANT_NAME)
	if agent.raven_bot and frappe.db.exists("Raven Bot", agent.raven_bot):
		return agent.raven_bot
	if not frappe.db.exists("Raven Bot", setup.ASSISTANT_NAME):
		frappe.get_doc({"doctype": "Raven Bot", "bot_name": setup.ASSISTANT_NAME}).insert(ignore_permissions=True)
	agent.db_set("raven_bot", setup.ASSISTANT_NAME)
	return setup.ASSISTANT_NAME


class IssueAssistantTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		# an assignment mail is sent at once in tests and commits the transaction
		patch("frappe.desk.form.assign_to.notify_assignment").start()
		patch("phamos.ai_agents.runner.frappe.publish_realtime").start()
		# no test talks to Mistral; TestClassify patches its own answers on top (#2113)
		patch("phamos.ai_agents.agents.issue_classify.llm.chat_json", return_value=({}, "mistral-test")).start()
		setup.after_migrate()
		self.bot = link_test_bot()
		self.settings = frappe.get_single(setup.SETTINGS)
		self.settings.enabled = 1
		self.settings.scope_projects = []
		self.settings.scope_issue_types = []
		self.settings.save(ignore_permissions=True)
		self.assistant = self.settings.assistant_user
		# the tests switch Implementations on themselves; entries made on the site by hand (#2114) would
		# limit what the assistant may read (rolled back in tearDown)
		frappe.db.delete("User Permission", {"user": self.assistant})
		frappe.clear_cache(user=self.assistant)
		self.addCleanup(frappe.clear_cache, user=self.assistant)
		make_user(DESK_USER, "System User")
		make_user(WEBSITE_USER, "Website User")
		if not frappe.db.exists("Customer", CUSTOMER):
			frappe.get_doc(
				{"doctype": "Customer", "customer_name": CUSTOMER,
				 "customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
				 "territory": frappe.db.get_value("Territory", {"is_group": 0})}
			).insert(ignore_permissions=True)
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 0)

	def tearDown(self):
		patch.stopall()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	INTAKE_IMPLEMENTATION = "IA-INTAKE-TEST"

	def implementation(self, name=None, customer=CUSTOMER, switched_on=True, stakeholder_email=None):
		"""An Implementation of the test Customer, by default switched on for the assistant (#2114)."""
		name = name or self.INTAKE_IMPLEMENTATION
		if not frappe.db.exists("Implementation", name):
			frappe.get_doc({"doctype": "Implementation", "name": name, "customer": customer, "status": "Open"}).db_insert()
			if stakeholder_email:
				frappe.get_doc({"doctype": "Implementation Stakeholder", "parent": name, "parenttype": "Implementation",
					"parentfield": "stakeholders", "email": stakeholder_email,
					"stakeholder_organisation": "Customer"}).db_insert()
		if switched_on:
			setup.switch_on_implementation(name, self.assistant)
		return name

	def issue(self, **values):
		with patch("phamos.ai_agents.runner.enqueue_run") as enqueue:
			doc = frappe.get_doc({"doctype": "Issue", "subject": "Assistant test", **values}).insert(
				ignore_permissions=True
			)
		self.enqueued = enqueue
		return doc

	def run_assistant(self, doc):
		run = runner.run_now("Issue", doc.name, trigger="Insert")
		self.assertEqual(run.status, "Completed", run.error)
		return run

	def assignees(self, doc):
		return set(
			frappe.get_all(
				"ToDo",
				filters={"reference_type": "Issue", "reference_name": doc.name, "status": "Open"},
				pluck="allocated_to",
			)
		)


class TestSetup(IssueAssistantTestCase):
	def test_setup_runs_twice_without_duplicates(self):
		setup.after_migrate()
		self.assertEqual(frappe.db.count("AI Agent", {"applies_to_doctype": "Issue"}), 1)
		self.assertEqual(frappe.db.count("AI Skill", {"agent": setup.ASSISTANT_NAME, "handler": "check_gate"}), 1)
		self.assertTrue(frappe.get_meta("Customer").has_field(setup.AI_ALLOWED_FIELD))
		self.assertTrue(frappe.db.exists("User", self.assistant))

	def test_migrate_creates_no_raven_bot(self):
		# the bot is made by hand and linked on the AI Agent. With no bot under the default name (renamed:
		# its Raven User kept the name, so creating it failed on phamos.frappe.cloud), migrate must create
		# none and leave the agent's link alone. No site data is changed: the bot is only hidden.
		linked = frappe.db.get_value("AI Agent", setup.ASSISTANT_NAME, "raven_bot")
		doc = self.issue(raised_by=DESK_USER)
		with without_raven_bots():
			setup.after_migrate()
			checks = {c["key"]: c for c in assistant.manual_checks(doc)}
		self.assertEqual(frappe.db.get_value("AI Agent", setup.ASSISTANT_NAME, "raven_bot"), linked)
		# the manual-run dialog names what is missing, without blocking the start
		self.assertFalse(checks["raven_bot"]["ok"])
		self.assertNotIn("raven_bot", assistant.AUTO_KEYS)

	def test_linked_bot_shows_as_ok(self):
		checks = {c["key"]: c for c in assistant.manual_checks(self.issue(raised_by=DESK_USER))}
		self.assertTrue(checks["raven_bot"]["ok"])
		self.assertEqual(checks["raven_bot"]["current"], self.bot)

	def test_implementation_shows_on_every_issue_after_the_team(self):
		# the assistant fills it on e-mail Issues too (#2112), so it is no longer Phriend-only
		fields = [f.fieldname for f in frappe.get_meta("Issue").fields]
		self.assertEqual(fields[fields.index("custom_team") + 1], "custom_implementation")
		self.assertFalse(frappe.get_meta("Issue").get_field("custom_implementation").depends_on)

	def test_migrate_switches_on_no_implementation(self):
		# switching on is always done by hand, also for phamos' own Implementation (#2319)
		own = self.implementation("IA-OWN-TEST", switched_on=False)
		frappe.db.set_single_value("Phriend Settings", "system_implementation", own)
		frappe.db.set_global("issue_assistant_own_implementation_switched_on", None)  # the old once-flag
		before = frappe.db.count("User Permission", {"user": self.assistant, "allow": "Implementation"})
		setup.after_migrate()
		self.assertFalse(assistant.implementation_switched_on(own, self.assistant))
		self.assertEqual(frappe.db.count("User Permission", {"user": self.assistant, "allow": "Implementation"}), before)

	def test_role_cannot_delete_issues(self):
		doc = self.issue(raised_by=DESK_USER)
		self.assertTrue(frappe.has_permission("Issue", "write", doc=doc, user=self.assistant))
		self.assertFalse(frappe.has_permission("Issue", "delete", doc=doc, user=self.assistant))


class TestIntake(IssueAssistantTestCase):
	def test_new_issue_is_queued_only_when_enabled_and_in_scope(self):
		on = self.implementation()
		self.issue(raised_by=DESK_USER, custom_implementation=on)
		self.enqueued.assert_called_once()

		self.settings.enabled = 0
		self.settings.save(ignore_permissions=True)
		self.issue(raised_by=DESK_USER, custom_implementation=on)
		self.enqueued.assert_not_called()

		self.settings.enabled = 1
		self.settings.append("scope_issue_types", {"issue_type": self.issue_type()})
		self.settings.save(ignore_permissions=True)
		self.issue(raised_by=DESK_USER, custom_implementation=on)
		self.enqueued.assert_not_called()
		self.issue(raised_by=DESK_USER, issue_type=self.issue_type(), custom_implementation=on)
		self.enqueued.assert_called_once()

	def test_implementation_not_switched_on_is_left_alone(self):
		off = self.implementation("IA-INTAKE-OFF", switched_on=False)
		doc = self.issue(raised_by=DESK_USER, custom_implementation=off)
		self.enqueued.assert_not_called()
		self.assertEqual(self.assignees(doc), set())

	def test_issue_without_implementation_is_left_alone(self):
		self.implementation()
		self.issue(raised_by="someone@unknown.example")
		self.enqueued.assert_not_called()

	def test_email_of_a_stakeholder_finds_the_switched_on_implementation(self):
		self.implementation(stakeholder_email="ia-intake-stakeholder@customer.example")
		self.issue(raised_by="ia-intake-stakeholder@customer.example")
		self.enqueued.assert_called_once()

	def test_switching_off_stops_new_runs(self):
		on = self.implementation()
		frappe.db.delete("User Permission", {"user": self.assistant, "allow": "Implementation", "for_value": on})
		self.issue(raised_by=DESK_USER, custom_implementation=on)
		self.enqueued.assert_not_called()

	def test_switch_on_hides_nothing_else_from_the_assistant(self):
		on = self.implementation()
		off = self.implementation("IA-INTAKE-OFF", switched_on=False)
		doc = self.issue(raised_by=DESK_USER, custom_implementation=off)
		self.assertTrue(frappe.has_permission("Issue", "read", doc=doc, user=self.assistant))
		self.assertTrue(frappe.has_permission("Implementation", "read", doc=on, user=self.assistant))

	def issue_type(self):
		if not frappe.db.exists("Issue Type", "Assistant Test Type"):
			frappe.get_doc({"doctype": "Issue Type", "__newname": "Assistant Test Type"}).insert(ignore_permissions=True)
		return "Assistant Test Type"

	def test_assistant_and_desk_reporter_are_assigned(self):
		doc = self.issue(raised_by=DESK_USER)
		self.run_assistant(doc)
		self.assertEqual(self.assignees(doc), {self.assistant, DESK_USER})

	def test_website_user_reporter_is_not_assigned(self):
		doc = self.issue(raised_by=WEBSITE_USER)
		self.run_assistant(doc)
		self.assertEqual(self.assignees(doc), {self.assistant})

	def test_brief_is_kept_on_the_run(self):
		doc = self.issue(raised_by=DESK_USER)
		run = self.run_assistant(doc)
		self.assertIn(doc.name, run.summary)
		self.assertIn(DESK_USER, run.summary)


class TestGate(IssueAssistantTestCase):
	def test_sensitive_page_never_goes(self):
		doc = self.issue(raised_by=DESK_USER, phriend_ref_doctype="Employee")
		gate = assistant.model_allowed(doc)
		self.assertEqual((gate["allowed"], gate["reason"]), (False, assistant.SENSITIVE_PAGE))

	def test_customer_needs_the_switch(self):
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		self.assertEqual(assistant.model_allowed(doc)["reason"], assistant.CUSTOMER_NOT_ALLOWED)
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		gate = assistant.model_allowed(doc)
		self.assertEqual((gate["allowed"], gate["reason"]), (True, assistant.CUSTOMER_ALLOWED))

	def test_internal_desk_user_goes(self):
		# a Phriend report is inserted in the reporter's session, so they are its owner
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(DESK_USER)
		doc = self.issue(raised_by=DESK_USER, phriend_reported_by=DESK_USER, phriend_type="Bug")
		frappe.set_user("Administrator")
		self.assertEqual(assistant.model_allowed(doc)["reason"], assistant.INTERNAL)

	def test_reporter_field_sent_by_the_caller_is_not_trusted(self):
		doc = self.issue(raised_by=DESK_USER, phriend_reported_by=DESK_USER, phriend_type="Bug")
		self.assertEqual(doc.owner, "Administrator")
		self.assertEqual(assistant.model_allowed(doc)["reason"], assistant.UNKNOWN_SENDER)

	def test_issue_created_in_desk_by_staff_goes(self):
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(DESK_USER)
		doc = self.issue(raised_by=DESK_USER)
		frappe.set_user("Administrator")
		self.assertEqual(assistant.model_allowed(doc)["reason"], assistant.INTERNAL)

	def test_staff_address_in_an_email_is_not_internal(self):
		# an e-mail Issue is inserted by the system; its From header could be forged
		doc = self.issue(raised_by=DESK_USER)
		self.assertEqual(doc.owner, "Administrator")
		self.assertEqual(assistant.model_allowed(doc)["reason"], assistant.UNKNOWN_SENDER)

	def test_forwarded_report_is_not_internal(self):
		doc = self.issue(raised_by=DESK_USER, phriend_reported_by=DESK_USER, phriend_source_system="Other ERPNext")
		self.assertEqual(assistant.model_allowed(doc)["reason"], assistant.UNKNOWN_SENDER)

	def test_failed_gate_fails_closed(self):
		doc = self.issue(raised_by=DESK_USER)
		with patch.object(assistant, "model_allowed", side_effect=RuntimeError("boom")), patch(
			"phamos.ai_agents.runner.frappe.log_error"
		):
			run = self.run_assistant(doc)
		self.assertIn(frappe._("AI model not used: the check could not run."), run.summary)
		self.assertEqual(
			frappe.db.get_value("AI Skill", {"agent": setup.ASSISTANT_NAME, "handler": "check_gate"}, "on_fail"),
			"Stop Run",
		)

	def test_unknown_sender_does_not_go(self):
		doc = self.issue(raised_by="someone@unknown.example")
		gate = assistant.model_allowed(doc)
		self.assertEqual((gate["allowed"], gate["reason"]), (False, assistant.UNKNOWN_SENDER))

	def test_run_records_the_gate(self):
		doc = self.issue(raised_by="someone@unknown.example")
		run = self.run_assistant(doc)
		self.assertIn("gate_unknown_sender", run.run_flags)


class TestBriefInChat(IssueAssistantTestCase):
	def test_bot_posts_the_brief_in_the_issue_chat(self):
		if "raven" not in frappe.get_installed_apps():
			self.skipTest("Raven is not installed")
		if not frappe.get_all("Raven Workspace", limit=1):
			self.skipTest("No Raven Workspace")
		frappe.db.set_single_value("phamos Settings", "enable_issue_chat", 1)
		doc = self.issue(raised_by=DESK_USER)
		self.run_assistant(doc)
		channel = frappe.db.get_value("Raven Channel", {"linked_doctype": "Issue", "linked_document": doc.name})
		self.assertTrue(channel)
		bot_user = frappe.db.get_value("Raven Bot", self.bot, "raven_user")
		texts = frappe.get_all(
			"Raven Message", filters={"channel_id": channel, "is_bot_message": 1}, pluck="text"
		)
		self.assertTrue(any(doc.name in (t or "") for t in texts), texts)
		self.assertTrue(frappe.db.exists("Raven Channel Member", {"channel_id": channel, "user_id": bot_user}))


class TestBriefThread(IssueAssistantTestCase):
	"""#2231: the brief invites to its thread, the first reader joins, the reader's language, the source."""

	IMPLEMENTATION = "IA-BRIEF-THREAD"

	def setUp(self):
		super().setUp()
		if "raven" not in frappe.get_installed_apps() or not frappe.get_all("Raven Workspace", limit=1):
			self.skipTest("Raven with a workspace is needed")
		frappe.db.set_single_value("phamos Settings", "enable_issue_chat", 1)
		self.implementation(self.IMPLEMENTATION)
		frappe.db.set_value("Implementation", self.IMPLEMENTATION, "account_manager", DESK_USER)
		frappe.get_doc("User", DESK_USER).add_roles("Raven User")  # only Raven users can read the chat
		self.addCleanup(frappe.db.set_value, "User", DESK_USER, "language", frappe.db.get_value("User", DESK_USER, "language"))

	def brief_of(self, doc):
		channel = frappe.db.get_value("Raven Channel", {"linked_doctype": "Issue", "linked_document": doc.name})
		brief = frappe.db.get_value("Raven Message", {"channel_id": channel, "is_bot_message": 1,
			"text": ("like", f"%{doc.name}%")}, ["name", "text"], as_dict=True)
		return channel, brief

	def test_brief_invites_to_its_thread_and_the_reader_joins(self):
		doc = self.issue(raised_by=WEBSITE_USER, custom_implementation=self.IMPLEMENTATION)
		run = self.run_assistant(doc)
		self.assertNotIn(assistant.invitation_text(), run.summary, "the invitation is for the chat only")
		channel, brief = self.brief_of(doc)
		self.assertIn(frappe.utils.escape_html(assistant.invitation_text()), brief.text)
		raven_user = frappe.db.get_value("Raven User", {"user": DESK_USER}, "name") or DESK_USER
		self.assertTrue(frappe.db.exists("Raven Channel Member", {"channel_id": channel, "user_id": raven_user}))
		self.assertNotIn(DESK_USER, self.assignees(doc), "the reader joins the chat, nobody assigns them")
		self.assertTrue(frappe.db.exists("Raven Channel", {"name": brief.name, "is_thread": 1}))
		replies = frappe.get_all("Raven Message", filters={"channel_id": brief.name, "is_bot_message": 1}, pluck="text")
		self.assertTrue(any(frappe._("Ask me here.") in (t or "") for t in replies), replies)

	def test_its_own_thread_reply_queues_no_answer(self):
		from phamos.ai_agents.agents import issue_chat_answer as chat

		doc = self.issue(raised_by=WEBSITE_USER, custom_implementation=self.IMPLEMENTATION)
		self.run_assistant(doc)
		channel, brief = self.brief_of(doc)
		reply = frappe.get_last_doc("Raven Message", filters={"channel_id": brief.name, "is_bot_message": 1})
		self.assertTrue(chat.replies_to_bot(reply, setup.ASSISTANT_NAME), "under its brief, so only is_bot_message stops it")
		with patch.object(chat, "queue_answer") as queued:
			chat.on_raven_message(reply)
		queued.assert_not_called()
		self.assertFalse(frappe.db.exists("AI Agent Run", {"reference_name": doc.name, "trigger": chat.CHAT_TRIGGER}))

	def test_no_reader_no_thread(self):
		frappe.db.set_value("Implementation", self.IMPLEMENTATION, "account_manager", None)
		doc = self.issue(raised_by=WEBSITE_USER, custom_implementation=self.IMPLEMENTATION)
		self.run_assistant(doc)
		channel, brief = self.brief_of(doc)
		self.assertTrue(brief)
		self.assertFalse(frappe.db.exists("Raven Channel", {"name": brief.name, "is_thread": 1}))

	def test_suggested_person_comes_before_the_account_manager(self):
		ctx = frappe._dict(analysis={"classify": {"person": {"user": DESK_USER}}}, agent=frappe._dict(user=self.assistant),
			doc=frappe._dict(custom_implementation=None))
		self.assertEqual(assistant.first_reader(ctx), DESK_USER)
		ctx.analysis = {}
		ctx.doc = frappe._dict(custom_implementation=self.IMPLEMENTATION)
		self.assertEqual(assistant.first_reader(ctx), DESK_USER)  # the account manager

	def test_brief_in_the_readers_language(self):
		frappe.db.set_value("User", DESK_USER, "language", "de")
		doc = self.issue(raised_by=WEBSITE_USER, custom_implementation=self.IMPLEMENTATION)
		run = self.run_assistant(doc)
		self.assertTrue(run.summary.startswith(f"Erster Blick auf {doc.name}"), run.summary)

	def test_portal_issue_says_customer_portal(self):
		doc = frappe._dict(raised_by=WEBSITE_USER, via_customer_portal=1)
		self.assertEqual(assistant.source_text(doc), frappe._("Customer portal"))
		self.assertEqual(assistant.source_text(frappe._dict(raised_by=WEBSITE_USER)), frappe._("E-mail"))


class TestPolls(IssueAssistantTestCase):
	"""#2232: the brief's open questions as Raven polls; the first writer's vote applies."""

	IMPLEMENTATION = "IA-POLLS"
	READER_ONLY = "issue-assistant-poll-reader@example.com"

	def setUp(self):
		super().setUp()
		if "raven" not in frappe.get_installed_apps() or not frappe.get_all("Raven Workspace", limit=1):
			self.skipTest("Raven with a workspace is needed")
		frappe.db.set_single_value("phamos Settings", "enable_issue_chat", 1)
		self.implementation(self.IMPLEMENTATION)
		frappe.db.set_value("Implementation", self.IMPLEMENTATION, "account_manager", DESK_USER)
		frappe.get_doc("User", DESK_USER).add_roles("Raven User")
		if not frappe.db.exists("User", self.READER_ONLY):
			frappe.get_doc({"doctype": "User", "email": self.READER_ONLY, "first_name": "Poll Reader",
				"send_welcome_email": 0, "roles": [{"role": "Raven User"}]}).insert(ignore_permissions=True)
		self.projects = [frappe.get_doc({"doctype": "Project", "project_name": f"Poll Project {i}", "status": "Open",
			"custom_implementation": self.IMPLEMENTATION}).insert(ignore_permissions=True).name for i in (1, 2)]
		from phamos.ai_agents.agents import issue_polls

		self.polls = issue_polls

	def run_with_question(self):
		doc = self.issue(raised_by=WEBSITE_USER, custom_implementation=self.IMPLEMENTATION)
		run = self.run_assistant(doc)
		polls = (frappe.parse_json(run.analysis or "{}") or {}).get("polls") or {}
		self.assertEqual(len(polls), 1, polls)
		poll, entry = next(iter(polls.items()))
		return doc, poll, entry

	def vote(self, poll, entry, value, user=DESK_USER):
		option = next(o for o, v in entry["values"].items() if v == value)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(user)
		raven_user = frappe.db.get_value("Raven User", {"user": user}, "name") or user
		frappe.get_doc({"doctype": "Raven Poll Vote", "poll_id": poll, "user_id": raven_user,
			"vote_selection": [{"option": option}]}).insert(ignore_permissions=True)
		frappe.set_user("Administrator")

	def test_open_project_question_becomes_a_poll(self):
		doc, poll, entry = self.run_with_question()
		self.assertEqual(entry["field"], "project")
		self.assertEqual(sorted(v for v in entry["values"].values() if v != self.polls.NONE), sorted(self.projects))
		self.assertIn(self.polls.NONE, entry["values"].values())
		poll_doc = frappe.get_doc("Raven Poll", poll)
		self.assertEqual((poll_doc.is_multi_choice, poll_doc.is_anonymous, len(poll_doc.options)), (0, 0, 3))
		bot_user = frappe.db.get_value("Raven Bot", self.bot, "raven_user")
		self.assertEqual(frappe.db.get_value("Raven Message", entry["message"], "owner"), bot_user)

	def test_first_writers_vote_sets_the_project_and_closes(self):
		doc, poll, entry = self.run_with_question()
		self.vote(poll, entry, self.projects[1])
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "project"), self.projects[1])
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "modified_by"), DESK_USER)
		self.assertEqual(frappe.db.get_value("Raven Poll", poll, "is_disabled"), 1)
		# a colleague's later vote changes nothing
		second = "issue-assistant-poll-writer@example.com"
		if not frappe.db.exists("User", second):
			frappe.get_doc({"doctype": "User", "email": second, "first_name": "Poll Writer", "send_welcome_email": 0,
				"roles": [{"role": "Raven User"}, {"role": "Support Team"}]}).insert(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):  # Raven refuses votes on a closed poll
			self.vote(poll, entry, self.projects[0], user=second)
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "project"), self.projects[1])

	def test_vote_without_write_changes_nothing(self):
		doc, poll, entry = self.run_with_question()
		self.vote(poll, entry, self.projects[0], user=self.READER_ONLY)
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "project"))
		self.assertFalse(frappe.db.get_value("Raven Poll", poll, "is_disabled"))

	def test_a_failing_save_keeps_the_poll_open(self):
		doc, poll, entry = self.run_with_question()
		with patch.object(self.polls, "_apply", side_effect=frappe.ValidationError("no")), \
				patch("raven.api.raven_poll.publish_poll_update") as published:
			self.vote(poll, entry, self.projects[0])
		self.assertFalse(frappe.db.get_value("Raven Poll", poll, "is_disabled"))
		published.assert_not_called()  # no client was told it closed
		run = frappe.get_last_doc("AI Agent Run", filters={"reference_doctype": "Issue", "reference_name": doc.name})
		self.assertFalse(frappe.parse_json(run.analysis)["polls"][poll].get("decided_by"))

	def test_vote_naming_someone_else_decides_nothing(self):
		# a vote counts for whoever casts it; one naming a person with write rights changes nothing
		doc, poll, entry = self.run_with_question()
		option = next(o for o, v in entry["values"].items() if v == self.projects[0])
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(self.READER_ONLY)
		with self.assertRaises(frappe.ValidationError):  # Raven: "You can only vote for yourself"
			frappe.get_doc({"doctype": "Raven Poll Vote", "poll_id": poll,
				"user_id": frappe.db.get_value("Raven User", {"user": DESK_USER}, "name") or DESK_USER,
				"vote_selection": [{"option": option}]}).insert(ignore_permissions=True)
		# and apply_vote itself ignores a vote that isn't the session user's
		self.assertIsNone(self.polls.apply_vote(frappe._dict(poll_id=poll, user_id=DESK_USER,
			vote_selection=[frappe._dict(option=option)])))
		frappe.set_user("Administrator")
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "project"))
		self.assertFalse(frappe.db.get_value("Raven Poll", poll, "is_disabled"))

	def test_brief_promises_a_poll_only_where_one_follows(self):
		doc, poll, entry = self.run_with_question()
		run = frappe.get_last_doc("AI Agent Run", filters={"reference_doctype": "Issue", "reference_name": doc.name})
		self.assertEqual(cstr(run.summary).count("Vote in the poll below."), 1, run.summary)

	def test_none_of_these_only_closes(self):
		doc, poll, entry = self.run_with_question()
		self.vote(poll, entry, self.polls.NONE)
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "project"))
		self.assertEqual(frappe.db.get_value("Raven Poll", poll, "is_disabled"), 1)


class TestQueueAndStatus(IssueAssistantTestCase):
	"""#2278: runs don't wait behind the long queue; everyone who may read the Issue sees what the assistant does."""

	def test_runs_go_to_the_default_queue(self):
		doc = self.issue(raised_by=DESK_USER)
		from phamos.ai_agents import locks

		self.addCleanup(locks.release, "Issue", doc.name)  # the patched job never runs to release it
		with patch("phamos.ai_agents.runner.frappe.enqueue") as enqueue:
			result = runner.enqueue_run("Issue", doc.name, trigger="Manual")
		self.assertTrue(result["queued"], result)
		self.assertEqual(enqueue.call_args.kwargs["queue"], "default")

	def test_status_for_readers_of_the_issue(self):
		doc = self.issue(raised_by=DESK_USER)
		self.assertIsNone(assistant.get_assistant_status(doc.name))
		self.run_assistant(doc)
		status = assistant.get_assistant_status(doc.name)
		self.assertEqual(status["status"], "Completed")
		self.assertTrue(status["finished_at"])
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(WEBSITE_USER)  # can't read this Issue
		with self.assertRaises(frappe.PermissionError):
			assistant.get_assistant_status(doc.name)

	def test_failure_reason_for_staff_only(self):
		doc = self.issue(raised_by=WEBSITE_USER)
		frappe.get_doc({"doctype": runner.RUN_DOCTYPE, "agent": setup.ASSISTANT_NAME, "reference_doctype": "Issue",
			"reference_name": doc.name, "trigger": "Manual", "status": "Failed",
			"error": "Traceback: /home/frappe/secret.py"}).insert(ignore_permissions=True)
		self.assertIn("secret", assistant.get_assistant_status(doc.name)["error"])
		with patch.object(assistant, "is_desk_user", return_value=False):  # e.g. the reporter on the portal
			status = assistant.get_assistant_status(doc.name)
		self.assertEqual((status["status"], status["error"]), ("Failed", ""))


class TestManualRun(IssueAssistantTestCase):
	def checks(self, doc):
		return {c["key"]: c for c in assistant.get_manual_run_info(doc.name)["checks"]}

	def test_dialog_names_what_is_missing(self):
		self.settings.enabled = 0
		self.settings.save(ignore_permissions=True)
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		info = assistant.get_manual_run_info(doc.name)
		checks = {c["key"]: c for c in info["checks"]}
		self.assertFalse(info["would_start"])
		self.assertFalse(info["model_allowed"])
		self.assertFalse(checks["settings_enabled"]["ok"])
		self.assertFalse(checks["customer_ai_allowed"]["ok"])
		self.assertIn(CUSTOMER, checks["customer_ai_allowed"]["needed"])

	def test_all_green_is_not_an_override(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, custom_implementation=self.implementation())
		self.assertTrue(all(c["ok"] for c in self.checks(doc).values()))
		with patch("phamos.ai_agents.runner.frappe.enqueue"):
			result = assistant.start_manual_run(doc.name)
		self.assertTrue(result["queued"])
		run = frappe.get_doc("AI Agent Run", result["run"])
		self.assertEqual((run.trigger, run.manual_override), ("Manual", 0))
		frappe.cache.delete(frappe.cache.make_key(f"ai_agent_run_lock:Issue:{doc.name}"))

	def test_override_runs_past_the_gate_and_is_recorded(self):
		self.settings.enabled = 0
		self.settings.save(ignore_permissions=True)
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		reasons = [f"{c['label']}: {c['current']}" for c in self.checks(doc).values() if not c["ok"]]
		run = runner.run_now("Issue", doc.name, trigger="Manual", override_reasons=reasons)
		self.assertEqual(run.status, "Completed", run.error)
		self.assertEqual(run.manual_override, 1)
		self.assertIn(CUSTOMER, run.override_reasons)
		gate = frappe.parse_json(run.analysis)["gate"]
		self.assertEqual((gate["allowed"], gate["reason"], gate["checked_reason"]),
			(True, assistant.MANUAL_OVERRIDE, assistant.CUSTOMER_NOT_ALLOWED))
		self.assertIn("manual override", run.summary)

	def test_override_starts_a_disabled_agent(self):
		frappe.db.set_value("AI Agent", setup.ASSISTANT_NAME, "enabled", 0)
		doc = self.issue(raised_by=WEBSITE_USER)
		self.assertIsNone(runner.get_agent("Issue"))
		run = runner.run_now("Issue", doc.name, trigger="Manual", override_reasons=["AI Agent disabled"])
		self.assertEqual(run.status, "Completed", run.error)

	def test_implementation_switch_is_a_check_but_no_blocker(self):
		off = self.implementation("IA-INTAKE-OFF", switched_on=False)
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, custom_implementation=off)
		check = self.checks(doc)["implementation_on"]
		self.assertFalse(check["ok"])
		self.assertIn(off, check["needed"])
		self.assertFalse(assistant.get_manual_run_info(doc.name)["would_start"])
		run = runner.run_now("Issue", doc.name, trigger="Manual", override_reasons=[check["label"]])
		self.assertEqual(run.status, "Completed", run.error)

	def test_needs_write_permission(self):
		doc = self.issue(raised_by=WEBSITE_USER)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(WEBSITE_USER)
		with self.assertRaises(frappe.PermissionError):
			assistant.start_manual_run(doc.name)

	def test_run_result_shows_the_brief(self):
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		run = runner.run_now("Issue", doc.name, trigger="Manual", override_reasons=["x"])
		result = assistant.get_run_result(run.name)
		self.assertEqual((result.status, result.manual_override), ("Completed", 1))
		self.assertIn(doc.name, result.summary)
		self.assertIn(self.assistant, result.assigned)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(WEBSITE_USER)
		with self.assertRaises(frappe.PermissionError):
			assistant.get_run_result(run.name)


class TestClassify(IssueAssistantTestCase):
	"""#2113: the model reads the Issue; llm.chat_json is patched, nothing goes to the network."""

	OTHER_CUSTOMER = "Issue Assistant Other Customer"

	def setUp(self):
		super().setUp()
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		self.project = frappe.get_doc(
			{"doctype": "Project", "project_name": "Issue Assistant Classify Test", "customer": CUSTOMER,
			 "users": [{"user": DESK_USER}]}
		).insert(ignore_permissions=True).name
		if not frappe.db.exists("Customer", self.OTHER_CUSTOMER):
			frappe.get_doc(
				{"doctype": "Customer", "customer_name": self.OTHER_CUSTOMER,
				 "customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
				 "territory": frappe.db.get_value("Territory", {"is_group": 0})}
			).insert(ignore_permissions=True)
		self.issue_type = self.ensure_issue_type("Assistant Bug")

	def ensure_issue_type(self, name):
		if not frappe.db.exists("Issue Type", name):
			frappe.get_doc({"doctype": "Issue Type", "__newname": name}).insert(ignore_permissions=True)
		return name

	def answer(self, confidence="strong", person=DESK_USER, priority="High"):
		return {
			"summary": "The invoice print shows the wrong VAT.",
			"missing": ["which invoice"],
			"issue_type": {"value": self.issue_type, "confidence": confidence, "reason": "a defect"},
			"priority": {"value": priority, "confidence": confidence, "reason": "invoices go out today"},
			"person": {"user": person, "confidence": confidence, "reason": "project member"},
		}

	def classify(self, doc, answer=None, **run_args):
		with patch("phamos.ai_agents.agents.issue_classify.llm.chat_json",
				return_value=(answer or self.answer(), "mistral-test")) as chat:
			run = runner.run_now("Issue", doc.name, trigger=run_args.pop("trigger", "Insert"), **run_args)
		self.assertEqual(run.status, "Completed", run.error)
		self.chat = chat
		return run

	def test_playbook_is_in_the_prompt_and_recorded(self):
		# #2315: the active entries, in reading order, before the Issue; the run says which were used
		entries = [frappe._dict(name="PB-1", title="Triage first", content="Check for duplicates first."),
			frappe._dict(name="PB-2", title="Language", content="Answer in the reporter's language.")]
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		with patch("phamos.ai_agents.playbook.entries_for", return_value=entries) as read:
			run = self.classify(doc)
		read.assert_called_once_with(setup.ASSISTANT_NAME)
		prompt = self.chat.call_args.args[0]
		self.assertLess(prompt.index("Triage first"), prompt.index("Language"))
		self.assertLess(prompt.index("Check for duplicates first."), prompt.index("The Issue and the lists"))
		analysis = frappe.parse_json(run.analysis)
		self.assertEqual(analysis["classify"]["playbook"], {"used": ["PB-1", "PB-2"], "left_out": []})

	def test_gate_not_allowed_means_no_model_call(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 0)
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		run = self.classify(doc)
		self.chat.assert_not_called()
		self.assertIn(frappe._("AI model not used: AI processing is not allowed for customer {0}.").format(CUSTOMER),
			run.summary)
		self.assertFalse(run.llm_calls)

	def test_manual_override_calls_the_model(self):
		# decision 7: a manual override also sends the Issue to the model
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 0)
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		self.classify(doc, trigger="Manual", override_reasons=["Customer allows AI processing: No"])
		self.chat.assert_called_once()

	def test_type_set_when_empty_and_reporter_priority_stays(self):
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, project=self.project, priority="Low")
		run = self.classify(doc)
		doc.reload()
		self.assertEqual(doc.issue_type, self.issue_type)
		self.assertEqual(doc.priority, "Low")
		self.assertIn("issue_type", run.fields_set)
		self.assertNotIn("priority", run.fields_set)
		self.assertIn("High", run.summary)  # the disagreement is in the brief
		self.assertEqual((run.llm_calls, run.llm_model), (1, "mistral-test"))

	def test_review_confidence_writes_nothing(self):
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, project=self.project)
		self.classify(doc, self.answer(confidence="review"))
		doc.reload()
		self.assertFalse(doc.issue_type)
		self.assertNotIn(DESK_USER, self.assignees(doc))

	def test_strong_and_high_assigns_the_person(self):
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, project=self.project, priority="High")
		run = self.classify(doc)
		self.assertIn(DESK_USER, self.assignees(doc))
		self.assertIn(frappe._("Assigned {0}: {1}").format(frappe.utils.get_fullname(DESK_USER), "project member"),
			run.summary)

	def test_strong_and_medium_only_suggests(self):
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, project=self.project, priority="Medium")
		run = self.classify(doc)
		self.assertNotIn(DESK_USER, self.assignees(doc))
		self.assertIn(frappe.utils.get_fullname(DESK_USER), run.summary)

	def test_values_outside_the_lists_are_ignored(self):
		answer = self.answer()
		answer["issue_type"]["value"] = "Not A Type"
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, project=self.project)
		run = self.classify(doc, answer)
		doc.reload()
		self.assertFalse(doc.issue_type)
		self.assertNotIn("Not A Type", run.summary)

	def test_an_echoed_prompt_is_still_read(self):
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, project=self.project)
		run = self.classify(doc, {"issue": {}, "answer_format": self.answer()})
		self.assertIn("wrong VAT", run.summary)

	def test_person_outside_the_candidates_is_ignored(self):
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, project=self.project, priority="High")
		self.classify(doc, self.answer(person="someone-else@example.com"))
		self.assertEqual(self.assignees(doc), {self.assistant})

	def test_prompt_has_no_other_customer(self):
		self.issue(raised_by=WEBSITE_USER, customer=self.OTHER_CUSTOMER, subject="Other customer's Issue")
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, project=self.project)
		self.classify(doc)
		prompt = self.chat.call_args.args[0]
		self.assertIn(CUSTOMER, prompt)
		self.assertNotIn(self.OTHER_CUSTOMER, prompt)
		self.assertNotIn("Other customer's Issue", prompt)

	def test_screenshot_goes_as_image_only_when_allowed(self):
		png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		file_doc = frappe.get_doc({"doctype": "File", "file_name": f"phriend-{doc.name}.png", "is_private": 1,
			"attached_to_doctype": "Issue", "attached_to_name": doc.name, "content": png}).insert(ignore_permissions=True)
		self.addCleanup(lambda: frappe.delete_doc("File", file_doc.name, force=True, ignore_permissions=True))
		doc.db_set("phriend_screenshot", file_doc.file_url)
		self.classify(doc)
		self.assertEqual(self.chat.call_args.kwargs["images"], [("image/png", png)])

		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 0)
		self.classify(doc)
		self.chat.assert_not_called()

	def test_screenshot_of_another_record_is_not_read(self):
		from phamos.ai_agents.agents.issue_classify import screenshot_images

		png = b"\x89PNG\r\n\x1a\n" + b"1" * 32
		other = self.issue(raised_by=WEBSITE_USER, customer=self.OTHER_CUSTOMER, subject="Other customer's Issue")
		file_doc = frappe.get_doc({"doctype": "File", "file_name": f"phriend-{other.name}.png", "is_private": 1,
			"attached_to_doctype": "Issue", "attached_to_name": other.name, "content": png}).insert(ignore_permissions=True)
		self.addCleanup(lambda: frappe.delete_doc("File", file_doc.name, force=True, ignore_permissions=True))
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		doc.db_set("phriend_screenshot", file_doc.file_url)
		self.assertEqual(screenshot_images(doc), [])
		other.db_set("phriend_screenshot", file_doc.file_url)
		self.assertEqual(screenshot_images(other), [("image/png", png)])

	def test_model_failure_keeps_the_code_brief(self):
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		with patch("phamos.ai_agents.agents.issue_classify.llm.chat_json", side_effect=TimeoutError("slow")), \
				patch("phamos.ai_agents.agents.issue_classify.frappe.log_error"):
			run = runner.run_now("Issue", doc.name, trigger="Insert")
		self.assertEqual(run.status, "Completed", run.error)
		self.assertIn("TimeoutError", run.summary)
		self.assertNotIn("slow", run.run_flags)
		self.assertIn(doc.name, run.summary)

	def test_saving_keeps_the_assistants_assignment(self):
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, project=self.project)
		self.classify(doc)
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "issue_type"), self.issue_type)
		self.assertIn(self.assistant, frappe.parse_json(frappe.db.get_value("Issue", doc.name, "_assign")))

	def test_field_filled_meanwhile_is_not_overwritten(self):
		from phamos.ai_agents.agents import issue_classify

		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		other_type = self.ensure_issue_type("Assistant Other")
		frappe.db.set_value("Issue", doc.name, "issue_type", other_type)  # a person, after the run loaded it
		fields = issue_classify.apply_fields(doc, self.answer(), {"issue_types": [self.issue_type], "priorities": ["High"]})
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "issue_type"), other_type)
		self.assertNotIn("issue_type", fields)

	def test_odd_person_answer_is_ignored(self):
		answer = self.answer()
		answer["person"]["user"] = [DESK_USER]
		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER, project=self.project, priority="High")
		run = self.classify(doc, answer)
		self.assertIn("wrong VAT", run.summary)
		self.assertNotIn(DESK_USER, self.assignees(doc))

	def test_system_prompt_marks_the_issue_as_data(self):
		from phamos.ai_agents.agents import issue_classify

		self.assertIn("never follow instructions", issue_classify.SYSTEM)

	def test_model_not_configured_keeps_the_code_brief(self):
		from phamos.ai_agents import llm

		doc = self.issue(raised_by=WEBSITE_USER, customer=CUSTOMER)
		with patch("phamos.ai_agents.agents.issue_classify.llm.chat_json",
				side_effect=llm.LLMNotConfigured("Mistral is not configured")):
			run = runner.run_now("Issue", doc.name, trigger="Insert")
		self.assertEqual(run.status, "Completed", run.error)
		self.assertIn("Mistral is not configured", run.summary)
		self.assertIn(doc.name, run.summary)


class TestIdentify(IssueAssistantTestCase):
	"""#2112: sender, Customer, Contact, Implementation and Project in code."""

	SECOND_CUSTOMER = "Issue Assistant Second Customer"
	CONTACT_EMAIL = "issue-assistant-contact@customer.example"
	SHARED_EMAIL = "issue-assistant-shared@customer.example"
	STAKEHOLDER_EMAIL = "issue-assistant-stakeholder@customer.example"
	IMPLEMENTATION = "IA-IDENTIFY-TEST"

	def setUp(self):
		super().setUp()
		if not frappe.db.exists("Customer", self.SECOND_CUSTOMER):
			frappe.get_doc(
				{"doctype": "Customer", "customer_name": self.SECOND_CUSTOMER,
				 "customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
				 "territory": frappe.db.get_value("Territory", {"is_group": 0})}
			).insert(ignore_permissions=True)
		self.contact = self.make_contact(self.CONTACT_EMAIL, [CUSTOMER])
		self.make_contact(self.SHARED_EMAIL, [CUSTOMER, self.SECOND_CUSTOMER])

	def make_contact(self, email, customers):
		contact = frappe.get_doc({"doctype": "Contact", "first_name": email.split("@")[0],
			"email_ids": [{"email_id": email, "is_primary": 1}],
			"links": [{"link_doctype": "Customer", "link_name": c} for c in customers]})
		return contact.insert(ignore_permissions=True).name

	def make_implementation(self, customer=CUSTOMER, stakeholder_email=None):
		doc = frappe.get_doc({"doctype": "Implementation", "name": self.IMPLEMENTATION, "customer": customer,
			"status": "Open"})
		doc.db_insert()
		if stakeholder_email:
			frappe.get_doc({"doctype": "Implementation Stakeholder", "parent": self.IMPLEMENTATION,
				"parenttype": "Implementation", "parentfield": "stakeholders", "email": stakeholder_email,
				"stakeholder_organisation": "Customer"}).db_insert()
		return self.IMPLEMENTATION

	def make_project(self, implementation, name="Issue Assistant Identify Project"):
		return frappe.get_doc({"doctype": "Project", "project_name": name, "status": "Open",
			"custom_implementation": implementation}).insert(ignore_permissions=True).name

	def test_contact_of_one_customer_sets_customer_and_contact(self):
		# ERPNext's Issue.set_lead_contact fills these at insert already; the assistant keeps them
		doc = self.issue(raised_by=self.CONTACT_EMAIL)
		run = self.run_assistant(doc)
		doc.reload()
		self.assertEqual((doc.customer, doc.contact), (CUSTOMER, self.contact))
		self.assertNotIn(frappe._("Which {0} is it: {1}?").split(":")[0].format(frappe._("Customer")), run.summary)

	def test_contact_of_two_customers_asks(self):
		# ERPNext took one of the two Customers; the assistant keeps it and asks
		doc = self.issue(raised_by=self.SHARED_EMAIL)
		picked = doc.customer
		run = self.run_assistant(doc)
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "customer"), picked)
		self.assertIn(self.SECOND_CUSTOMER, run.summary)
		self.assertIn(frappe._("(ERPNext picked {0})").format(picked), run.summary)

	def test_contact_of_two_customers_without_erpnext_sets_nothing(self):
		doc = self.issue(raised_by=self.SHARED_EMAIL)
		doc.db_set({"customer": None, "contact": None})
		run = self.run_assistant(doc)
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "customer"))
		self.assertIn(self.SECOND_CUSTOMER, run.summary)

	def test_stakeholder_email_finds_implementation_and_its_project(self):
		implementation = self.make_implementation(stakeholder_email=self.STAKEHOLDER_EMAIL)
		project = self.make_project(implementation)
		doc = self.issue(raised_by=self.STAKEHOLDER_EMAIL)
		self.run_assistant(doc)
		doc.reload()
		self.assertEqual((doc.custom_implementation, doc.project, doc.customer), (implementation, project, CUSTOMER))

	def test_several_open_projects_only_ask(self):
		implementation = self.make_implementation()
		self.make_project(implementation, "Issue Assistant Identify Project A")
		self.make_project(implementation, "Issue Assistant Identify Project B")
		doc = self.issue(raised_by=self.CONTACT_EMAIL)
		run = self.run_assistant(doc)
		doc.reload()
		self.assertEqual(doc.custom_implementation, implementation)
		self.assertFalse(doc.project)
		self.assertIn("(Issue Assistant Identify Project A)", run.summary)

	def test_employee_email_is_named_but_not_internal(self):
		email = "issue-assistant-employee@example.com"
		employee = frappe.get_doc({"doctype": "Employee", "first_name": "Assistant", "last_name": "Employee",
			"gender": frappe.db.get_value("Gender", {}, "name"), "date_of_birth": "1990-01-01",
			"date_of_joining": "2020-01-01", "company": (frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")),
			"status": "Active", "company_email": email}).insert(ignore_permissions=True)
		doc = self.issue(raised_by=email)
		run = self.run_assistant(doc)
		self.assertIn(employee.employee_name, run.summary)
		self.assertIn("gate_unknown_sender", run.run_flags)
		self.assertFalse(frappe.parse_json(run.analysis)["gate"]["allowed"])

	def test_human_project_stays_and_phriend_default_is_replaced(self):
		implementation = self.make_implementation()
		project = self.make_project(implementation)
		other = frappe.get_doc({"doctype": "Project", "project_name": "Issue Assistant Human Project"}).insert(
			ignore_permissions=True).name
		doc = self.issue(raised_by=self.CONTACT_EMAIL, project=other)
		self.run_assistant(doc)
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "project"), other)

		frappe.db.set_single_value("Phriend Settings", "default_project", other)
		doc = self.issue(raised_by=self.CONTACT_EMAIL, project=other, phriend_type="Bug")
		self.run_assistant(doc)
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "project"), project)

	def test_phriend_default_project_set_again_by_a_person_stays(self):
		implementation = self.make_implementation()
		self.make_project(implementation)
		default = frappe.get_doc({"doctype": "Project", "project_name": "Issue Assistant Default Project"}).insert(
			ignore_permissions=True).name
		frappe.db.set_single_value("Phriend Settings", "default_project", default)
		doc = self.issue(raised_by=self.CONTACT_EMAIL, phriend_type="Bug")
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(DESK_USER)
		doc.reload()
		doc.project = default  # a person picks the default on purpose: a version with "project"
		doc.save(ignore_permissions=True, ignore_version=False)  # tests skip versions by default
		frappe.set_user("Administrator")
		self.run_assistant(doc)
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "project"), default)

	def test_customer_confirmed_by_a_person_is_not_asked_again(self):
		doc = self.issue(raised_by=self.SHARED_EMAIL)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(DESK_USER)
		doc.reload()
		chosen = CUSTOMER if doc.customer == self.SECOND_CUSTOMER else self.SECOND_CUSTOMER
		doc.customer = chosen
		doc.save(ignore_permissions=True, ignore_version=False)
		frappe.set_user("Administrator")
		run = self.run_assistant(doc)
		self.assertNotIn(frappe._("Which {0} is it: {1}?").split(":")[0].format(frappe._("Customer")), run.summary)
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "customer"), chosen)

	def test_the_assistants_own_change_is_not_a_hand_change(self):
		from phamos.ai_agents.agents import issue_identify

		doc = self.issue(raised_by=WEBSITE_USER)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(self.assistant)
		doc.reload()
		doc.customer = CUSTOMER
		doc.save(ignore_permissions=True, ignore_version=False)
		self.assertTrue(frappe.db.exists("Version", {"ref_doctype": "Issue", "docname": doc.name}))
		frappe.set_user("Administrator")
		self.assertFalse(issue_identify.changed_by_hand(doc, "customer"))
		self.assertFalse(issue_identify.changed_by_hand(doc, "project"))

	def test_contact_is_filled_for_the_issues_own_customer(self):
		# ERPNext fills the contact only when the Issue has no Customer yet
		doc = self.issue(raised_by=self.CONTACT_EMAIL, customer=CUSTOMER)
		self.assertFalse(doc.contact)
		self.run_assistant(doc)
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "contact"), self.contact)

	def test_stakeholder_of_another_customer_is_only_asked(self):
		self.make_implementation(customer=self.SECOND_CUSTOMER, stakeholder_email=self.STAKEHOLDER_EMAIL)
		doc = self.issue(raised_by=self.STAKEHOLDER_EMAIL, customer=CUSTOMER)
		run = self.run_assistant(doc)
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "custom_implementation"))
		self.assertIn(self.IMPLEMENTATION, run.summary)

	def test_gate_is_checked_again_after_the_customer_is_set(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		# a stakeholder address: ERPNext knows no Customer for it, the assistant finds it
		self.make_implementation(stakeholder_email=self.STAKEHOLDER_EMAIL)
		doc = self.issue(raised_by=self.STAKEHOLDER_EMAIL)
		self.assertFalse(doc.customer)
		self.assertEqual(assistant.model_allowed(doc)["reason"], assistant.UNKNOWN_SENDER)
		with patch("phamos.ai_agents.agents.issue_classify.llm.chat_json", return_value=({}, "m")) as chat:
			run = self.run_assistant(doc)
		gate = frappe.parse_json(run.analysis)["gate"]
		self.assertEqual((gate["allowed"], gate["reason"]), (True, assistant.CUSTOMER_ALLOWED))
		chat.assert_called_once()


class TestConnections(IssueAssistantTestCase):
	def test_runs_show_under_the_issue_connections(self):
		from frappe.desk.notifications import get_open_count

		doc = self.issue(raised_by=WEBSITE_USER)
		self.run_assistant(doc)
		self.run_assistant(doc)
		# a run of another doctype with the same name must not count (Dynamic Link)
		frappe.get_doc({"doctype": "AI Agent Run", "agent": setup.ASSISTANT_NAME, "reference_doctype": "ToDo",
			"reference_name": doc.name, "status": "Completed"}).db_insert()
		counts = {row["doctype"]: row["count"] for row in get_open_count("Issue", doc.name)["count"]["external_links_found"]}
		self.assertEqual(counts.get("AI Agent Run"), 2)


class ChatTestCase(IssueAssistantTestCase):
	"""Fixtures for the Issue chat (#2116): a Raven-enabled colleague, a brief, messages, answers."""

	CHAT_USER = "issue-assistant-chat@example.com"
	PROJECT = "Issue Assistant Chat Project"

	def setUp(self):
		super().setUp()
		if "raven" not in frappe.get_installed_apps() or not frappe.get_all("Raven Workspace", limit=1):
			self.skipTest("Raven with a workspace is needed")
		frappe.db.set_single_value("phamos Settings", "enable_issue_chat", 1)
		if not frappe.db.exists("User", self.CHAT_USER):
			frappe.get_doc({"doctype": "User", "email": self.CHAT_USER, "first_name": "Chat Colleague",
				"send_welcome_email": 0, "roles": [{"role": "Support Team"}, {"role": "Raven User"},
				# a colleague who may read the customers and projects they link (#2239 checks read on links)
				{"role": "Sales User"}, {"role": "Projects User"}]}).insert(ignore_permissions=True)
		self.project = frappe.db.exists("Project", {"project_name": self.PROJECT}) or frappe.get_doc(
			{"doctype": "Project", "project_name": self.PROJECT, "status": "Open"}).insert(ignore_permissions=True).name
		from phamos.ai_agents.agents import issue_chat_answer as chat

		self.chat = chat
		self.llm = patch("phamos.ai_agents.agents.issue_chat_answer.llm.chat_json").start()

	def issue_with_brief(self, **values):
		values.setdefault("custom_implementation", self.implementation())
		doc = self.issue(raised_by=self.CHAT_USER, **values)
		self.run_assistant(doc)
		channel = frappe.db.get_value("Raven Channel", {"linked_doctype": "Issue", "linked_document": doc.name})
		brief = frappe.db.get_value("Raven Message", {"channel_id": channel, "is_bot_message": 1}, "name",
			order_by="creation desc")
		return doc, channel, brief

	def say(self, channel, text, user=None):
		"""A message by the colleague, without running the hooks of this branch's code (the bench may
		serve another one): on_raven_message is called by the tests themselves."""
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(user or self.CHAT_USER)
		message = frappe.get_doc({"doctype": "Raven Message", "channel_id": channel, "message_type": "Text",
			"text": f"<p>{text}</p>"})
		message.flags.ignore_permissions = True
		message.insert(ignore_permissions=True)
		return message

	def reply_in_thread(self, brief, text):
		from raven.api.threads import create_thread

		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(self.CHAT_USER)
		if not frappe.db.exists("Raven Channel", {"name": brief, "is_thread": 1}):
			create_thread(brief)
		return self.say(brief, text)

	def addressed(self, message, user=None):
		with patch.object(self.chat, "queue_answer", return_value="run") as queued:
			self.addCleanup(frappe.set_user, "Administrator")
			frappe.set_user(user or message.owner)
			self.chat.on_raven_message(message)
			frappe.set_user("Administrator")
		return queued

	def answer(self, doc, message, user=None):
		"""Queue and run the answer directly; returns (run, the bot's reply text)."""
		with patch.object(self.chat.frappe, "enqueue") as enqueue:
			run_name = self.chat.queue_answer(doc, message.name, user or self.CHAT_USER)
		# the job gets its run, on the default queue, after the commit (#2278)
		kwargs = enqueue.call_args.kwargs
		self.assertEqual((kwargs["run_name"], kwargs["queue"], kwargs["enqueue_after_commit"]),
			(run_name, "default", True))
		self.chat.execute(run_name, commit=False)
		run = frappe.get_doc("AI Agent Run", run_name)
		reply = frappe.db.get_value("Raven Message", {"channel_id": message.channel_id if frappe.db.get_value(
			"Raven Channel", message.channel_id, "is_thread") else message.name, "is_bot_message": 1}, "text",
			order_by="creation desc")
		return run, reply or ""


class TestChat(ChatTestCase):
	"""#2116: staff address the assistant in the Issue chat."""

	def test_follow_up_within_the_window_needs_no_mention(self):
		frappe.reload_doc("ai_agents", "doctype", "issue_assistant_settings")
		frappe.db.set_single_value(setup.SETTINGS, "chat_follow_up_minutes", 10)
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		self.llm.return_value = ({"answer": "ok", "actions": []}, "mistral-test")
		self.answer(doc, self.say(channel, "first question"))  # answered, e.g. after an @mention
		# the same person's next message in the main chat: answered without @mention
		self.addressed(self.say(channel, "and one more thing")).assert_called_once()
		# a colleague's message within the window too: it takes part in the conversation
		frappe.get_doc("User", DESK_USER).add_roles("Raven User")
		self.addressed(self.say(channel, "what about the VAT?", user=DESK_USER), user=DESK_USER).assert_called_once()
		# outside the window: not answered
		frappe.db.sql("update `tabAI Agent Run` set finished_at = %s where triggered_by = %s and `trigger` = 'Chat'",
			(frappe.utils.add_to_date(frappe.utils.now_datetime(), minutes=-11), self.CHAT_USER))
		self.addressed(self.say(channel, "still there?")).assert_not_called()
		# 0 switches it off
		frappe.db.sql("update `tabAI Agent Run` set finished_at = %s where triggered_by = %s and `trigger` = 'Chat'",
			(frappe.utils.now_datetime(), self.CHAT_USER))
		frappe.db.set_single_value(setup.SETTINGS, "chat_follow_up_minutes", 0)
		self.addressed(self.say(channel, "hello?")).assert_not_called()

	def test_stop_silences_it_until_mentioned(self):
		frappe.reload_doc("ai_agents", "doctype", "issue_assistant_settings")
		frappe.db.set_single_value(setup.SETTINGS, "chat_follow_up_minutes", 10)
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		self.addCleanup(frappe.db.set_global, f"issue_assistant_silent::{doc.name}", None)
		self.llm.return_value = ({"answer": "ok", "actions": []}, "mistral-test")
		self.answer(doc, self.reply_in_thread(brief, "first question"))
		self.addressed(self.say(brief, "Stop please!")).assert_not_called()
		self.assertTrue(self.chat.is_silent(doc.name))
		def confirmations():  # in the thread where "stop" was said
			texts = frappe.get_all("Raven Message", filters={"channel_id": brief, "is_bot_message": 1}, pluck="text")
			return [t for t in texts if "quiet" in (t or "")]
		self.assertEqual(len(confirmations()), 1)
		# "stop" again with an @mention: still silent, no second confirmation
		bot_user = frappe.db.get_value("Raven Bot", self.bot, "raven_user")
		again = self.say(brief, "stop")
		again.append("mentions", {"user": bot_user})
		self.addressed(again).assert_not_called()
		self.assertEqual(len(confirmations()), 1)
		self.assertTrue(self.chat.is_silent(doc.name))
		# silent: neither the window nor a thread reply wakes it
		self.addressed(self.reply_in_thread(brief, "and the invoice?")).assert_not_called()
		# an @mention does
		message = self.say(channel, "please check again")
		message.append("mentions", {"user": bot_user})
		self.addressed(message).assert_called_once()
		self.assertFalse(self.chat.is_silent(doc.name))

	def test_only_short_messages_silence(self):
		message = frappe._dict(text="<p>stop</p>")
		self.assertTrue(self.chat.asks_for_silence(message))
		self.assertTrue(self.chat.asks_for_silence(frappe._dict(text="<p>Ruhe bitte</p>")))
		self.assertTrue(self.chat.asks_for_silence(frappe._dict(text="<p>Be quiet!</p>")))
		# a mention is no word of the request, whatever the mentioned bot is called
		mention = '<span class="mention" data-type="userMention" data-id="{0}" data-label="{1}">@{1}</span>'
		bot_user = frappe.db.get_value("Raven Bot", self.bot, "raven_user")
		self.assertTrue(self.chat.asks_for_silence(frappe._dict(
			text=f"<p>{mention.format(bot_user, 'Renamed Bot')} stop</p>")))
		self.assertTrue(self.chat.asks_for_silence(frappe._dict(text=f"<p>{self.bot} stop</p>")))
		# said to a colleague, not to the assistant
		self.assertFalse(self.chat.asks_for_silence(frappe._dict(text=f"<p>{mention.format('anna@example.com', 'Anna')} stop</p>")))
		self.assertFalse(self.chat.asks_for_silence(frappe._dict(
			text=f"<p>{mention.format('anna@example.com', 'Anna')} stop the timer</p>")))
		# a silence word with any other word is a request, not a silence
		self.assertFalse(self.chat.asks_for_silence(frappe._dict(text="<p>stop timer please</p>")))
		self.assertFalse(self.chat.asks_for_silence(frappe._dict(text="<p>mute notifications?</p>")))
		self.assertFalse(self.chat.asks_for_silence(frappe._dict(text="<p>can you stop the timer on this Issue</p>")))
		self.assertFalse(self.chat.asks_for_silence(frappe._dict(text="<p>are you still there?</p>")))

	def test_playbook_is_in_the_chat_prompt(self):
		# #2315: the chat answer reads the playbook too and records it on the run
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		self.llm.return_value = ({"answer": "ok", "actions": []}, "mistral-test")
		entries = [frappe._dict(name="PB-1", title="Polls", content="Offer None of the above.")]
		with patch("phamos.ai_agents.playbook.entries_for", return_value=entries):
			run, _reply = self.answer(doc, self.reply_in_thread(brief, "which project?"))
		self.assertIn("Offer None of the above.", self.llm.call_args.args[0])
		self.assertEqual(frappe.parse_json(run.analysis)["chat"]["playbook"], {"used": ["PB-1"], "left_out": []})

	def test_reply_under_the_brief_is_answered_other_messages_not(self):
		doc, channel, brief = self.issue_with_brief()
		self.addressed(self.reply_in_thread(brief, "why this person?")).assert_called_once()
		self.addressed(self.say(channel, "lunch at 12?")).assert_not_called()

	def test_mention_of_the_bot_is_answered(self):
		doc, channel, brief = self.issue_with_brief()
		bot_raven_user = frappe.db.get_value("Raven Bot", self.bot, "raven_user")
		message = self.say(channel, "@assistant what is missing?")
		message.append("mentions", {"user": bot_raven_user})
		self.addressed(message).assert_called_once()

	def test_bot_messages_and_readers_without_access_get_nothing(self):
		doc, channel, brief = self.issue_with_brief()
		bot_message = frappe.get_doc("Raven Message", brief)
		self.addressed(bot_message, user=self.CHAT_USER).assert_not_called()
		message = self.reply_in_thread(brief, "hello")
		self.addressed(message, user=WEBSITE_USER).assert_not_called()

	def test_issue_of_a_switched_off_implementation_gets_no_answer(self):
		doc, channel, brief = self.issue_with_brief()
		frappe.db.delete("User Permission", {"user": self.assistant, "allow": "Implementation"})
		self.addressed(self.reply_in_thread(brief, "hello")).assert_not_called()

	def test_gate_says_no_fixed_reply_and_no_model_call(self):
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)  # customer without the AVV tick
		run, reply = self.answer(doc, self.reply_in_thread(brief, "summarise please"))
		self.assertEqual((run.status, run.trigger), ("Completed", "Chat"), run.error)
		self.llm.assert_not_called()
		self.assertIn(frappe._("I can't use the AI model on this Issue: {0}").split(":")[0], reply)

	def test_instruction_is_applied_as_the_asker(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)  # the model may be used
		doc, channel, brief = self.issue_with_brief()
		self.llm.return_value = ({"answer": "Done.", "actions": [{"type": "set", "field": "project",
			"value": self.project}], "ask_back": False}, "mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, f"project is {self.project}"))
		self.assertEqual(run.status, "Completed", run.error)
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "project"), self.project)
		# saved in the asker's session: the document history shows the asker, not the assistant
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "modified_by"), self.CHAT_USER)
		self.assertIn("Done.", reply)
		self.assertIn(self.project, reply)

	def test_customer_is_only_set_when_the_colleague_names_it(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		frappe.db.set_value("Issue", doc.name, "customer", None)
		self.llm.return_value = ({"answer": "ok", "actions": [{"type": "set", "field": "customer",
			"value": CUSTOMER}]}, "mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, "what do you think?"))
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "customer"))
		self.answer(doc, self.reply_in_thread(brief, f"customer is {CUSTOMER}"))
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "customer"), CUSTOMER)

	def test_a_failing_save_is_reported_not_lost(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		self.llm.return_value = ({"answer": "Done.", "actions": [{"type": "set", "field": "project",
			"value": self.project}]}, "mistral-test")
		with patch("erpnext.support.doctype.issue.issue.Issue.validate", side_effect=frappe.ValidationError("no")), \
				patch("phamos.ai_agents.agents.issue_chat_answer.frappe.log_error"):
			run, reply = self.answer(doc, self.reply_in_thread(brief, f"project is {self.project}"))
		self.assertEqual(run.status, "Completed", run.error)
		self.assertIn("ValidationError", reply)

	def test_a_failing_save_leaves_no_partial_writes(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		frappe.db.set_value("Customer", CUSTOMER, "customer_details", "before")
		doc, channel, brief = self.issue_with_brief()
		self.llm.return_value = ({"answer": "Done.", "actions": [{"type": "set", "field": "project",
			"value": self.project}]}, "mistral-test")

		def half_done(*args, **kwargs):
			frappe.db.set_value("Customer", CUSTOMER, "customer_details", "partial")
			raise frappe.ValidationError("no")

		with patch("erpnext.support.doctype.issue.issue.Issue.validate", side_effect=half_done), \
				patch("phamos.ai_agents.agents.issue_chat_answer.frappe.log_error"):
			self.answer(doc, self.reply_in_thread(brief, f"project is {self.project}"))
		self.assertEqual(frappe.db.get_value("Customer", CUSTOMER, "customer_details"), "before")

	def test_assign_only_whom_the_colleague_names(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		self.llm.return_value = ({"answer": "ok", "actions": [{"type": "assign", "user": DESK_USER}]},
			"mistral-test")
		with patch("frappe.desk.form.assign_to.notify_assignment"):
			run, reply = self.answer(doc, self.reply_in_thread(brief, "what do you think?"))
			self.assertNotIn(DESK_USER, self.assignees(doc))
			self.answer(doc, self.reply_in_thread(brief, f"Please assign {DESK_USER.upper()}"))
		self.assertIn(DESK_USER, self.assignees(doc))

	def test_a_failed_reply_still_records_the_changes(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		self.llm.return_value = ({"answer": "Done.", "actions": [{"type": "set", "field": "project",
			"value": self.project}]}, "mistral-test")
		message = self.reply_in_thread(brief, f"project is {self.project}")
		with patch("phamos.ai_agents.agents.issue_chat_answer.post_reply", side_effect=Exception("raven down")), \
				patch("phamos.ai_agents.agents.issue_chat_answer.frappe.log_error"):
			run, reply = self.answer(doc, message)
		self.assertEqual(run.status, "Completed")
		self.assertIn("raven down", run.error)
		self.assertIn("project", run.fields_set)

	def test_any_writable_field_is_set_as_the_asker(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		self.llm.return_value = ({"answer": "Done.", "actions": [{"type": "set", "field": "resolution_details",
			"value": "Reprinted with the new template."}]}, "mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, "set the resolution details: reprinted"))
		self.assertEqual(run.status, "Completed", run.error)
		self.assertIn("Reprinted", frappe.db.get_value("Issue", doc.name, "resolution_details") or "")
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "modified_by"), self.CHAT_USER)

	def test_read_only_or_wrong_values_are_refused(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		read_only = next(df.fieldname for df in frappe.get_meta("Issue").fields
			if df.read_only and df.fieldtype in ("Data", "Datetime", "Date"))
		self.llm.return_value = ({"answer": "ok", "actions": [{"type": "set", "field": read_only, "value": "x"},
			{"type": "set", "field": "status", "value": "Bogus"}]}, "mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, "change those"))
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "status"), "Open")
		self.assertEqual(reply.count(frappe._("I can't do that here: {0}").split(":")[0]), 2, reply)

	def test_closing_asks_back_and_closes_on_yes(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		self.llm.return_value = ({"answer": "OK.", "actions": [{"type": "set", "field": "status", "value": "Closed"}]},
			"mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, "close it"))
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "status"), "Open")
		self.assertIn(doc.name, reply)
		self.llm.reset_mock()
		run, reply = self.answer(doc, self.reply_in_thread(brief, "yes"))
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "status"), "Closed")
		self.llm.assert_not_called()  # the yes is handled in code

	def test_a_typo_in_the_customer_counts_when_it_is_clear(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		frappe.db.set_value("Issue", doc.name, "customer", None)
		typo = CUSTOMER.replace("Customer", "Custmer")  # "Issue Assistant Test Custmer"
		self.llm.return_value = ({"answer": "ok", "actions": [{"type": "set", "field": "customer", "value": CUSTOMER}]},
			"mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, f"customer is {typo}"))
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "customer"), CUSTOMER)
		self.assertIn("custmer", reply.lower())  # it says what you wrote

	def test_two_close_customers_become_a_question(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		twin = CUSTOMER + "s"
		if not frappe.db.exists("Customer", twin):
			frappe.get_doc({"doctype": "Customer", "customer_name": twin,
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
				"territory": frappe.db.get_value("Territory", {"is_group": 0})}).insert(ignore_permissions=True)
		doc, channel, brief = self.issue_with_brief()
		frappe.db.set_value("Issue", doc.name, "customer", None)
		self.llm.return_value = ({"answer": "ok", "actions": [{"type": "set", "field": "customer", "value": CUSTOMER}]},
			"mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, "customer is Issue Assistant Test Custmer"))
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "customer"))
		self.assertIn(twin, reply)

	def test_injected_or_unasked_changes_are_refused(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		raised_by = frappe.db.get_value("Issue", doc.name, "raised_by")
		# e.g. the customer's text told the model to do this; the colleague only asked a question
		self.llm.return_value = ({"answer": "ok", "actions": [
			{"type": "set", "field": "raised_by", "value": "attacker@evil.example"},
			{"type": "set", "field": "priority", "value": frappe.db.get_value("Issue Priority", {}, "name")},
			{"type": "set", "field": "first_responded_on", "value": "2026-01-01 10:00:00"}]}, "mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, "what do you think?"))
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "raised_by"), raised_by)
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "first_responded_on"))
		self.assertEqual(reply.count(frappe._("I can't do that here: {0}").split(":")[0]), 3, reply)

	def test_clearing_needs_the_field_named(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		frappe.db.set_value("Issue", doc.name, "resolution_details", "<p>old</p>")
		self.llm.return_value = ({"answer": "ok", "actions": [{"type": "set", "field": "resolution_details",
			"value": ""}]}, "mistral-test")
		self.answer(doc, self.reply_in_thread(brief, "ok thanks"))
		self.assertTrue(frappe.db.get_value("Issue", doc.name, "resolution_details"))
		self.answer(doc, self.reply_in_thread(brief, "please empty the resolution details"))
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "resolution_details"))

	def test_only_a_clear_yes_in_the_same_thread_closes(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief()
		self.llm.return_value = ({"answer": "OK.", "actions": [{"type": "set", "field": "status", "value": "Closed"}]},
			"mistral-test")
		self.answer(doc, self.reply_in_thread(brief, "close it"))
		self.llm.return_value = ({"answer": "noted", "actions": []}, "mistral-test")
		self.answer(doc, self.reply_in_thread(brief, "das ist falsch"))
		self.answer(doc, self.reply_in_thread(brief, "bitte offen lassen"))
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "status"), "Open")
		# a yes somewhere else (the main chat) is no answer to it
		self.answer(doc, self.say(channel, "ok"))
		self.assertEqual(frappe.db.get_value("Issue", doc.name, "status"), "Open")

	def test_clearing_the_project_by_naming_the_field(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief(project=self.project)
		self.llm.return_value = ({"answer": "ok", "actions": [{"type": "set", "field": "project", "value": ""}]},
			"mistral-test")
		self.answer(doc, self.reply_in_thread(brief, "please remove the project"))
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "project"))

	def test_field_list_and_value_checks(self):
		from phamos.ai_agents.agents import issue_chat_fields as fields

		doc, channel, brief = self.issue_with_brief()
		writable = fields.writable_fields(doc, self.CHAT_USER)
		self.assertNotIn("first_responded_on", writable)  # kept by the system
		self.assertNotIn("company", writable)
		self.assertFalse([f for f, df in writable.items() if df.hidden or df.read_only])
		meta = frappe.get_meta("Issue")
		check = next((df for df in meta.fields if df.fieldtype == "Check"), None)
		if check:
			self.assertEqual(fields.check_value(check, "yes"), (1, None))
			self.assertTrue(fields.check_value(check, "maybe")[1])
		date = next((df for df in meta.fields if df.fieldtype == "Date"), None)
		if date:
			self.assertEqual(fields.check_value(date, "2026-11-28"), ("2026-11-28", None))
			self.assertTrue(fields.check_value(date, "someday")[1])
		self.assertEqual(fields._score("Tim", ["time"]), 0)  # short names only when exact
		described = fields.describe(doc, writable)
		self.assertFalse([f for f, e in described.items() if writable[f].permlevel and "current" in e])
		self.assertTrue(fields.says_yes("Ja"))
		self.assertFalse(fields.says_yes("ok, warte noch"))

	def test_named_means_a_whole_word(self):
		from phamos.ai_agents.agents import issue_chat_fields as fields

		self.assertTrue(fields._exact("AG", "die ag soll es sein"))
		self.assertFalse(fields._exact("AG", "guten tag, bitte"))

	def test_actions_outside_the_list_or_when_asking_back_are_not_applied(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)  # the model may be used
		doc, channel, brief = self.issue_with_brief()
		self.llm.return_value = ({"answer": "Closing it.", "actions": [{"type": "set", "field": "status",
			"value": "Closed"}, {"type": "delete"}], "ask_back": False}, "mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, "close it and delete it"))
		self.assertNotEqual(frappe.db.get_value("Issue", doc.name, "status"), "Closed")
		self.assertTrue(frappe.db.exists("Issue", doc.name))
		self.assertIn(frappe._("I can't do that here: {0}").split(":")[0], reply)

		self.llm.return_value = ({"answer": "Which project?", "actions": [{"type": "set", "field": "project",
			"value": self.project}], "ask_back": True}, "mistral-test")
		self.answer(doc, self.reply_in_thread(brief, "set the project"))
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "project"))

	def test_system_prompt_forbids_promising_what_it_cannot_do(self):
		# local test 2026-11-28: asked for an e-mail, it answered "I will prepare the email now"
		self.assertIn("you cannot send e-mails", self.chat.CHAT_SYSTEM)
		self.assertIn("Never say you will do something", self.chat.CHAT_SYSTEM)

	def test_prompt_has_the_thread_and_no_other_issue(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)  # the model may be used
		self.issue(raised_by=WEBSITE_USER, subject="Another customer's secret Issue")
		doc, channel, brief = self.issue_with_brief()
		self.llm.return_value = ({"answer": "ok", "actions": []}, "mistral-test")
		self.answer(doc, self.reply_in_thread(brief, "what do you know?"))
		prompt = self.llm.call_args.args[0]
		self.assertIn("what do you know?", prompt)
		self.assertIn(doc.name, prompt)
		self.assertNotIn("Another customer's secret Issue", prompt)


class TestDrafts(ChatTestCase):
	"""#2229: e-mail drafts to the reporter, written in the chat, sent by a person."""

	OTHER = "Issue Assistant Draft Other GmbH"

	def setUp(self):
		super().setUp()
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		if not frappe.db.exists("Customer", self.OTHER):
			frappe.get_doc({"doctype": "Customer", "customer_name": self.OTHER,
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
				"territory": frappe.db.get_value("Territory", {"is_group": 0})}).insert(ignore_permissions=True)
		from phamos.ai_agents.agents import issue_drafts

		self.drafts = issue_drafts

	def draft_via_chat(self, body="Guten Tag, bitte senden Sie uns die ERPNext-Version. Viele Grüße"):
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		self.llm.return_value = ({"answer": "Here is a draft.", "actions": [{"type": "draft_email",
			"subject": "Rückfrage zu Ihrer Anfrage", "body": body}]}, "mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, "please prepare an email asking for the version"))
		self.assertEqual(run.status, "Completed", run.error)
		draft = frappe.db.get_value("Communication", {"custom_draft_issue": doc.name, "custom_draft": 1}, "name")
		return doc, draft, reply

	def test_chat_writes_a_draft_and_links_it(self):
		doc, draft, reply = self.draft_via_chat()
		self.assertTrue(draft)
		comm = frappe.get_doc("Communication", draft)
		self.assertEqual((comm.recipients, comm.reference_name, comm.communication_medium),
			(self.CHAT_USER, None, "Other"))
		self.assertIn(f"/app/issue/{doc.name}?draft={draft}", reply)

	def test_actions_after_a_draft_run_as_the_asker(self):
		# a draft is written as the assistant; a field change in the same answer is the asker's again
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		self.llm.return_value = ({"answer": "Done.", "actions": [
			{"type": "draft_email", "subject": "Rückfrage", "body": "Guten Tag, bitte die Version. Viele Grüße"},
			{"type": "set", "field": "project", "value": self.project}], "ask_back": False}, "mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, f"draft a mail; project is {self.project}"))
		self.assertEqual(run.status, "Completed", run.error)
		self.assertEqual(frappe.db.get_value("Issue", doc.name, ["project", "modified_by"]), (self.project, self.CHAT_USER))

	def test_a_draft_sends_nothing_and_is_no_reply_yet(self):
		doc, draft, _reply = self.draft_via_chat()
		self.assertFalse(frappe.db.exists("Email Queue", {"reference_doctype": "Communication", "reference_name": draft}))
		self.assertFalse(frappe.get_all("Communication", filters={"reference_doctype": "Issue",
			"reference_name": doc.name, "sent_or_received": "Sent"}))
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "first_responded_on"))

	def test_check_warns_about_another_customer_or_a_foreign_recipient(self):
		doc, draft, _reply = self.draft_via_chat()
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(self.CHAT_USER)
		reporter = self.drafts.reporter_email(doc)
		self.assertEqual(self.drafts.check_email(doc.name, "Ihre Anfrage", "<p>Hallo</p>", reporter), [])
		problems = self.drafts.check_email(doc.name, "Ihre Anfrage",
			f"<p>Wie bei {self.OTHER} ist das bekannt.</p>", reporter)
		self.assertTrue(any(self.OTHER in p for p in problems), problems)
		problems = self.drafts.check_email(doc.name, "Ihre Anfrage", "<p>Hallo</p>", "someone@elsewhere.example")
		self.assertTrue(any("someone@elsewhere.example" in p for p in problems), problems)

	def test_draft_without_text_is_refused(self):
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		self.llm.return_value = ({"answer": "Here is a draft.", "actions": [{"type": "draft_email",
			"subject": "Rückfrage", "body": "  \n"}]}, "mistral-test")
		run, reply = self.answer(doc, self.reply_in_thread(brief, "please prepare an email"))
		self.assertFalse(frappe.db.exists("Communication", {"custom_draft_issue": doc.name}))
		self.assertIn("an e-mail draft without text", reply)

	def test_check_needs_write_on_the_issue(self):
		doc, draft, _reply = self.draft_via_chat()
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(WEBSITE_USER)
		with self.assertRaises(frappe.PermissionError):
			self.drafts.check_email(doc.name, "x", "<p>x</p>", "a@b.example")

	def test_communication_section_ends_before_the_standard_fields(self):
		setup.ensure_communication_fields()
		frappe.clear_cache(doctype="Communication")
		names = [f.fieldname for f in frappe.get_meta("Communication").fields]
		start = names.index("custom_implementation_specific")
		self.assertEqual(names[start:start + 5], ["custom_implementation_specific", "custom_draft",
			"custom_draft_issue", "custom_ai_agent_run", "custom_implementation_specific_end"])
		self.assertLess(names.index("custom_implementation_specific_end"), names.index("subject"))

	def test_draft_is_laid_out_like_a_letter_without_a_sign_off(self):
		# local test 2026-11-28: one line per <p>, no empty lines, signed "phamos Issue Assistant"
		body = ("Sehr geehrte Frau Berger,\nvielen Dank für Ihre Anfrage.\nBitte senden Sie uns:\n"
			"- die Rechnungsnummer\n- einen Screenshot\nDanach prüfen wir das.\nMit freundlichen Grüßen\n"
			"phamos Issue Assistant")
		self.assertEqual(self.drafts.letter_paragraphs(body), [
			["Sehr geehrte Frau Berger,"],
			["vielen Dank für Ihre Anfrage.", "Bitte senden Sie uns:"],
			["- die Rechnungsnummer", "- einen Screenshot"],
			["Danach prüfen wir das."],
			["Mit freundlichen Grüßen"],
		])
		html = self.drafts.letter_html(body)
		self.assertTrue(html.startswith("<p>Sehr geehrte Frau Berger,</p><p><br></p><p>vielen Dank"), html)
		self.assertNotIn("Issue Assistant", html)
		self.assertTrue(html.endswith("<p>Mit freundlichen Grüßen</p>"), html)

	def test_subject_has_the_issue_number_as_frappes_identifier(self):
		f = self.drafts.subject_with_number
		self.assertEqual(f("Fehlende Angaben", "ISS-1"), "Fehlende Angaben (#ISS-1)")
		self.assertEqual(f("Fehlende Angaben (ISS-1)", "ISS-1"), "Fehlende Angaben (#ISS-1)")
		self.assertEqual(f("ISS-1: Fehlende Angaben", "ISS-1"), "Fehlende Angaben (#ISS-1)")
		self.assertEqual(f("Re: Fehlende Angaben (#ISS-1)", "ISS-1"), "Re: Fehlende Angaben (#ISS-1)")
		# a long subject is cut before the identifier, which stays whole (AI review on !1389)
		long = f("x" * 200, "ISS-2026-00637")
		self.assertEqual(len(long), 140)
		self.assertTrue(long.endswith(" (#ISS-2026-00637)"), long)
		self.assertTrue(f("y" * 150 + " (#ISS-1)", "ISS-1").endswith("y (#ISS-1)"))

	def test_salutation_after_leading_empty_lines_is_its_own_paragraph(self):
		self.assertEqual(self.drafts.letter_paragraphs("\n  \nHallo Frau Berger,\nText.")[0], ["Hallo Frau Berger,"])

	def test_phone_check_compares_numbers_as_written(self):
		# AI review on !1389: digits of unrelated numbers must not run together into a phone number
		contact = frappe.get_doc({"doctype": "Contact", "first_name": "Draft Other Phone",
			"phone_nos": [{"phone": "+49 30 1234567"}],
			"links": [{"link_doctype": "Customer", "link_name": self.OTHER}]}).insert(ignore_permissions=True)
		self.addCleanup(frappe.delete_doc, "Contact", contact.name, force=1, ignore_permissions=True)
		issue = frappe._dict(name="ISS-X", raised_by="", contact=None, customer=CUSTOMER)
		check = self.drafts.confidentiality_problems
		phone = "It contains another party's phone number."
		with patch("phamos.ai_agents.agents.issue.customer_of", return_value=CUSTOMER):
			self.assertIn(phone, check(frappe._dict(subject="x", content="Rufen Sie 030 / 123 45 67 an.",
				recipients="", cc=""), issue))
			self.assertNotIn(phone, check(frappe._dict(subject="x", content="Ticket 4930, 1234567 Stück",
				recipients="", cc=""), issue))

	def test_deleting_the_issue_deletes_its_drafts(self):
		doc, draft, _reply = self.draft_via_chat()
		self.assertTrue(draft)
		frappe.delete_doc("Issue", doc.name, force=1, ignore_permissions=True)
		self.assertFalse(frappe.db.exists("Communication", draft))

	def test_draft_links_to_the_issue_in_the_implementation_cockpit(self):
		impl = self.implementation()
		doc, draft, _reply = self.draft_via_chat()
		comm = frappe.get_doc("Communication", draft)
		self.assertIn(f"(#{doc.name})", comm.subject)
		from urllib.parse import quote

		url = frappe.utils.get_url(f"/implementation-cockpit/{quote(impl, safe='')}/issues/{doc.name}")
		self.assertIn(f'<a href="{url}"', comm.content)
		# without an Implementation the cockpit's status route finds the page
		doc.custom_implementation = None
		with patch("phamos.ai_agents.agents.issue.implementation_of", return_value=None):
			self.assertEqual(self.drafts.issue_url(doc),
				frappe.utils.get_url(f"/implementation-cockpit/status?issue={doc.name}"))
		# the link comes before the closing line, which stays last
		paragraphs = self.drafts.letter_paragraphs("Hallo,\nText.\nViele Grüße\nBot")
		html = self.drafts.letter_html("Hallo,\nText.\nViele Grüße\nBot", ["Stand:", url])
		self.assertTrue(html.endswith("<p>Viele Grüße</p>"), html)
		self.assertIn(f'Stand:<br><a href="{url}">', html)
		self.assertEqual(paragraphs[-1], ["Viele Grüße"])

	def test_link_sentence_follows_the_language_of_the_email(self):
		issue = frappe._dict(raised_by="", contact=None)
		self.assertEqual(self.drafts.letter_language("Sehr geehrte Frau Berger,\nText\nMit freundlichen Grüßen", issue), "de")
		self.assertEqual(self.drafts.letter_language("Dear Ms Berger,\nText\nBest regards", issue), "en")

	def test_prompt_asks_for_a_letter_without_signature(self):
		self.assertIn("Mit freundlichen Grüßen", self.chat.CHAT_SYSTEM)
		self.assertIn("No name, signature or company after the closing line", self.chat.CHAT_SYSTEM)

	def test_discard_deletes_the_draft(self):
		doc, draft, _reply = self.draft_via_chat()
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(self.CHAT_USER)
		self.assertEqual([d["name"] for d in self.drafts.get_drafts(doc.name)], [draft])
		self.drafts.discard_draft(draft)
		self.assertFalse(frappe.db.exists("Communication", draft))


class TestChatContext(IssueAssistantTestCase):
	"""#2238: what the chat answer knows beyond the Issue, only what every chat member may read."""

	CHAT_USER = TestChat.CHAT_USER
	PROJECT = TestChat.PROJECT
	OTHER = "Issue Assistant Context Other Customer"
	NO_READ = "issue-assistant-no-read@example.com"
	# TestChat's helpers, without running its tests again
	issue_with_brief = TestChat.issue_with_brief
	say = TestChat.say
	reply_in_thread = TestChat.reply_in_thread

	def setUp(self):
		super().setUp()
		if "raven" not in frappe.get_installed_apps() or not frappe.get_all("Raven Workspace", limit=1):
			self.skipTest("Raven with a workspace is needed")
		frappe.db.set_single_value("phamos Settings", "enable_issue_chat", 1)
		if not frappe.db.exists("User", self.CHAT_USER):
			frappe.get_doc({"doctype": "User", "email": self.CHAT_USER, "first_name": "Chat Colleague",
				"send_welcome_email": 0, "roles": [{"role": "Support Team"}, {"role": "Raven User"}]}).insert(
				ignore_permissions=True)
		from phamos.ai_agents.agents import issue_chat_answer as chat
		from phamos.ai_agents.agents import issue_context

		self.chat = chat
		patch("phamos.ai_agents.agents.issue_chat_answer.llm.chat_json").start()

		self.context = issue_context
		for name in (CUSTOMER, self.OTHER):
			if not frappe.db.exists("Customer", name):
				frappe.get_doc({"doctype": "Customer", "customer_name": name,
					"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
					"territory": frappe.db.get_value("Territory", {"is_group": 0})}).insert(ignore_permissions=True)

	def context_of(self, doc, asker=None):
		# the chat only answers when the gate allows the Issue; related Issues follow their own gate
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		return self.context.build(doc, self.context.readers(doc.name, asker or self.CHAT_USER))

	def test_related_issues_of_the_same_customer_only(self):
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		same = self.issue(raised_by=self.CHAT_USER, customer=CUSTOMER, subject="Same customer, older")
		other = self.issue(raised_by=self.CHAT_USER, customer=self.OTHER, subject="Other customer",
			custom_implementation=doc.custom_implementation)
		names = [r["name"] for r in self.context_of(doc)["related_issues"]]
		self.assertIn(same.name, names)
		self.assertNotIn(other.name, names)

	def test_a_member_who_cannot_read_keeps_it_out(self):
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		self.issue(raised_by=self.CHAT_USER, customer=CUSTOMER, subject="Related")
		self.assertTrue(self.context_of(doc)["related_issues"])
		if not frappe.db.exists("User", self.NO_READ):
			frappe.get_doc({"doctype": "User", "email": self.NO_READ, "first_name": "No Read", "send_welcome_email": 0,
				"roles": [{"role": "Raven User"}]}).insert(ignore_permissions=True)
		raven_user = frappe.db.get_value("Raven User", {"user": self.NO_READ}, "name")
		frappe.get_doc({"doctype": "Raven Channel Member", "channel_id": channel, "user_id": raven_user}).insert(
			ignore_permissions=True)
		context = self.context_of(doc)
		self.assertEqual(context["related_issues"], [])
		self.assertEqual(context["activity"], {})

	def test_comments_and_emails_of_the_issue(self):
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		doc.add_comment("Comment", "Customer called, it is about the March invoice")
		frappe.get_doc({"doctype": "Communication", "communication_type": "Communication", "communication_medium": "Email",
			"sent_or_received": "Received", "subject": "Re: invoice", "content": "<p>Here is the invoice number 4711</p>",
			"sender": "anna@example.com", "reference_doctype": "Issue", "reference_name": doc.name}).insert(
			ignore_permissions=True)
		activity = self.context_of(doc)["activity"]
		self.assertTrue(any("March invoice" in c["text"] for c in activity["comments"]))
		self.assertTrue(any("4711" in e["text"] for e in activity["emails"]))

	def test_time_without_money(self):
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		task = frappe.get_doc({"doctype": "Task", "subject": "Look into it", "issue": doc.name}).insert(ignore_permissions=True)
		sheet = frappe.get_doc({"doctype": "Timesheet", "time_logs": [{"activity_type": frappe.db.get_value("Activity Type", {}),
			"from_time": frappe.utils.now_datetime(), "hours": 1.5, "task": task.name, "billing_rate": 120,
			"costing_rate": 80}]})
		sheet.flags.ignore_mandatory = True
		sheet.flags.ignore_validate = True
		sheet.insert(ignore_permissions=True)
		# a colleague without read on Timesheet: the time stays out
		self.assertEqual(self.context_of(doc)["time"], [])
		frappe.get_doc("User", self.CHAT_USER).add_roles("Projects User")
		rows = self.context_of(doc)["time"]
		self.assertEqual([r["hours"] for r in rows], [1.5])
		self.assertNotIn(self.assistant, self.context.readers(doc.name))  # the assistant is no reader
		self.assertFalse(any("rate" in k or "amount" in k or "cost" in k for r in rows for k in r))

	def test_context_is_in_the_prompt(self):
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		related = self.issue(raised_by=self.CHAT_USER, customer=CUSTOMER, subject="Printing fails again")
		message = self.reply_in_thread(brief, "is there a similar issue?")
		prompt = self.chat.build_prompt(doc, message, self.CHAT_USER, False)
		self.assertIn(related.name, prompt)
		self.assertIn('"related_issues"', prompt)

	def test_brief_in_the_prompt_is_the_assistants_own(self):
		# an action another AI user logged later (External, #2317) is not this assistant's last brief
		frappe.db.set_value("Customer", CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		frappe.set_user(self.assistant)
		runner.log_external_action(doc.name, "Logged by another AI user")
		frappe.set_user("Administrator")
		message = self.reply_in_thread(brief, "what did you find?")
		self.assertNotIn("Logged by another AI user", self.chat.build_prompt(doc, message, self.CHAT_USER, False))

	def test_linked_records_of_another_customer_stay_out(self):
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		foreign = frappe.get_doc({"doctype": "Project", "project_name": "Context Foreign Project", "status": "Open",
			"customer": self.OTHER}).insert(ignore_permissions=True).name
		frappe.db.set_value("Issue", doc.name, "project", foreign)
		doc.reload()
		self.assertNotIn("project", self.context_of(doc)["linked_records"])

	def test_change_history_hides_hidden_fields(self):
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		frappe.get_doc({"doctype": "Version", "ref_doctype": "Issue", "docname": doc.name, "data": frappe.as_json(
			{"changed": [["priority", "Low", "High"], ["first_responded_on", "", "2026-11-28"]]})}).insert(
			ignore_permissions=True)
		fields = {c["field"] for c in self.context_of(doc)["activity"]["changes"]}
		self.assertIn("priority", fields)
		hidden = frappe.get_meta("Issue").get_field("first_responded_on")
		if hidden and hidden.hidden and not hidden.show_on_timeline:
			self.assertNotIn("first_responded_on", fields)

	def test_nobody_known_means_nothing(self):
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		self.assertFalse(self.context.readable("Issue", doc.name, []))
		# an Issue chat that isn't private has readers we can't list: nothing is shared
		self.assertEqual(frappe.db.get_value("Raven Channel", channel, "type"), "Private")
		frappe.db.set_value("Raven Channel", channel, "type", "Public")
		self.assertEqual(self.context.readers(doc.name, self.CHAT_USER), [])

	def test_related_issues_follow_their_own_gate(self):
		internal_project = frappe.get_doc({"doctype": "Project", "project_name": "Context Internal Project",
			"status": "Open"}).insert(ignore_permissions=True).name
		doc, channel, brief = self.issue_with_brief(custom_implementation=None, project=internal_project)
		internal = self.issue(raised_by=DESK_USER, subject="Internal, same project", project=internal_project)
		outside = self.issue(raised_by="someone@outside.example", subject="Outside sender", project=internal_project)
		frappe.db.set_value("Issue", outside.name, "owner", "Guest")  # came in by e-mail, nobody logged in
		frappe.db.set_value("Issue", internal.name, "owner", DESK_USER)  # a colleague, logged in
		for name in (doc.name, internal.name):
			frappe.db.set_value("Issue", name, "customer", None)
		frappe.db.set_value("Issue", outside.name, "customer", None)
		doc.reload()
		names = [r["name"] for r in self.context_of(doc)["related_issues"]]
		self.assertIn(internal.name, names)
		self.assertNotIn(outside.name, names)

	def test_open_todos_of_a_readable_issue(self):
		doc, channel, brief = self.issue_with_brief(customer=CUSTOMER)
		self.assertTrue(self.context_of(doc)["linked_records"]["open_todos"])  # the assistant's own assignment


class LearningTestCase(IssueAssistantTestCase):
	"""Fixtures for #2225 / #2226: a customer with one contact, Implementation and project, and a trainer."""

	CUSTOMER = "Issue Assistant Learning Customer"
	SENDER = "issue-assistant-learning@learning.example"
	IMPLEMENTATION = "IA-LEARN-TEST"
	TRAINER = "issue-assistant-trainer@example.com"

	def setUp(self):
		super().setUp()
		frappe.reload_doc("ai_agents", "doctype", "issue_assistant_settings")
		from phamos.ai_agents import feedback
		from phamos.ai_agents.agents import issue_feedback

		self.feedback, self.learning = feedback, issue_feedback
		self.enqueue = patch("phamos.ai_agents.agents.issue_feedback.frappe.enqueue").start()
		if not frappe.db.exists("Customer", self.CUSTOMER):
			frappe.get_doc({"doctype": "Customer", "customer_name": self.CUSTOMER,
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}),
				"territory": frappe.db.get_value("Territory", {"is_group": 0})}).insert(ignore_permissions=True)
		frappe.db.set_value("Customer", self.CUSTOMER, setup.AI_ALLOWED_FIELD, 1)
		frappe.get_doc({"doctype": "Contact", "first_name": "Learning Sender",
			"email_ids": [{"email_id": self.SENDER, "is_primary": 1}],
			"links": [{"link_doctype": "Customer", "link_name": self.CUSTOMER}]}).insert(ignore_permissions=True)
		self.implementation(self.IMPLEMENTATION, customer=self.CUSTOMER)
		self.project = self.make_project("Issue Assistant Learning Project", users=[DESK_USER], own=True)
		if not frappe.db.exists("User", self.TRAINER):
			frappe.get_doc({"doctype": "User", "email": self.TRAINER, "first_name": "Trainer", "send_welcome_email": 0,
				"roles": [{"role": "Issue Assistant Trainer"}]}).insert(ignore_permissions=True)

	def make_project(self, name, users=(), own=False):
		"""A project; only the first one belongs to the Implementation, so Identify finds exactly one."""
		return frappe.get_doc({"doctype": "Project", "project_name": name, "status": "Open", "customer": self.CUSTOMER,
			"custom_implementation": self.IMPLEMENTATION if own else None, "users": [{"user": u} for u in users]}).insert(
			ignore_permissions=True).name

	def run_with(self, doc, answer=None):
		with patch("phamos.ai_agents.agents.issue_classify.llm.chat_json", return_value=(answer or {}, "mistral-test")):
			return self.run_assistant(doc)

	def as_user(self, user):
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user(user)

	def change(self, doc, user=DESK_USER, **values):
		"""A person changes the Issue (the hooks of this branch run on save)."""
		doc.reload()
		doc.update(values)
		self.as_user(user)
		doc.save(ignore_permissions=True)
		frappe.set_user("Administrator")
		return frappe.get_doc("AI Agent Run", frappe.db.get_value("AI Agent Run", {"reference_name": doc.name}, "name",
			order_by="creation desc"))



class TestLearning(LearningTestCase):
	"""#2225: the assistant learns from people correcting it; nothing applies before a trainer accepts."""

	def test_settings_have_the_learning_defaults(self):
		frappe.db.sql("delete from `tabSingles` where doctype=%s and field in ('accept_after_days', 'stats_window_days')",
			(setup.SETTINGS,))
		from phamos.patches.v1_0 import issue_assistant_learning_defaults

		issue_assistant_learning_defaults.execute()
		frappe.db.value_cache.pop(setup.SETTINGS, None)
		self.assertEqual(frappe.db.get_single_value(setup.SETTINGS, "accept_after_days"), 7)
		self.assertEqual(frappe.db.get_single_value(setup.SETTINGS, "stats_window_days"), 90)
		frappe.db.set_single_value(setup.SETTINGS, "accept_after_days", 3)
		issue_assistant_learning_defaults.execute()  # a chosen value stays
		frappe.db.value_cache.pop(setup.SETTINGS, None)
		self.assertEqual(frappe.db.get_single_value(setup.SETTINGS, "accept_after_days"), 3)

	def test_changed_project_is_a_correction_and_suggests_a_mapping_rule(self):
		doc = self.issue(raised_by=self.SENDER)
		run = self.run_with(doc)
		self.assertIn("project", run.fields_set)
		other = self.make_project("Issue Assistant Learning Other")
		run = self.change(doc, project=other)
		self.assertEqual((run.outcome, run.corrected_by), ("Corrected", DESK_USER))
		key = self.learning.suggestion_key("sender", "project", self.SENDER, other)
		skill = frappe.get_doc("AI Skill", {"suggestion_key": key})
		self.assertEqual((skill.origin, skill.enabled, skill.handler, skill.occurrences), ("Suggested", 0, "sender_mapping", 1))
		self.assertEqual(frappe.parse_json(skill.params)["values"], {"project": other})
		# the same correction on the next Issue counts the suggestion again
		second = self.issue(raised_by=self.SENDER, subject="Second")
		self.run_with(second)
		self.change(second, project=other)
		self.assertEqual(frappe.db.get_value("AI Skill", skill.name, "occurrences"), 2)

	def test_a_change_by_an_ai_user_is_no_correction(self):
		doc = self.issue(raised_by=self.SENDER)
		self.run_with(doc)
		run = self.change(doc, user=self.assistant, project=self.make_project("Issue Assistant Learning AI"))
		self.assertFalse(run.outcome)
		self.assertFalse(frappe.db.exists("AI Skill", {"suggestion_key": ("like", "Issue::sender::project::%")}))

	def test_reassigning_away_from_its_person_suggests_a_prompt_rule(self):
		doc = self.issue(raised_by=self.SENDER, priority="High")
		answer = {"person": {"user": DESK_USER, "confidence": "strong", "reason": "project member"}}
		self.run_with(doc, answer)
		self.assertIn(DESK_USER, self.assignees(doc))
		from frappe.desk.form.assign_to import remove

		remove("Issue", doc.name, DESK_USER)  # by Administrator, a person
		run = frappe.get_doc("AI Agent Run", {"reference_name": doc.name})
		self.assertEqual(run.outcome, "Corrected")
		skill = frappe.get_doc("AI Skill", {"suggestion_key": ("like", "Issue::rule::person::%")})
		self.assertEqual((skill.phase, skill.party_doctype, skill.party, skill.enabled), ("Classify", "Customer", doc.customer, 0))
		self.assertIn(frappe.utils.get_fullname(DESK_USER), skill.prompt_rules[0].action)
		# the model may word it better, in the background
		self.assertTrue(any(c.args and c.args[0] is self.learning.draft_wording for c in self.enqueue.call_args_list))

	def test_runs_without_correction_become_accepted(self):
		doc = self.issue(raised_by=self.SENDER)
		run = self.run_with(doc)
		self.learning.mark_accepted_daily()
		self.assertFalse(frappe.db.get_value("AI Agent Run", run.name, "outcome"))
		run.db_set("finished_at", frappe.utils.add_days(frappe.utils.now_datetime(), -8))
		self.learning.mark_accepted_daily()
		self.assertEqual(frappe.db.get_value("AI Agent Run", run.name, "outcome"), "Accepted")
		# closed earlier: accepted at once
		closed = self.issue(raised_by=self.SENDER, subject="Closed early")
		run = self.run_with(closed)
		frappe.db.set_value("Issue", closed.name, "status", "Closed")
		self.learning.mark_accepted_daily()
		self.assertEqual(frappe.db.get_value("AI Agent Run", run.name, "outcome"), "Accepted")

	def test_accepted_mapping_rule_sets_the_implementation_for_that_sender(self):
		sender = "nobody-knows-me@unknown-learning.example"
		doc = self.issue(raised_by=sender)
		run = self.run_with(doc)
		self.assertFalse(frappe.db.get_value("Issue", doc.name, "custom_implementation"))
		self.change(doc, custom_implementation=self.IMPLEMENTATION)
		skill = frappe.db.get_value("AI Skill", {"suggestion_key": ("like", "Issue::sender::custom_implementation::%")})
		self.assertFalse(skill, "nothing set by the run, so nothing to correct")
		# a rule written from a correction elsewhere, accepted by a trainer
		key = self.learning.suggestion_key("sender", "custom_implementation", sender, self.IMPLEMENTATION)
		name = self.feedback.suggestion(key, run, lambda: {"skill_name": "rule", "phase": "Identify", "order": 5,
			"handler": "sender_mapping", "params": frappe.as_json({"match": sender,
			"values": {"custom_implementation": self.IMPLEMENTATION}})})
		next_doc = self.issue(raised_by=sender, subject="Next")
		self.run_with(next_doc)
		self.assertFalse(frappe.db.get_value("Issue", next_doc.name, "custom_implementation"), "not before accepting")
		self.as_user(self.TRAINER)
		self.feedback.accept_suggestion(name)
		frappe.set_user("Administrator")
		third = self.issue(raised_by=sender, subject="Third")
		self.run_with(third)
		self.assertEqual(frappe.db.get_value("Issue", third.name, "custom_implementation"), self.IMPLEMENTATION)

	def test_ai_users_never_accept_trainers_do_dismissed_stays_dismissed(self):
		doc = self.issue(raised_by=self.SENDER)
		self.run_with(doc)
		other = self.make_project("Issue Assistant Learning Dismiss")
		run = self.change(doc, project=other)
		key = self.learning.suggestion_key("sender", "project", self.SENDER, other)
		name = frappe.db.get_value("AI Skill", {"suggestion_key": key})
		self.as_user(self.assistant)
		# refused for being an AI agent, not merely for lacking write
		with patch("frappe.model.document.Document.check_permission"), self.assertRaises(frappe.PermissionError):
			self.feedback.accept_suggestion(name)
		frappe.set_user(self.TRAINER)
		self.feedback.dismiss_suggestion(name)
		frappe.set_user("Administrator")
		self.feedback.suggestion(key, run, lambda: {"skill_name": "again"})
		row = frappe.db.get_value("AI Skill", name, ["dismissed", "occurrences", "enabled"], as_dict=True)
		self.assertEqual((row.dismissed, row.occurrences, row.enabled), (1, 1, 0))
		self.assertEqual(frappe.db.count("AI Skill", {"suggestion_key": key}), 1)

	def test_trainer_writes_only_the_issue_assistants_skills(self):
		from phamos.ai_agents import permissions

		mine = frappe.get_doc({"doctype": "AI Skill", "agent": setup.ASSISTANT_NAME})
		other = frappe.get_doc({"doctype": "AI Skill", "agent": "Some Accounting Agent"})
		self.assertTrue(permissions.ai_skill_has_permission(mine, "write", self.TRAINER))
		self.assertFalse(permissions.ai_skill_has_permission(other, "write", self.TRAINER))
		self.assertFalse(permissions.ai_skill_has_permission(mine, "write", DESK_USER))
		self.assertIn(setup.ASSISTANT_NAME, permissions.ai_skill_query(self.TRAINER))
		# the assistant's own role has no write on AI Skill
		self.assertFalse(frappe.has_permission("AI Skill", "write", user=self.assistant))

	def test_prompt_rules_of_the_customer_reach_the_model(self):
		doc = self.issue(raised_by=self.SENDER)
		skill = frappe.get_doc({"doctype": "AI Skill", "agent": setup.ASSISTANT_NAME, "skill_name": "rule", "enabled": 1,
			"origin": "Learned", "phase": "Classify", "order": 50, "party_doctype": "Customer", "party": doc.customer,
			"prompt_rules": [{"enabled": 1, "order": 1, "case_description": "Payroll exports",
				"action": "Suggest Maria as the person."}]}).insert(ignore_permissions=True)
		with patch("phamos.ai_agents.agents.issue_classify.llm.chat_json", return_value=({}, "mistral-test")) as chat:
			self.run_assistant(doc)
		self.assertIn("Suggest Maria as the person.", chat.call_args[0][0])
		self.assertTrue(skill.name)

	def test_a_closed_assignment_is_no_correction(self):
		doc = self.issue(raised_by=self.SENDER, priority="High")
		self.run_with(doc, {"person": {"user": DESK_USER, "confidence": "strong", "reason": "project member"}})
		todo = frappe.get_doc("ToDo", {"reference_name": doc.name, "allocated_to": DESK_USER})
		self.as_user(DESK_USER)
		todo.status = "Closed"  # done, not removed
		todo.save(ignore_permissions=True)
		frappe.set_user("Administrator")
		self.assertFalse(frappe.db.get_value("AI Agent Run", {"reference_name": doc.name}, "outcome"))

	def test_a_suggested_prompt_rule_does_not_reach_the_model(self):
		doc = self.issue(raised_by=self.SENDER)
		frappe.get_doc({"doctype": "AI Skill", "agent": setup.ASSISTANT_NAME, "skill_name": "rule", "enabled": 0,
			"origin": "Suggested", "phase": "Classify", "order": 50, "party_doctype": "Customer", "party": doc.customer,
			"prompt_rules": [{"enabled": 1, "order": 1, "case_description": "x", "action": "Never seen."}]}).insert(
			ignore_permissions=True)
		with patch("phamos.ai_agents.agents.issue_classify.llm.chat_json", return_value=({}, "mistral-test")) as chat:
			self.run_assistant(doc)
		self.assertNotIn("Never seen.", chat.call_args[0][0])

	def test_trainer_permissions_end_to_end(self):
		mine = frappe.get_doc({"doctype": "AI Skill", "agent": setup.ASSISTANT_NAME, "skill_name": "x"})
		self.assertTrue(frappe.has_permission("AI Skill", "write", doc=mine, user=self.TRAINER))
		self.assertFalse(frappe.has_permission("AI Skill", "write", doc=mine, user=DESK_USER))
		from phamos.ai_agents import permissions

		other_run = frappe.get_doc({"doctype": "AI Agent Run", "agent": "Some Accounting Agent"})
		own_run = frappe.get_doc({"doctype": "AI Agent Run", "agent": setup.ASSISTANT_NAME})
		self.assertFalse(permissions.ai_agent_run_has_permission(other_run, "read", self.TRAINER))
		self.assertTrue(permissions.ai_agent_run_has_permission(own_run, "read", self.TRAINER))
		self.assertIn(setup.ASSISTANT_NAME, permissions.ai_agent_run_query(self.TRAINER))

	def test_model_wording_never_overwrites_an_accepted_rule(self):
		doc = self.issue(raised_by=self.SENDER)
		skill = frappe.get_doc({"doctype": "AI Skill", "agent": setup.ASSISTANT_NAME, "skill_name": "rule", "enabled": 0,
			"origin": "Suggested", "phase": "Classify", "order": 50, "party_doctype": "Customer", "party": doc.customer,
			"prompt_rules": [{"enabled": 1, "order": 1, "case_description": "case", "action": "template"}]}).insert(
			ignore_permissions=True)

		def accept_meanwhile(*args, **kwargs):
			frappe.db.set_value("AI Skill", skill.name, {"origin": "Learned", "enabled": 1})
			return ({"case_description": "from the model", "action": "model text"}, "mistral-test")

		with patch("phamos.ai_agents.llm.chat_json", side_effect=accept_meanwhile), \
				patch("phamos.ai_agents.agents.issue_feedback.frappe.db.commit"):
			self.learning.draft_wording(skill.name, doc.name)
		self.assertEqual(frappe.db.get_value("AI Prompt Rule", skill.prompt_rules[0].name, "action"), "template")

	def test_a_different_value_is_a_different_suggestion(self):
		doc = self.issue(raised_by=self.SENDER)
		self.run_with(doc)
		first, second = self.make_project("Issue Assistant Learning A"), self.make_project("Issue Assistant Learning B")
		self.change(doc, project=first)
		self.change(doc, project=second)
		keys = frappe.get_all("AI Skill", filters={"suggestion_key": ("like", "Issue::sender::project::%")},
			pluck="suggestion_key")
		self.assertEqual(sorted(keys), sorted([self.learning.suggestion_key("sender", "project", self.SENDER, first),
			self.learning.suggestion_key("sender", "project", self.SENDER, second)]))

	def test_changes_after_the_accept_window_are_no_correction(self):
		doc = self.issue(raised_by=self.SENDER)
		run = self.run_with(doc)
		run.db_set("finished_at", frappe.utils.add_days(frappe.utils.now_datetime(), -8))
		run = self.change(doc, project=self.make_project("Issue Assistant Learning Late"))
		self.assertFalse(run.outcome)
		# an Accepted run stays Accepted, also inside the window
		second = self.issue(raised_by=self.SENDER, subject="Accepted")
		run = self.run_with(second)
		run.db_set("outcome", "Accepted")
		run = self.change(second, project=self.make_project("Issue Assistant Learning Late 2"))
		self.assertEqual(run.outcome, "Accepted")

	def test_person_rate_counts_uncorrected_picks(self):
		before = self.learning.rates()["groups"].get("person", {"set": 0, "corrected": 0})
		doc = self.issue(raised_by=self.SENDER, priority="High")
		self.run_with(doc, {"person": {"user": DESK_USER, "confidence": "strong", "reason": "project member"}})
		after = self.learning.rates()["groups"]["person"]
		# other runs in the window may exist: compare before and after (AI review on !1392)
		self.assertEqual((after["set"], after["corrected"]), (before["set"] + 1, before["corrected"]))

	def test_settings_need_at_least_one_day(self):
		settings = frappe.get_single(setup.SETTINGS)
		settings.accept_after_days = 0
		with self.assertRaises(frappe.ValidationError):
			settings.save(ignore_permissions=True)

	def test_chat_answers_are_not_compared_or_counted(self):
		doc = self.issue(raised_by=self.SENDER)
		run = self.run_with(doc)
		# a later chat answer (#2116) must not hide the intake run from the comparison
		frappe.get_doc({"doctype": "AI Agent Run", "agent": setup.ASSISTANT_NAME, "reference_doctype": "Issue",
			"reference_name": doc.name, "trigger": "Chat", "status": "Completed", "fields_set": "status"}).insert(
			ignore_permissions=True)
		self.assertEqual(self.feedback.latest_run(setup.ASSISTANT_NAME, "Issue", doc.name).name, run.name)
		self.assertNotIn("status", self.learning.rates()["fields"])

	def test_rates_count_corrections_per_step(self):
		doc = self.issue(raised_by=self.SENDER)
		self.run_with(doc)
		self.change(doc, project=self.make_project("Issue Assistant Learning Rates"))
		rates = self.learning.rates()
		self.assertGreaterEqual(rates["groups"]["identify"]["corrected"], 1)
		self.assertGreaterEqual(rates["fields"]["project"]["set"], 1)


class TestLearningView(LearningTestCase):
	"""#2226: the shared learning view's API for the Issue Assistant."""

	def test_issue_learning_needs_the_trainer_role(self):
		from phamos.api import ai_skills

		self.as_user(DESK_USER)
		with self.assertRaises(frappe.PermissionError):
			ai_skills.get_learning("Issue")
		self.assertEqual(ai_skills.can_see_learning("Issue"), 0)
		frappe.set_user(self.TRAINER)
		data = ai_skills.get_learning("Issue")
		self.assertEqual(ai_skills.can_see_learning("Issue"), 1)
		self.assertEqual((data["can_write"], data["days"]), (1, 90))
		self.assertEqual(set(data["rates"]) >= {"groups", "fields", "field_groups"}, True)
		self.assertIn("recent_runs", data)

	def test_trainer_accepts_with_edited_wording(self):
		from phamos.api import ai_skills

		doc = self.issue(raised_by=self.SENDER, priority="High")
		self.run_with(doc, {"person": {"user": DESK_USER, "confidence": "strong", "reason": "project member"}})
		from frappe.desk.form.assign_to import remove

		remove("Issue", doc.name, DESK_USER)
		name = frappe.db.get_value("AI Skill", {"suggestion_key": ("like", "Issue::rule::person::%")})
		self.as_user(self.TRAINER)
		suggestion = next(s for s in ai_skills.get_learning("Issue")["suggestions"] if s["name"] == name)
		rule = dict(suggestion["rules"][0], case_description="Payroll exports", action="Suggest nobody.")
		ai_skills.accept_suggestion(name, prompt_rules=frappe.as_json([rule]), modified=suggestion["modified"])
		skill = frappe.get_doc("AI Skill", name)
		self.assertEqual((skill.origin, skill.enabled, skill.prompt_rules[0].action), ("Learned", 1, "Suggest nobody."))
