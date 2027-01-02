# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Configurator follow-up engine (phamos/phamos#1787).

bench --site <site> run-tests --app phamos --module phamos.tests.test_configurator_followups

Nothing is sent: mails only land in the Email Queue, which is rolled back with everything else.
"""

import importlib
import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase, assign_holiday_list
from frappe.utils import add_days, get_datetime, getdate, now_datetime

from phamos.configurator import calendar, followups
from phamos.configurator.followups import engine
from phamos.configurator.tokens import make_token

PREFIX = "_Test CFU "
SALES = "configurator-followup-sales@example.com"
MODULES = [f"{PREFIX}Module {i}" for i in range(1, 10)]
MONDAY = "2030-12-02 10:00:00"  # in the future, so "now" never wins

SET_A = {
	"key": "_test_a", "version": 2, "title": "Test A", "summary": "About A", "minutes": 3,
	"questions": [
		{"key": "q1", "type": "single", "required": True, "label": "Pick one", "options": [("x", "X"), ("y", "Y")]},
		{"key": "q2", "type": "multi", "label": "Pick some", "options": [("m", "M"), ("n", "N")]},
		{"key": "why", "type": "text", "label": "Why?", "required": True, "max_length": 10, "show_if": {"q1": "y"}},
		{"key": "close", "type": "date", "label": "Decision by", "write_to": ("Opportunity", "expected_closing")},
	],
}
SET_B = {
	"key": "_test_b", "version": 1, "title": "Test B", "summary": "Per module", "minutes": 5,
	"blocks": {"items": "modules", "questions": [{"key": "pain", "type": "scale", "required": True, "label": "Pain"}]},
	"questions": [{"key": "it", "type": "yesno", "label": "Own IT?"}],
}


def _module(name):
	if not frappe.db.exists("Implementation Module", name):
		frappe.get_doc({"doctype": "Implementation Module", "name": name, "module_name": name}).db_insert()


def send_due_on_a_working_day():
	"""The daily scheduler run as on a working day. It sends nothing on weekends and holidays, so tests that expect
	a mail must not depend on the day they run."""
	with patch.object(calendar, "is_working_day", return_value=True), patch.object(frappe.db, "commit"):
		engine.send_due_followups()


class FollowupTestBase(FrappeTestCase):
	"""Settings, test sets and helpers of the engine tests; no tests of its own."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		for name in MODULES:
			_module(name)
		if not frappe.db.exists("User", SALES):
			user = frappe.get_doc({"doctype": "User", "email": SALES, "first_name": "Petra", "last_name": "Sales",
				"send_welcome_email": 0}).insert(ignore_permissions=True)
			user.add_roles("Sales User")
		frappe.db.commit()
		followups.register(SET_A)
		followups.register(SET_B)

	@classmethod
	def tearDownClass(cls):
		followups.unregister("_test_a")
		followups.unregister("_test_b")
		frappe.set_user("Administrator")
		for name in MODULES:
			frappe.db.delete("Implementation Module", {"name": name})
		frappe.db.commit()
		super().tearDownClass()

	def setUp(self):
		frappe.set_user("Administrator")
		self.notification = patch("frappe.desk.doctype.notification_log.notification_log.send_notification_email")
		self.notification.start()
		# Only the kick-off and the test sets: the real sets (#1788–#1792) and the demo sets of a local test
		# (site config) would count as open sets here.
		followups.get_set(followups.KICKOFF)  # loads the registered sets first, so the patch can narrow them
		only_test_sets = patch.dict(followups._registry, {key: followups._registry[key]
			for key in (followups.KICKOFF, "_test_a", "_test_b")}, clear=True)
		only_test_sets.start()
		self.addCleanup(only_test_sets.stop)
		frappe.db.savepoint("configurator_followups_test")
		self.company = (frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name"))
		assign_holiday_list("Company", self.company, None)
		frappe.db.set_single_value("Configurator Settings", {
			"followups_enabled": 1, "company": self.company, "default_sales_contact": SALES,
			"first_followup_days": 3, "next_set_days": 2, "reminder_days": 4, "max_reminders": 1, "pause_days": 14,
			"token_valid_days": 60, "set_order": "_test_b\n_test_a"})
		from phamos.configurator.setup import ensure_followup_templates

		ensure_followup_templates()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="configurator_followups_test")
		self.notification.stop()

	# --- helpers -----------------------------------------------------------------------------------------------

	def lead(self, email="cfu-prospect@example.com", consent=True, consent_on=MONDAY):
		lead = frappe.get_doc({"doctype": "Lead", "lead_name": PREFIX + "Prospect", "email_id": email,
			"company_name": PREFIX + "GmbH"}).insert(ignore_permissions=True)
		if consent:
			frappe.db.set_value("Lead", lead.name, {"phamos_contact_consent": 1, "phamos_contact_consent_on": consent_on})
		return lead.name

	def configuration(self, lead, modules=2, origin="Visitor", status="Sent", email="cfu-prospect@example.com",
			submitted_on="2030-11-29 09:00:00", confirmed=True):
		"""A Sent configuration; `confirmed`: the prospect's yes on its summary page (as confirm_followups)."""
		opportunity = frappe.get_doc({"doctype": "Opportunity", "opportunity_from": "Lead", "party_name": lead,
			"company": self.company}).insert(ignore_permissions=True).name if lead else None
		doc = frappe.get_doc({"doctype": "Implementation Configuration", "origin": origin, "status": "Draft",
			"lead": lead, "opportunity": opportunity, "contact_name": "Erika Muster", "contact_email": email,
			"language": "en", "sales_contact": SALES,
			"modules": [{"module": m, "target_level": 4} for m in MODULES[:modules]]}).insert(ignore_permissions=True)
		doc.db_set("submitted_on", submitted_on)  # kept when the status becomes Sent
		doc.reload()
		doc.status = status
		doc.save(ignore_permissions=True)  # Draft → Sent runs the hook like a status change in Desk
		if confirmed and lead:
			self.confirm(doc)
		return doc

	def confirm(self, doc, on=MONDAY):
		frappe.db.set_value("Implementation Configuration", doc.name, "followups_confirmed_on", on,
			update_modified=False)
		engine.on_consent(doc.lead, doc.name)

	def rows(self, configuration, **filters):
		return frappe.get_all("Configurator Follow-up", filters={"configuration": configuration, **filters},
			fields=["name", "question_set", "status", "part", "part_count", "sequence", "scheduled_on", "skip_reason"],
			order_by="sequence, part")

	def token(self, name):
		return make_token(name, "followup", 30)

	def as_guest(self, function, *args, **kwargs):
		frappe.set_user("Guest")
		try:
			return function(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")

	def sent_kickoff(self, configuration):
		row = frappe.get_doc("Configurator Follow-up", self.rows(configuration.name)[0].name)
		self.assertTrue(engine.send_invite(row))
		return row

	def finish_kickoff(self, configuration, first_set="_test_a"):
		row = self.sent_kickoff(configuration)
		self.as_guest(engine.save_followup, row.name, self.token(row.name), {"first_set": first_set}, 1)
		return row

	def holiday_list(self, *days):
		holiday_list = frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": PREFIX + "Holidays",
			"from_date": "2026-01-01", "to_date": "2031-12-31",
			"holidays": [{"holiday_date": day, "description": "Off"} for day in days]}).insert(ignore_permissions=True)
		assign_holiday_list("Company", self.company, holiday_list.name)
		return holiday_list.name


class TestConfiguratorFollowups(FollowupTestBase):
	# --- start -------------------------------------------------------------------------------------------------

	def test_no_chain_without_consent_then_the_yes_starts_it(self):
		lead = self.lead(consent=False)
		configuration = self.configuration(lead, confirmed=False)
		self.assertEqual(self.rows(configuration.name), [])

		frappe.db.set_value("Lead", lead, {"phamos_contact_consent": 1, "phamos_contact_consent_on": MONDAY})
		self.confirm(configuration)
		[row] = self.rows(configuration.name)
		self.assertEqual((row.question_set, row.status, row.sequence), ("kickoff", "Planned", 1))
		self.assertEqual(get_datetime(row.scheduled_on), get_datetime("2030-12-05 10:00:00"), "Monday + 3 working days")
		self.assertEqual(frappe.db.get_value("Lead", lead, "qualification_status"), "In Process")

	def test_a_company_holiday_shifts_the_first_mail(self):
		self.holiday_list("2030-12-04", "2030-12-07", "2030-12-08")
		configuration = self.configuration(self.lead())
		[row] = self.rows(configuration.name)
		self.assertEqual(getdate(row.scheduled_on), getdate("2030-12-06"))

	def test_no_chain_for_staff_without_lead_while_off_or_without_sets(self):
		self.assertEqual(self.rows(self.configuration(self.lead(), origin="Staff", status="Draft").name), [])
		self.assertEqual(self.rows(self.configuration(None).name), [])
		frappe.db.set_single_value("Configurator Settings", "followups_enabled", 0)
		self.assertEqual(self.rows(self.configuration(self.lead(email="cfu-off@example.com"),
			email="cfu-off@example.com").name), [])
		frappe.db.set_single_value("Configurator Settings", "followups_enabled", 1)
		with patch.object(engine, "question_sets", return_value={}):
			self.assertEqual(self.rows(self.configuration(self.lead(email="cfu-none@example.com"),
				email="cfu-none@example.com").name), [])

	def test_a_later_configuration_supersedes_the_old_chain(self):
		lead = self.lead()
		first = self.configuration(lead)
		self.assertEqual(len(self.rows(first.name, status="Planned")), 1)
		second = self.configuration(lead, submitted_on="2030-12-03 11:00:00")
		self.assertEqual([(r.status, r.skip_reason) for r in self.rows(first.name)], [("Skipped", "superseded")])
		[row] = self.rows(second.name)
		self.assertEqual(get_datetime(row.scheduled_on), get_datetime("2030-12-06 11:00:00"), "from the later of consent and Sent")

	def test_confirm_on_the_summary_page_starts_the_chain(self):
		from phamos.configurator.submit import confirm_followups

		lead = self.lead(consent=False)
		configuration = self.configuration(lead, confirmed=False)
		self.as_guest(confirm_followups, configuration.name, make_token(configuration.name, "summary", 90))
		self.assertEqual([r.question_set for r in self.rows(configuration.name)], ["kickoff"])

	def test_the_yes_starts_the_confirmed_configuration_not_the_newest(self):
		# Someone else sent a newer configuration with the same address; the yes on the older one is for that one.
		lead = self.lead(consent=False)
		older = self.configuration(lead, confirmed=False)
		newer = self.configuration(lead, submitted_on="2030-12-03 11:00:00", confirmed=False)
		frappe.db.set_value("Lead", lead, {"phamos_contact_consent": 1, "phamos_contact_consent_on": MONDAY})
		self.confirm(older)
		self.assertEqual([r.question_set for r in self.rows(older.name)], ["kickoff"])
		self.assertEqual(self.rows(newer.name), [])

	def test_a_later_configuration_needs_its_own_yes(self):
		# PM 2026-12-02: anyone can type an address, so the Lead's yes for X doesn't start Y.
		from phamos.configurator.submit import confirm_followups, followup_state

		lead = self.lead()
		first = self.configuration(lead)
		second = self.configuration(lead, submitted_on="2030-12-03 11:00:00", confirmed=False)
		self.assertEqual(self.rows(second.name), [])
		self.assertEqual([r.status for r in self.rows(first.name)], ["Planned"], "not superseded without a yes")
		second.reload()
		self.assertEqual(followup_state(second), "ask")

		self.as_guest(confirm_followups, second.name, make_token(second.name, "summary", 90))
		self.assertEqual([r.question_set for r in self.rows(second.name)], ["kickoff"])
		self.assertEqual([(r.status, r.skip_reason) for r in self.rows(first.name)], [("Skipped", "superseded")])
		self.assertEqual(get_datetime(frappe.db.get_value("Lead", lead, "phamos_contact_consent_on")),
			get_datetime(MONDAY), "the Lead keeps the date of its first yes")
		second.reload()
		self.assertEqual(followup_state(second), "confirmed")

	def test_a_superseded_configuration_never_comes_back(self):
		lead = self.lead()
		first = self.configuration(lead)
		kickoff = self.finish_kickoff(first, "_test_a")
		self.configuration(lead, submitted_on="2030-12-03 11:00:00")
		self.assertRaises(frappe.DoesNotExistError, self.as_guest, engine.choose_next, kickoff.name,
			self.token(kickoff.name), "_test_b", 1)
		self.assertIsNone(engine.start_chain(first.name))
		self.assertEqual(self.rows(first.name, status=["in", engine.OPEN]), [])

	def test_weekends_count_outside_the_holiday_list_period(self):
		holidays = calendar.Holidays({getdate("2030-12-04")}, getdate("2030-01-01"), getdate("2030-12-31"))
		self.assertTrue(calendar.is_working_day("2030-12-07", holidays), "inside the list: only its holidays are off")
		self.assertFalse(calendar.is_working_day("2031-01-04", holidays), "a Saturday after the list ends")
		self.assertTrue(calendar.is_working_day("2031-01-06", holidays))

	def test_nothing_is_sent_on_a_day_off(self):
		configuration = self.configuration(self.lead())
		row = self.rows(configuration.name)[0].name
		frappe.db.set_value("Configurator Follow-up", row, "scheduled_on", add_days(now_datetime(), -1))
		with patch.object(calendar, "is_working_day", return_value=False), patch.object(frappe.db, "commit"):
			engine.send_due_followups()
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row, "status"), "Planned")
		send_due_on_a_working_day()
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row, "status"), "Sent")

	def test_no_thanks_while_a_set_is_paused(self):
		configuration = self.configuration(self.lead(), modules=1)
		self.finish_kickoff(configuration, "_test_a")
		[a] = self.rows(configuration.name, question_set="_test_a")
		a = frappe.get_doc("Configurator Follow-up", a.name)
		engine.send_invite(a)
		self.as_guest(engine.pause_followup, a.name, self.token(a.name))
		# the prospect answers the other set first
		kickoff = self.rows(configuration.name, question_set="kickoff")[0].name
		self.as_guest(engine.choose_next, kickoff, self.token(kickoff), "_test_b", 1)
		[b] = self.rows(configuration.name, question_set="_test_b")
		self.as_guest(engine.save_followup, b.name, self.token(b.name), {f"pain|{MODULES[0]}": "2"}, 1)
		self.assertFalse(frappe.db.exists("Communication", {"reference_name": configuration.opportunity,
			"email_template": "Configurator Follow-up Thanks (EN)"}))

	def test_choosing_while_follow_ups_are_paused_does_not_get_stuck(self):
		configuration = self.configuration(self.lead())
		kickoff = self.finish_kickoff(configuration, "_test_a")
		configuration.db_set("followups_paused", 1)
		self.as_guest(engine.choose_next, kickoff.name, self.token(kickoff.name), "_test_b", 1)
		[row] = self.rows(configuration.name, question_set="_test_b")
		self.assertEqual(row.status, "Planned")
		self.assertTrue(row.scheduled_on, "the scheduler sends it once the pause is lifted")

	def test_numbers_and_dates_are_checked(self):
		question = {"key": "n", "type": "number"}
		self.assertIsNone(followups._clean_value(question, "nan"))
		self.assertIsNone(followups._clean_value(question, "inf"))
		self.assertEqual(followups._clean_value(question, "12"), "12")
		self.assertIsNone(followups._clean_value(question, "1e30"), "too large for an Int field")
		self.assertIsNone(followups._clean_value(question, "-1e30"))
		self.assertEqual(followups._clean_value(question, str(10**9)), str(10**9))
		self.assertIsNone(followups._clean_value({"key": "d", "type": "date"}, "2030-02-31"))

	# --- kick-off and the order ----------------------------------------------------------------------------------

	def test_kickoff_mail_is_a_communication_from_the_sales_contact(self):
		configuration = self.configuration(self.lead())
		row = self.sent_kickoff(configuration)
		communication = frappe.get_doc("Communication", row.communication)
		self.assertEqual((communication.reference_doctype, communication.reference_name),
			("Opportunity", configuration.opportunity))
		self.assertIn(SALES, communication.sender)
		self.assertEqual(communication.recipients, "cfu-prospect@example.com")
		self.assertEqual(communication.email_template, "Configurator Follow-up Invite (EN)")
		self.assertIn(f"followup={row.name}", communication.content)
		self.assertIn("action=opt_out", communication.content)
		self.assertIn("for your quotation", communication.content)
		self.assertTrue(frappe.db.exists("Email Queue", {"communication": row.communication}))

	def test_kickoff_offers_the_sets_and_the_choice_comes_next(self):
		configuration = self.configuration(self.lead())
		row = self.sent_kickoff(configuration)
		page = self.as_guest(engine.get_followup, row.name, self.token(row.name))
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "status"), "Opened")
		[choice] = [q for s in page["sections"] for q in s["questions"]]
		self.assertEqual(([o["value"] for o in choice["options"]], choice["type"]), (["_test_b", "_test_a"], "set_choice"))
		self.assertRaises(frappe.ValidationError, self.as_guest, engine.save_followup, row.name, self.token(row.name),
			{}, 1)

		self.as_guest(engine.save_followup, row.name, self.token(row.name), {"first_set": "_test_a"}, 1)
		self.assertEqual(frappe.db.get_value("Opportunity", configuration.opportunity, "sales_stage"), "Qualification")
		planned = self.rows(configuration.name, status="Planned")
		self.assertEqual([r.question_set for r in planned], ["_test_a"])

		# "Continue now" with another set replaces the engine's pick and sends at once.
		answer = self.as_guest(engine.choose_next, row.name, self.token(row.name), "_test_b", 1)
		self.assertIn("followup=", answer["link"])
		sets = {(r.question_set, r.status) for r in self.rows(configuration.name)}
		self.assertEqual(sets, {("kickoff", "Completed"), ("_test_b", "Sent")})
		self.assertRaises(frappe.ValidationError, self.as_guest, engine.choose_next, row.name, self.token(row.name),
			"_unknown", 1)
		self.assertRaises(frappe.ValidationError, self.as_guest, engine.choose_next, row.name, self.token(row.name),
			"_test_b", 1)

	def test_block_sets_come_in_parts_of_four(self):
		configuration = self.configuration(self.lead(), modules=9)
		self.finish_kickoff(configuration, "_test_b")
		parts = self.rows(configuration.name, question_set="_test_b")
		self.assertEqual([(r.part, r.part_count) for r in parts], [(1, 3), (2, 3), (3, 3)])
		first = frappe.get_doc("Configurator Follow-up", parts[0].name)
		engine.send_invite(first)
		page = self.as_guest(engine.get_followup, first.name, self.token(first.name))
		self.assertEqual([s["item"] for s in page["sections"]], [*MODULES[:4], None], "4 blocks, then the AI question")
		answers = {f"pain|{m}": "3" for m in MODULES[:4]}
		done = self.as_guest(engine.save_followup, first.name, self.token(first.name), answers, 1)
		self.assertEqual(done["finish"]["next_part"], 2)
		link = self.as_guest(engine.continue_followup, first.name, self.token(first.name))["link"]
		self.assertIn(parts[1].name, link)
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", parts[1].name, "status"), "Sent")

	# --- answers -------------------------------------------------------------------------------------------------

	def test_answers_are_checked_stored_as_rows_and_frozen(self):
		configuration = self.configuration(self.lead())
		kickoff = self.finish_kickoff(configuration, "_test_a")
		link = self.as_guest(engine.choose_next, kickoff.name, self.token(kickoff.name), "_test_a", 1)["link"]
		row = frappe.get_doc("Configurator Follow-up", self.rows(configuration.name, question_set="_test_a")[0].name)
		token = self.token(row.name)
		self.assertIn(row.name, link)
		# show_if makes "why" required once q1 is "y"
		self.assertRaises(frappe.ValidationError, self.as_guest, engine.save_followup, row.name, token,
			{"q1": "y"}, 1)
		self.as_guest(engine.save_followup, row.name, token, {"q1": "y", "why": "Because it is long", "q2": ["m", "n", "zz"],
			"unknown": "x", "close": "2027-03-31", "ai_used": "Partly", "ai_tool": "Some bot"}, 1)
		row.reload()
		self.assertEqual(row.status, "Completed")
		self.assertEqual([(a.question_key, a.value, a.value_text) for a in row.answers], [("q1", "y", None),
			("q2", "m", None), ("q2", "n", None), ("why", None, "Because it"), ("close", "2027-03-31", None)])
		self.assertEqual((row.ai_used, row.ai_tool), ("Partly", "Some bot"))
		self.assertIsNotNone(row.response_hours)
		self.assertEqual(str(frappe.db.get_value("Opportunity", configuration.opportunity, "expected_closing")),
			"2027-03-31")

		self.assertRaises(frappe.ValidationError, self.as_guest, engine.save_followup, row.name, token, {"q1": "x"}, 1)
		row.answers[0].value = "x"
		self.assertRaises(frappe.ValidationError, row.save, ignore_permissions=True)

	def test_write_to_leaves_a_filled_field_alone(self):
		configuration = self.configuration(self.lead())
		frappe.db.set_value("Opportunity", configuration.opportunity, "expected_closing", "2027-01-01")
		self.finish_kickoff(configuration, "_test_a")
		row = frappe.get_doc("Configurator Follow-up", self.rows(configuration.name, question_set="_test_a")[0].name)
		engine.send_invite(row)
		self.as_guest(engine.save_followup, row.name, self.token(row.name), {"q1": "x", "close": "2027-03-31"}, 1)
		self.assertEqual(str(frappe.db.get_value("Opportunity", configuration.opportunity, "expected_closing")),
			"2027-01-01")

	def test_chain_complete_moves_forward_thanks_and_tells_sales(self):
		configuration = self.configuration(self.lead(), modules=1)
		self.finish_kickoff(configuration, "_test_a")
		for set_key, answers in (("_test_a", {"q1": "x"}), ("_test_b", {f"pain|{MODULES[0]}": "2"})):
			[row] = self.rows(configuration.name, question_set=set_key)
			row = frappe.get_doc("Configurator Follow-up", row.name)
			engine.send_invite(row)
			self.as_guest(engine.save_followup, row.name, self.token(row.name), answers, 1)
		self.assertEqual(frappe.db.get_value("Opportunity", configuration.opportunity, "sales_stage"), "Needs Analysis")
		self.assertTrue(frappe.db.exists("Communication", {"reference_name": configuration.opportunity,
			"email_template": "Configurator Follow-up Thanks (EN)"}))
		self.assertTrue(frappe.db.exists("ToDo", {"reference_type": "Lead", "reference_name": configuration.lead,
			"allocated_to": SALES, "status": "Open"}))
		# #1793: the digest sits in the Opportunity's timeline, the answers in the prospect's words
		[comment] = frappe.get_all("Comment", filters={"reference_doctype": "Opportunity",
			"reference_name": configuration.opportunity, "comment_type": "Comment"}, pluck="content")
		self.assertIn("Test A", comment)
		self.assertIn("Pick one: X", comment, "the option's label, not its value")
		self.assertIn("Pain: 2", comment)

	def test_sales_stage_never_goes_backwards(self):
		configuration = self.configuration(self.lead())
		frappe.db.set_value("Opportunity", configuration.opportunity, "sales_stage", "Proposal/Price Quote")
		self.finish_kickoff(configuration)
		self.assertEqual(frappe.db.get_value("Opportunity", configuration.opportunity, "sales_stage"),
			"Proposal/Price Quote")

	# --- reminders and the sales contact's absence ---------------------------------------------------------------

	def test_one_reminder_then_paused_with_a_todo(self):
		configuration = self.configuration(self.lead())
		row = self.sent_kickoff(configuration)
		row.db_set("sent_on", add_days(now_datetime(), -10))
		send_due_on_a_working_day()
		row.reload()
		self.assertEqual((row.status, row.reminder_count), ("Sent", 1))
		self.assertTrue(frappe.db.exists("Communication", {"reference_name": configuration.opportunity,
			"email_template": "Configurator Follow-up Reminder (EN)"}))
		row.db_set("last_reminder_on", add_days(now_datetime(), -10))
		send_due_on_a_working_day()
		row.reload()
		self.assertEqual(row.status, "Paused")
		self.assertEqual(frappe.db.get_value("ToDo", row.todo, ["allocated_to", "status"]), (SALES, "Open"))

	def test_reminders_wait_while_the_sales_contact_is_away(self):
		configuration = self.configuration(self.lead())
		row = self.sent_kickoff(configuration)
		row.db_set("sent_on", add_days(now_datetime(), -10))
		with patch.object(calendar, "contact_back_on", return_value=getdate(add_days(now_datetime(), 3))):
			engine._remind(row)
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "reminder_count"), 0)

	def test_contact_back_on_from_approved_leave(self):
		employee = frappe.get_doc({"doctype": "Employee", "name": PREFIX + "EMP", "first_name": "Petra",
			"user_id": SALES, "status": "Active", "company": self.company, "gender": "Female",
			"date_of_birth": "1990-01-01", "date_of_joining": "2020-01-01", "naming_series": "HR-EMP-"})
		employee.db_insert()
		frappe.get_doc({"doctype": "Leave Application", "name": PREFIX + "LEAVE", "employee": employee.name,
			"from_date": "2026-12-07", "to_date": "2026-12-11", "status": "Approved", "docstatus": 1,
			"company": self.company, "leave_type": "_Test", "posting_date": "2026-12-01"}).db_insert()
		self.assertEqual(calendar.contact_back_on(SALES, "2026-12-09"), getdate("2026-12-14"), "after the weekend")
		self.assertIsNone(calendar.contact_back_on(SALES, "2026-12-14"))
		self.assertIsNone(calendar.contact_back_on("nobody@example.com", "2026-12-09"))

	def test_invite_says_when_the_sales_contact_is_back(self):
		configuration = self.configuration(self.lead())
		with patch.object(calendar, "contact_back_on", return_value=getdate("2026-12-14")):
			row = self.sent_kickoff(configuration)
		self.assertIn("is away until", frappe.db.get_value("Communication", row.communication, "content"))

	# --- stopping ------------------------------------------------------------------------------------------------

	def test_opt_out_ends_everything(self):
		configuration = self.configuration(self.lead())
		row = self.sent_kickoff(configuration)
		self.as_guest(engine.opt_out, row.name, self.token(row.name))
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "status"), "Opted out")
		self.assertEqual(frappe.db.get_value("Lead", configuration.lead, "unsubscribed"), 1)
		self.assertTrue(frappe.db.exists("Email Unsubscribe", {"email": "cfu-prospect@example.com",
			"reference_doctype": "Lead", "reference_name": configuration.lead}))
		self.assertRaises(frappe.DoesNotExistError, self.as_guest, engine.get_followup, row.name, self.token(row.name))

	def test_the_opt_out_link_of_a_closed_row_still_works(self):
		lead = self.lead()
		first = self.configuration(lead)
		old = self.sent_kickoff(first)
		second = self.configuration(lead, submitted_on="2030-12-03 11:00:00")
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", old.name, "status"), "Skipped")
		self.as_guest(engine.opt_out, old.name, self.token(old.name))
		self.assertEqual(frappe.db.get_value("Lead", lead, "unsubscribed"), 1)
		self.assertEqual([r.status for r in self.rows(second.name)], ["Opted out"], "the new chain ends too")
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", old.name, "status"), "Skipped", "closed rows keep their status")
		self.assertRaises(frappe.DoesNotExistError, self.as_guest, engine.opt_out, old.name, "wrong-token")

	def test_an_existing_unsubscribe_gets_no_mail(self):
		configuration = self.configuration(self.lead())
		frappe.get_doc({"doctype": "Email Unsubscribe", "email": "cfu-prospect@example.com",
			"global_unsubscribe": 1}).insert(ignore_permissions=True)
		row = frappe.get_doc("Configurator Follow-up", self.rows(configuration.name)[0].name)
		self.assertFalse(engine.send_invite(row))
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "status"), "Opted out")

	def test_won_lost_cancelled_and_paused(self):
		for status, expected in (("Won", ("Skipped", "won")), ("Lost", ("Expired", None)),
				("Cancelled", ("Expired", None))):
			with self.subTest(status=status):
				email = f"cfu-{status.lower()}@example.com"
				configuration = self.configuration(self.lead(email=email), email=email)
				configuration.status = status
				configuration.save(ignore_permissions=True)
				self.assertEqual([(r.status, r.skip_reason) for r in self.rows(configuration.name)], [expected])
		configuration = self.configuration(self.lead())
		configuration.db_set("followups_paused", 1)
		row = frappe.get_doc("Configurator Follow-up", self.rows(configuration.name)[0].name)
		self.assertFalse(engine.send_invite(row))
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "status"), "Planned")

	def test_tokens_only_for_their_open_row(self):
		configuration = self.configuration(self.lead())
		row = self.sent_kickoff(configuration)
		other = self.configuration(self.lead(email="cfu-other@example.com"), email="cfu-other@example.com")
		other_row = self.rows(other.name)[0].name
		for token in (self.token(other_row), make_token(row.name, "summary", 30), "", "1.forged"):
			with self.subTest(token=token):
				self.assertRaises(frappe.DoesNotExistError, self.as_guest, engine.get_followup, row.name, token)
		configuration.db_set("status", "Cancelled")
		self.assertRaises(frappe.DoesNotExistError, self.as_guest, engine.get_followup, row.name, self.token(row.name))

	def test_pause_moves_the_row_back(self):
		configuration = self.configuration(self.lead())
		row = self.sent_kickoff(configuration)
		self.as_guest(engine.pause_followup, row.name, self.token(row.name))
		row.reload()
		self.assertEqual(row.status, "Paused")
		self.assertGreaterEqual(getdate(row.scheduled_on), getdate(add_days(now_datetime(), 14)))
		# back from the pause: sent again, reminders start afresh
		row.db_set({"scheduled_on": add_days(now_datetime(), -1), "reminder_count": 1})
		send_due_on_a_working_day()
		row.reload()
		self.assertEqual((row.status, row.reminder_count), ("Sent", 0))

	# --- templates -----------------------------------------------------------------------------------------------

	def test_templates_are_created_once_and_never_overwritten(self):
		from phamos.configurator.setup import ensure_followup_templates

		name = "Configurator Follow-up Invite (DE)"
		frappe.db.set_value("Email Template", name, "subject", "Edited by Sales")
		frappe.db.set_single_value("Configurator Settings", "invite_template_de", None)
		ensure_followup_templates()
		self.assertEqual(frappe.db.get_value("Email Template", name, "subject"), "Edited by Sales")
		self.assertEqual(frappe.db.get_single_value("Configurator Settings", "invite_template_de"), name)

	def test_follow_ups_go_with_the_prospects_data(self):
		hooks = frappe.get_hooks("user_data_fields")
		self.assertIn({"doctype": "Configurator Follow-up", "filter_by": "contact_email"}, hooks)
		configuration = self.configuration(self.lead())
		row = self.rows(configuration.name)[0].name
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row, "contact_email"), "cfu-prospect@example.com")



class TestPriorErpExperience(FrappeTestCase):
	"""The question set "Prior ERP experience" (phamos/phamos#1788)."""

	REQUIRED_ON_YES = ("implementations", "system", "role", "successful")
	ALL_ON_YES = {"implemented": "Yes", "implementations": "2", "system": "Odoo", "went_live": "1–3 years",
		"in_use": "No, abandoned", "role": "Key user", "successful": "No", "went_well": "Training",
		"went_wrong": "Too much custom code", "duration": "6–12 months", "implemented_by": "Partner",
		"daily_users": "3–10"}

	def clean(self, posted):
		definition = followups.get_set("prior_erp_experience")
		sections = followups.questions_of_part(definition, frappe._dict(modules=[]), 1, 1)
		rows, _ai_used, _ai_tool, _values = followups.clean_answers(sections, posted, 1)
		return {row["question_key"]: row["value"] or row["value_text"] for row in rows}

	def test_the_set_is_offered_with_its_card_text(self):
		definition = followups.question_sets()["prior_erp_experience"]
		self.assertEqual((definition["minutes"], str(definition["summary"])),
			(3, "Your earlier ERP projects — what worked, what did not."))

	def test_a_yes_needs_count_system_role_and_success(self):
		for key in self.REQUIRED_ON_YES:
			posted = {k: v for k, v in self.ALL_ON_YES.items() if k != key}
			self.assertRaises(frappe.ValidationError, self.clean, posted)
		self.assertEqual(self.clean(self.ALL_ON_YES), self.ALL_ON_YES)

	def test_no_needs_only_the_first_and_the_last_question(self):
		self.assertEqual(self.clean({"implemented": "No", "daily_users": "None"}),
			{"implemented": "No", "daily_users": "None"})
		self.assertRaises(frappe.ValidationError, self.clean, {"implemented": "No"})
		self.assertRaises(frappe.ValidationError, self.clean, {"daily_users": "None"})

	def test_the_details_are_dropped_unless_the_answer_is_yes(self):
		for answer in ("No", "Not sure"):
			kept = self.clean({**self.ALL_ON_YES, "implemented": answer})
			self.assertEqual(kept, {"implemented": answer, "daily_users": "3–10"})

	def test_the_other_system_is_asked_only_for_other(self):
		self.assertNotIn("system_other", self.clean({**self.ALL_ON_YES, "system_other": "Navision"}))
		kept = self.clean({**self.ALL_ON_YES, "system": "Other", "system_other": "Navision"})
		self.assertEqual((kept["system"], kept["system_other"]), ("Other", "Navision"))


class TestCommitmentConfidence(FollowupTestBase):
	"""The question set "Commitment, confidence and decision path" (phamos/phamos#1789), through the engine."""

	KEY = "commitment_confidence"
	ANSWERS = {"budget_approved": "Requested", "decision_maker": "The owner", "hours_project_lead": "8",
		"hours_key_users": "0", "hours_it": "0", "hours_management": "1", "hours_total": "9", "adoption_confidence": "3"}

	def setUp(self):
		super().setUp()
		from phamos.configurator.followups.commitment_confidence import DEFINITION

		followups._registry[self.KEY] = DEFINITION  # the base narrows the registry to the test sets

	def set_row(self, planned_hours=20, closing=None):
		self.leads = getattr(self, "leads", 0) + 1
		email = f"cfu-commitment-{self.leads}@example.com"
		configuration = self.configuration(self.lead(email=email), email=email)
		configuration.db_set("planned_hours_per_week", planned_hours)
		if closing:
			frappe.db.set_value("Opportunity", configuration.opportunity, "expected_closing", closing)
		row = engine._new_row(configuration, self.KEY, 5, 1, 1)
		row.db_set("status", "Sent")
		return configuration, row

	def save(self, row, answers, done=1):
		return self.as_guest(engine.save_followup, row.name, self.token(row.name), answers, done)

	def page(self, row):
		return self.as_guest(engine.get_followup, row.name, self.token(row.name))

	def answer_rows(self, row):
		return [(a.question_key, a.value, a.value_text)
			for a in frappe.get_doc("Configurator Follow-up", row.name).answers]

	def closing(self, configuration):
		value = frappe.db.get_value("Opportunity", configuration.opportunity, "expected_closing")
		return str(value) if value else None

	# --- question 5: hours by role and the total from step 1 --------------------------------------------------

	def test_the_total_starts_with_the_step_1_hours(self):
		_configuration, row = self.set_row(planned_hours=20)
		page = self.page(row)
		self.assertEqual(page["answers"].get("hours_total"), "20")
		[total] = [q for s in page["sections"] for q in s["questions"] if q["key"] == "hours_total"]
		self.assertEqual(total["sum_of"], ["hours_project_lead", "hours_key_users", "hours_it", "hours_management"])
		self.assertIn("{0}", total["sum_message"])
		_configuration, row = self.set_row(planned_hours=0)
		self.assertNotIn("hours_total", self.page(row)["answers"], "nothing to start with")

	def test_the_roles_must_add_up_to_the_total(self):
		_configuration, row = self.set_row(planned_hours=20)
		with self.assertRaises(frappe.ValidationError) as caught:
			self.save(row, {**self.ANSWERS, "hours_total": "20"})
		self.assertIn("add up to 9, but all together is 20", str(caught.exception))
		self.save(row, {**self.ANSWERS, "hours_total": "20"}, done=0)  # saving for later does not check

	def test_a_corrected_total_replaces_the_planned_hours(self):
		configuration, row = self.set_row(planned_hours=20)
		self.save(row, self.ANSWERS)
		self.assertEqual(frappe.db.get_value("Implementation Configuration", configuration.name,
			"planned_hours_per_week"), 9)

	def test_hours_are_whole_numbers_and_zero_keeps_the_step_1_hours(self):
		configuration, row = self.set_row(planned_hours=20)
		self.save(row, {**self.ANSWERS, "hours_project_lead": "4.4", "hours_key_users": "4.6", "hours_management": "0",
			"hours_total": "9.4"})
		answers = {k: v for k, v, _t in self.answer_rows(row)}
		self.assertEqual((answers["hours_project_lead"], answers["hours_key_users"], answers["hours_total"]),
			("4", "5", "9"), "rounded before the sum check")
		self.assertEqual(frappe.db.get_value("Implementation Configuration", configuration.name,
			"planned_hours_per_week"), 9)
		configuration, row = self.set_row(planned_hours=20)
		self.save(row, {**self.ANSWERS, "hours_project_lead": "0", "hours_management": "0", "hours_total": "0"})
		self.assertEqual(frappe.db.get_value("Implementation Configuration", configuration.name,
			"planned_hours_per_week"), 20, "a total of 0 does not wipe the step-1 hours")
		configuration, row = self.set_row(planned_hours=20)
		self.save(row, {**self.ANSWERS, "hours_project_lead": "2.5", "hours_key_users": "4.5", "hours_management": "0",
			"hours_total": "8"})
		answers = {k: v for k, v, _t in self.answer_rows(row)}
		self.assertEqual((answers["hours_project_lead"], answers["hours_key_users"]), ("3", "5"), "half rounds up")
		_configuration, row = self.set_row()
		self.assertRaises(frappe.ValidationError, self.save, row, {**self.ANSWERS, "hours_it": "1e999"})

	def test_required_questions_and_hours_of_zero(self):
		for key in ("budget_approved", "decision_maker", "hours_project_lead", "hours_key_users", "hours_it",
				"hours_management", "hours_total", "adoption_confidence"):
			_configuration, row = self.set_row()
			answers = {k: v for k, v in self.ANSWERS.items() if k != key}
			self.assertRaises(frappe.ValidationError, self.save, row, answers)
		_configuration, row = self.set_row()
		self.assertRaises(frappe.ValidationError, self.save, row, {**self.ANSWERS, "hours_it": "-2"})
		self.save(row, self.ANSWERS)
		self.assertEqual({k: v or t for k, v, t in self.answer_rows(row)}, self.ANSWERS, "0 hours count as an answer")

	# --- question 10: several deadlines -----------------------------------------------------------------------

	def test_several_deadlines_are_rows_and_the_earliest_fills_expected_closing(self):
		configuration, row = self.set_row()
		self.assertRaises(frappe.ValidationError, self.save, row, {**self.ANSWERS, "hard_deadline": "Yes"})
		self.assertRaises(frappe.ValidationError, self.save, row, {**self.ANSWERS, "hard_deadline": "Yes",
			"deadlines": [{"reason": "no date"}]})
		self.save(row, {**self.ANSWERS, "hard_deadline": "Yes", "deadlines": [
			{"date": "2027-09-30", "reason": "End of the fiscal year"}, {"date": "2027-03-31"},
			{"date": "not a date", "reason": "dropped"}, {}]})
		deadlines = [(v, json.loads(t)) for k, v, t in self.answer_rows(row) if k == "deadlines"]
		self.assertEqual(deadlines, [("2027-09-30", {"date": "2027-09-30", "reason": "End of the fiscal year"}),
			("2027-03-31", {"date": "2027-03-31"})])
		self.assertEqual(self.closing(configuration), "2027-03-31")
		self.assertEqual(self.page(row)["answers"]["deadlines"], [d for _v, d in deadlines], "the page gets the rows back")

	def test_a_filled_expected_closing_stays(self):
		configuration, row = self.set_row(closing="2027-06-30")
		self.save(row, {**self.ANSWERS, "hard_deadline": "Yes", "deadlines": [{"date": "2027-03-31"}]})
		self.assertEqual(self.closing(configuration), "2027-06-30")

	def test_no_deadline_drops_the_dates(self):
		configuration, row = self.set_row()
		self.save(row, {**self.ANSWERS, "hard_deadline": "No", "deadlines": [{"date": "2027-09-30"}]})
		self.assertNotIn("deadlines", [k for k, _v, _t in self.answer_rows(row)])
		self.assertIsNone(self.closing(configuration))


class TestProcessesTeam(FollowupTestBase):
	"""The question set "Processes and team in depth" (phamos/phamos#1790): blocks per module, four per part."""

	KEY = "processes_team"

	def setUp(self):
		super().setUp()
		from phamos.configurator.followups.processes_team import DEFINITION

		followups._registry[self.KEY] = DEFINITION  # the base narrows the registry to the test sets

	def parts(self, levels, complexity=None):
		"""The set's rows for a configuration whose modules have `levels` (in MODULES order)."""
		configuration = self.configuration(self.lead(), modules=len(levels))
		for row, level in zip(configuration.modules, levels):
			row.db_set("target_level", level)
		for module, value in (complexity or {}).items():
			frappe.get_doc({"doctype": "Module Web Profile", "name": module, "module": module,
				"complexity": value}).db_insert()
		configuration.reload()
		first = engine.schedule_set(configuration, self.KEY)
		rows = [frappe.get_doc("Configurator Follow-up", r.name) for r in self.rows(configuration.name,
			question_set=self.KEY)]
		for row in rows:
			row.db_set("status", "Sent")
		self.assertEqual(first.name, rows[0].name)
		return rows

	def page(self, row):
		return self.as_guest(engine.get_followup, row.name, self.token(row.name))

	def test_nine_modules_come_in_three_parts_highest_level_first(self):
		levels = [2, 6, 4, 4, 1, 3, 5, 4, 2]  # MODULES[0..8]
		rows = self.parts(levels, complexity={MODULES[7]: "Critical", MODULES[2]: "Low"})
		self.assertEqual([(r.part, r.part_count) for r in rows], [(1, 3), (2, 3), (3, 3)])
		blocks = [[s["item"] for s in self.page(r)["sections"] if s["item"]] for r in rows]
		# level 6, 5, then the three of level 4: Critical, Low, no profile; equal ones keep their order
		self.assertEqual(blocks, [[MODULES[1], MODULES[6], MODULES[7], MODULES[2]],
			[MODULES[3], MODULES[5], MODULES[0], MODULES[8]], [MODULES[4]]])
		self.assertEqual([s["title"] for s in self.page(rows[0])["sections"]][:1], [MODULES[1]], "the module is the heading")

	def test_the_closing_questions_only_on_the_last_part(self):
		rows = self.parts([4] * 6)
		keys = [[q["key"] for s in self.page(r)["sections"] if not s["item"] for q in s["questions"]] for r in rows]
		self.assertEqual(keys, [["ai_used", "ai_tool"], ["it_support", "ai_used", "ai_tool"]])

	def test_block_answers_are_keyed_by_module_and_the_owner_is_required(self):
		first, last = self.parts([4] * 5)
		answers = {f"owner|{m}": f"Owner of {m}" for m in MODULES[:4]}
		answers[f"pain|{MODULES[0]}"] = "Typing twice"
		self.assertRaises(frappe.ValidationError, self.as_guest, engine.save_followup, first.name,
			self.token(first.name), {k: v for k, v in answers.items() if k != f"owner|{MODULES[3]}"}, 1)
		self.as_guest(engine.save_followup, first.name, self.token(first.name), answers, 1)
		first.reload()
		self.assertEqual([(a.question_key, a.block_item, a.value_text) for a in first.answers],
			[("owner", MODULES[0], f"Owner of {MODULES[0]}"), ("pain", MODULES[0], "Typing twice"),
			*[("owner", m, f"Owner of {m}") for m in MODULES[1:4]]])
		last_answers = {f"owner|{MODULES[4]}": "Me"}
		self.assertRaises(frappe.ValidationError, self.as_guest, engine.save_followup, last.name,
			self.token(last.name), last_answers, 1)  # the IT question is required on the last part
		self.as_guest(engine.save_followup, last.name, self.token(last.name),
			{**last_answers, "it_support": "External partner"}, 1)
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", last.name, "status"), "Completed")


class TestIntegrations(FollowupTestBase):
	"""The question set "Integrations" (phamos/phamos#1791): a part per third-party app or system."""

	KEY = "integrations"

	def setUp(self):
		super().setUp()
		from phamos.configurator.followups.integrations import DEFINITION

		followups._registry[self.KEY] = DEFINITION  # the base narrows the registry to the test sets

	def config(self, answers, email="cfu-prospect@example.com"):
		configuration = self.configuration(self.lead(email), email=email)
		configuration.db_set("answers", json.dumps(answers))
		configuration.reload()
		return configuration

	def parts(self, integrations, email="cfu-prospect@example.com"):
		"""The set's rows for a configuration whose step-1 answers list `integrations`; part 1 Sent."""
		configuration = self.config({"integrations": integrations}, email)
		engine.schedule_set(configuration, self.KEY)
		rows = [frappe.get_doc("Configurator Follow-up", r.name) for r in self.rows(configuration.name,
			question_set=self.KEY)]
		rows[0].db_set("status", "Sent")
		return rows

	def page(self, row):
		return self.as_guest(engine.get_followup, row.name, self.token(row.name))

	def layout(self, row):
		"""(block headings, set-level question keys) of one part."""
		sections = self.page(row)["sections"]
		return ([s["title"] for s in sections if s["item"]],
			[q["key"] for s in sections if not s["item"] for q in s["questions"]])

	def save(self, row, answers):
		row.db_set("status", "Sent")
		self.as_guest(engine.save_followup, row.name, self.token(row.name), answers, 1)

	def test_each_integration_has_a_page_and_the_ai_question_comes_last(self):
		rows = self.parts(["DATEV", "Webshop", "Bank"])
		self.assertEqual([(r.part, r.part_count) for r in rows], [(1, 3), (2, 3), (3, 3)])
		self.assertEqual([self.layout(r) for r in rows], [(["DATEV"], []), (["Webshop"], []),
			(["Bank"], ["ai_used", "ai_tool"])], "the heading is the name typed in step 1")

	def test_the_same_name_twice_is_one_integration_and_at_most_ten(self):
		names = ["DATEV", " datev ", "Shop | B2B", *[f"App {i}" for i in range(12)]]
		configuration = self.config({"integrations": names})
		items = followups.block_items(followups.get_set(self.KEY), configuration)
		self.assertEqual(items[:3], ["DATEV", "Shop | B2B", "App 0"], "first spelling kept, a | is fine in a key")
		self.assertEqual(len(items), followups.MAX_INTEGRATIONS)

	def test_offered_only_with_integrations(self):
		configuration = self.config({"integrations": []})
		self.assertNotIn(self.KEY, engine.remaining_sets(configuration))
		self.assertRaises(frappe.ValidationError, engine.schedule_set, configuration, self.KEY)
		self.assertIn(self.KEY, engine.remaining_sets(self.config({"integrations": ["DATEV"]}, "cfu-second@example.com")))

	def test_the_time_hint_per_part_and_the_next_part_by_name(self):
		rows = self.parts(["DATEV", "Webshop", "Bank"])
		# an integration: 3 closed questions and a text, 70 s
		self.assertEqual([self.page(r)["set"]["minutes"] for r in rows], [1, 1, 1])
		configuration = frappe.get_doc("Implementation Configuration", rows[0].configuration)
		self.assertEqual(followups.minutes_of(followups.get_set(self.KEY), configuration), 4, "the card: all parts")
		for row, item, following in zip(rows, ("DATEV", "Webshop"), ("Webshop", "Bank")):
			self.save(row, {f"direction|{item}": "Both ways", f"depth|{item}": "Manual"})
			finish = self.page(row)["finish"]
			self.assertEqual((finish["next_title"], finish["next_minutes"]), (following, 1))

	def test_block_answers_are_keyed_by_integration_and_direction_and_depth_are_required(self):
		datev, _bank = self.parts(["DATEV", "Bank"])
		answers = {"direction|DATEV": "Out of ERPNext", "depth|DATEV": "Scheduled", "volume|DATEV": "100–1,000"}
		for missing in ("direction|DATEV", "depth|DATEV"):
			self.assertRaises(frappe.ValidationError, self.save, datev, {k: v for k, v in answers.items() if k != missing})
		self.save(datev, answers)
		datev.reload()
		self.assertEqual([(a.question_key, a.block_item, a.value) for a in datev.answers],
			[("direction", "DATEV", "Out of ERPNext"), ("depth", "DATEV", "Scheduled"), ("volume", "DATEV", "100–1,000")])

	def test_the_mail_subject_names_the_part(self):
		from phamos.configurator.setup import DEFAULT_TEMPLATES, SUBJECTS
		from phamos.patches.v1_0.followup_subjects_name_the_part import execute

		frappe.db.set_value("Email Template", DEFAULT_TEMPLATES["reminder"]["de"], "subject", "Edited by Sales")
		execute()
		self.assertEqual(frappe.db.get_value("Email Template", DEFAULT_TEMPLATES["invite"]["en"], "subject"),
			SUBJECTS[("invite", "en")], "a template still on the old default gets the new subject")
		self.assertEqual(frappe.db.get_value("Email Template", DEFAULT_TEMPLATES["reminder"]["de"], "subject"),
			"Edited by Sales", "wording Sales edited stays")
		datev, bank = self.parts(["DATEV", "Bank"])
		self.assertEqual(mail_subject(datev), "DATEV: 4 short questions for your quotation (part 1 of 2)")
		self.assertEqual(mail_subject(bank, language="de"), "Bank: 4 kurze Fragen zu Ihrem Angebot (Teil 2 von 2)")
		self.assertEqual(mail_subject(datev, "reminder"), "Reminder: DATEV (part 1 of 2)")

	def test_register_checks_the_new_options(self):
		from phamos.configurator.followups.integrations import DEFINITION

		for change in ({"blocks": {**DEFINITION["blocks"], "per_part": 0}}, {"ai_question": "first"}, {"offered": True}):
			self.assertRaises(ValueError, followups.register, {**DEFINITION, "key": "_test_bad", **change})
		self.assertNotIn("_test_bad", followups._registry)


def mail_subject(row, kind="invite", language="en"):
	"""The subject `row`'s mail gets (the Communication is made, nothing is sent in tests)."""
	row.db_set("language", language)
	name = engine.send_mail(row, frappe.get_doc("Implementation Configuration", row.configuration), kind)
	return frappe.db.get_value("Communication", name, "subject")


class TestDataMigration(FollowupTestBase):
	"""The question set "Data migration" (phamos/phamos#1791): legacy master and transaction data."""

	KEY = "data_migration"
	ANSWERS = {"sources": ["Spreadsheets"], "data_quality": "3", "migrated_before": "No"}

	def setUp(self):
		super().setUp()
		from phamos.configurator.followups.data_migration import DEFINITION

		followups._registry[self.KEY] = DEFINITION

	def config(self, answers, email="cfu-prospect@example.com"):
		configuration = self.configuration(self.lead(email), email=email)
		configuration.db_set("answers", json.dumps(answers))
		configuration.reload()
		return configuration

	def row(self, migration="master_data"):
		configuration = self.config({"migration": migration})
		row = engine.schedule_set(configuration, self.KEY)
		row.db_set("status", "Sent")
		return row

	def save(self, row, answers):
		self.as_guest(engine.save_followup, row.name, self.token(row.name), answers, 1)

	def test_not_offered_when_starting_fresh(self):
		self.assertNotIn(self.KEY, engine.remaining_sets(self.config({"migration": "none"})))
		for i, answers in enumerate(({"migration": "history"}, {})):
			self.assertIn(self.KEY, engine.remaining_sets(self.config(answers, f"cfu-{i}@example.com")))

	def test_one_part_and_the_required_questions(self):
		row = self.row()
		self.assertEqual(row.part_count, 1)
		page = self.as_guest(engine.get_followup, row.name, self.token(row.name))
		self.assertEqual(page["set"]["title"], "Data migration")
		for missing in self.ANSWERS:
			self.assertRaises(frappe.ValidationError, self.save, row,
				{k: v for k, v in self.ANSWERS.items() if k != missing})
		self.save(row, {**self.ANSWERS, "transaction_data": ["Open invoices", "Past years"], "history_years": "2–3 years"})
		row.reload()
		self.assertEqual(row.status, "Completed")
		self.assertIn(("history_years", "2–3 years"), [(a.question_key, a.value) for a in row.answers])

	def test_the_years_only_after_past_years(self):
		row = self.row("history")
		self.save(row, {**self.ANSWERS, "transaction_data": ["Open invoices"], "history_years": "> 3 years"})
		row.reload()
		self.assertNotIn("history_years", [a.question_key for a in row.answers], "hidden, so not stored")

	def test_short_labels_are_translated_in_their_own_context(self):
		row = self.row()
		row.db_set("language", "de")
		page = self.as_guest(engine.get_followup, row.name, self.token(row.name))
		labels = {o["label"] for s in page["sections"] for q in s["questions"] if q["key"] == "master_data"
			for o in q["options"]}
		self.assertIn("Mitarbeitende", labels)
		self.assertNotEqual(frappe._("Employees", lang="de"), "Mitarbeitende", "ERPNext's wording stays elsewhere")

	def test_a_set_of_one_part_keeps_its_title_in_the_subject(self):
		self.assertEqual(mail_subject(self.row()), "Data migration: a few questions for your quotation")


class TestCompanyFacts(FollowupTestBase):
	"""The question set "Company facts" (phamos/phamos#2327): size as ranges, into the Lead's standard fields."""

	KEY = "company_facts"
	ANSWERS = {"employees": "11-50", "system_users": "6-20"}

	def setUp(self):
		super().setUp()
		from phamos.configurator.followups.company_facts import DEFINITION

		followups._registry[self.KEY] = DEFINITION

	def row(self, configuration):
		row = engine.schedule_set(configuration, self.KEY)
		row.db_set("status", "Sent")
		return row

	def save(self, row, answers):
		self.as_guest(engine.save_followup, row.name, self.token(row.name), answers, 1)

	def test_offered_to_every_prospect_and_last_in_the_order(self):
		configuration = self.configuration(self.lead(), modules=0)
		self.assertEqual(engine.remaining_sets(configuration)[-1], self.KEY, "not in set_order: last")

	def test_employees_and_the_middle_of_the_revenue_range_fill_the_empty_lead(self):
		configuration = self.configuration(self.lead())
		row = self.row(configuration)
		for missing in self.ANSWERS:
			self.assertRaises(frappe.ValidationError, self.save, row,
				{k: v for k, v in self.ANSWERS.items() if k != missing})
		self.save(row, {**self.ANSWERS, "revenue": "3500000", "items": "10001-100000", "invoices_per_week": "0"})
		lead = frappe.db.get_value("Lead", configuration.lead, ["no_of_employees", "annual_revenue"], as_dict=True)
		self.assertEqual((lead.no_of_employees, lead.annual_revenue), ("11-50", 3500000))
		labels = {q["key"]: q for s in self.as_guest(engine.get_followup, row.name, self.token(row.name))["sections"]
			for q in s["questions"]}
		self.assertIn("Why we ask", labels["revenue"]["help"])

	def test_revenue_is_optional_and_a_filled_lead_is_kept(self):
		lead = self.lead()
		frappe.db.set_value("Lead", lead, {"no_of_employees": "201-500", "annual_revenue": 12000000})
		row = self.row(self.configuration(lead))
		self.save(row, {**self.ANSWERS, "revenue": "500000"})
		self.assertEqual(frappe.db.get_value("Lead", lead, ["no_of_employees", "annual_revenue"]),
			("201-500", 12000000), "only empty fields are filled")
		row = self.row(self.configuration(self.lead(email="cfu-norevenue@example.com"), email="cfu-norevenue@example.com"))
		self.save(row, self.ANSWERS)
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "status"), "Completed")

	def test_the_digest_shows_the_range_not_the_number(self):
		from phamos.configurator.followups import digest

		row = self.row(self.configuration(self.lead()))
		self.save(row, {**self.ANSWERS, "revenue": "30000000"})
		html = digest.render_row(row.name)
		self.assertIn("10–50 million EUR", html)
		self.assertNotIn("30000000", html)


class TestTodaysSystems(FollowupTestBase):
	"""The question set "Today's systems and what is good about them" (phamos/phamos#2325): one table of programs."""

	KEY = "todays_systems"
	PROGRAMS = [{"program": "Lexware", "used_for": "invoices, stock", "good": "fast to type in"},
		{"program": "Excel"}]

	def setUp(self):
		super().setUp()
		from phamos.configurator.followups.todays_systems import DEFINITION

		followups._registry[self.KEY] = DEFINITION

	def row(self, configuration):
		row = engine.schedule_set(configuration, self.KEY)
		row.db_set("status", "Sent")
		return row

	def save(self, row, answers):
		self.as_guest(engine.save_followup, row.name, self.token(row.name), answers, 1)

	def test_offered_to_every_prospect_and_unlisted_sets_follow_set_modules(self):
		configuration = self.configuration(self.lead(), modules=0)
		self.assertIn(self.KEY, engine.remaining_sets(configuration))
		definitions = [importlib.import_module(module).DEFINITION for module in followups.SET_MODULES]
		with patch.dict(followups._registry, {d["key"]: d for d in reversed(definitions)}, clear=True):
			keys = followups.ordered_keys("")
			self.assertEqual(keys[-1], "company_facts", "unlisted sets in the order of SET_MODULES, not alphabetical")
			self.assertLess(keys.index(self.KEY), keys.index("company_facts"))
			self.assertEqual(followups.ordered_keys("company_facts")[:1], ["company_facts"], "a listed set comes first")

	def test_one_program_is_required_and_the_rest_is_optional(self):
		row = self.row(self.configuration(self.lead()))
		self.assertRaises(frappe.ValidationError, self.save, row, {})
		self.assertRaises(frappe.ValidationError, self.save, row, {"programs": [{"used_for": "no program name"}]})
		self.save(row, {"programs": self.PROGRAMS})
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "status"), "Completed")
		programs = [(a.value, json.loads(a.value_text)) for a in frappe.get_doc("Configurator Follow-up", row.name).answers
			if a.question_key == "programs"]
		self.assertEqual([v for v, _t in programs], ["Lexware", "Excel"])
		self.assertEqual(programs[0][1]["good"], "fast to type in")

	def test_the_digest_shows_the_programs(self):
		from phamos.configurator.followups import digest

		row = self.row(self.configuration(self.lead()))
		self.save(row, {"programs": self.PROGRAMS, "keeps_running": "CAD tool", "satisfaction": "4"})
		html = digest.render_row(row.name)
		for line in ("<li>The programs you use today: Lexware · invoices, stock · fast to type in, Excel</li>",
				"<li>Which of your programs must keep running next to ERPNext?: CAD tool</li>",
				"<li>How satisfied are you with your systems today overall?: 4</li>"):
			self.assertIn(line, html)


class TestHardwareDevices(FollowupTestBase):
	"""The question set "Hardware and devices" (phamos/phamos#2326): two device lists, offered by modules."""

	KEY = "hardware_devices"

	def setUp(self):
		super().setUp()
		from phamos.configurator.followups.hardware_devices import DEFINITION

		self.definition = DEFINITION
		# The test configurations carry test modules only, so the answer tests skip the module check.
		followups._registry[self.KEY] = {key: value for key, value in DEFINITION.items() if key != "offered"}
		# A known device list (#2341), rolled back with the test.
		frappe.db.delete("Configurator Device")
		from phamos.patches.v1_0.seed_configurator_devices import execute

		execute()

	def device(self, name, sort_order, label_de=None, active=1):
		frappe.get_doc({"doctype": "Configurator Device", "device": name, "label_de": label_de, "active": active,
			"sort_order": sort_order}).insert()

	def options(self, row, key="day_one", lang=None):
		"""{value: label} of a question as the page gets it."""
		if lang:
			row.db_set("language", lang)
		page = self.as_guest(engine.get_followup, row.name, self.token(row.name))
		question = next(q for s in page["sections"] for q in s["questions"] if q["key"] == key)
		return {option["value"]: option["label"] for option in question["options"]}

	def row(self, configuration):
		row = engine.schedule_set(configuration, self.KEY)
		row.db_set("status", "Sent")
		return row

	def save(self, row, answers):
		self.as_guest(engine.save_followup, row.name, self.token(row.name), answers, 1)

	def test_offered_only_with_a_device_module(self):
		offered = self.definition["offered"]
		for module in ("Inventory", "Manufacturing", "HR & Payroll", "Quality Management"):
			self.assertTrue(offered(frappe._dict(modules=[frappe._dict(module="Accounting"), frappe._dict(module=module)])), module)
		self.assertFalse(offered(frappe._dict(modules=[frappe._dict(module="Accounting"), frappe._dict(module="CRM")])))
		with patch.dict(followups._registry, {self.KEY: self.definition}):
			self.assertNotIn(self.KEY, engine.remaining_sets(self.configuration(self.lead())), "test modules only")

	def test_comes_after_todays_systems_and_before_company_facts(self):
		definitions = [importlib.import_module(module).DEFINITION for module in followups.SET_MODULES]
		with patch.dict(followups._registry, {d["key"]: d for d in reversed(definitions)}, clear=True):
			self.assertEqual(followups.ordered_keys("")[-3:], ["todays_systems", self.KEY, "company_facts"])

	def test_only_the_day_one_list_is_required(self):
		row = self.row(self.configuration(self.lead()))
		self.assertRaises(frappe.ValidationError, self.save, row, {"later": ["Scales"], "ownership": "Buy new"})
		self.save(row, {"day_one": ["None"]})
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "status"), "Completed")

	def test_other_opens_a_text_under_its_own_list(self):
		row = self.row(self.configuration(self.lead()))
		self.save(row, {"day_one": ["Other"], "day_one_other": "Glue dispenser", "later_other": "dropped: Other not ticked"})
		answers = {a.question_key: a.value_text for a in frappe.get_doc("Configurator Follow-up", row.name).answers}
		self.assertEqual(answers.get("day_one_other"), "Glue dispenser")
		self.assertNotIn("later_other", answers)

	def test_the_page_lists_active_devices_in_order_then_other_and_none(self):
		self.device("Forklift terminals", 15)
		frappe.db.set_value("Configurator Device", "Cameras", "active", 0)
		row = self.row(self.configuration(self.lead()))
		for key in ("day_one", "later"):
			self.assertEqual(list(self.options(row, key)), ["Handheld scanners", "Forklift terminals", "Label printers",
				"RFID terminals", "Tablets on the shop floor", "Scales", "Machines", "Time clocks", "Other", "None"])

	def test_german_page_shows_the_german_label_or_the_name(self):
		self.device("Forklift terminals", 15)
		row = self.row(self.configuration(self.lead()))
		options = self.options(row, lang="de")
		self.assertEqual(options["Handheld scanners"], "Handscanner")
		self.assertEqual(options["Forklift terminals"], "Forklift terminals")
		self.assertEqual(options["Other"], "Andere")

	def test_a_device_switched_off_while_the_page_is_open_is_kept(self):
		row = self.row(self.configuration(self.lead()))
		self.assertIn("Cameras", self.options(row))
		frappe.db.set_value("Configurator Device", "Cameras", "active", 0)
		self.save(row, {"day_one": ["Cameras", "Glue robots", "Scales"]})
		values = [a.value for a in frappe.get_doc("Configurator Follow-up", row.name).answers if a.question_key == "day_one"]
		self.assertEqual(values, ["Cameras", "Scales"], "switched off kept, unknown dropped")

	def test_the_digest_shows_the_label_of_a_switched_off_device(self):
		from phamos.configurator.followups import digest

		configuration = self.configuration(self.lead())
		row = self.row(configuration)
		self.save(row, {"day_one": ["Cameras"]})
		frappe.db.set_value("Configurator Device", "Cameras", "active", 0)
		frappe.db.set_value("Implementation Configuration", configuration.name, "language", "de")  # digest's language
		self.assertIn(": Kameras</li>", digest.render_row(row.name))

	def test_the_seed_inserts_only_missing_devices(self):
		from phamos.patches.v1_0.seed_configurator_devices import DEVICES, execute

		self.assertEqual(frappe.get_all("Configurator Device", pluck="name", order_by="sort_order asc"), list(DEVICES))
		frappe.db.set_value("Configurator Device", "Scales", "label_de", "Industriewaagen")
		frappe.delete_doc("Configurator Device", "Machines")
		execute()
		execute()
		self.assertEqual(frappe.db.count("Configurator Device"), 8)
		self.assertEqual(frappe.db.get_value("Configurator Device", "Scales", "label_de"), "Industriewaagen")

	def test_a_new_site_gets_the_starting_devices(self):
		from phamos.configurator.setup import after_install

		frappe.db.delete("Configurator Device")
		after_install()
		self.assertEqual(frappe.db.count("Configurator Device", {"active": 1}), 8)

	def test_other_and_none_cannot_be_devices(self):
		for name in ("Other", " none "):
			self.assertRaises(frappe.ValidationError, self.device, name, 90)

	def test_sales_manager_maintains_devices_and_only_system_manager_deletes(self):
		perms = {p.role: p for p in frappe.get_meta("Configurator Device").permissions if not p.permlevel}
		self.assertTrue(perms["Sales Manager"].create and perms["Sales Manager"].write)
		self.assertFalse(perms["Sales Manager"].delete)
		self.assertTrue(perms["System Manager"].delete)
		for role in ("Sales User", "phamos Implementation"):
			self.assertTrue(perms[role].read)
			self.assertFalse(perms[role].write or perms[role].create or perms[role].delete)
		self.assertFalse(frappe.get_meta("Configurator Device").allow_rename)

	def test_the_digest_shows_both_lists(self):
		from phamos.configurator.followups import digest

		row = self.row(self.configuration(self.lead()))
		self.save(row, {"day_one": ["Handheld scanners", "Label printers"], "later": ["Machines"],
			"ownership": "Not decided yet", "machine_data": "CNC mill"})
		html = digest.render_row(row.name)
		for line in ("<li>Which devices must work from day one?: Handheld scanners, Label printers</li>",
				"<li>Which would you like to add later?: Machines</li>",
				"<li>Do you already have these devices, or will you buy new ones?: Not decided yet</li>",
				"<li>If machines or other systems should send or receive data: which ones?: CNC mill</li>"):
			self.assertIn(line, html)


class TestReferenceReading(FollowupTestBase):
	"""The question set "Reference reading and reaction" (phamos/phamos#1792) and its picker."""

	KEY = followups.REFERENCE_SET
	INDUSTRY = PREFIX + "Industry"
	ANSWERS = {"read": "Skimmed", "relevance": "4"}

	def setUp(self):
		super().setUp()
		from phamos.configurator.followups.reference_reading import DEFINITION
		from phamos.web_profile.sections import CACHE_KEY

		followups._registry[self.KEY] = DEFINITION
		# Only this test's references count; the site's own are unpublished until the rollback.
		frappe.db.set_value("Implementation Web Profile", {"published": 1}, "published", 0)
		if not frappe.db.exists("Industry Type", self.INDUSTRY):
			frappe.get_doc({"doctype": "Industry Type", "name": self.INDUSTRY, "industry": self.INDUSTRY}).db_insert()
		for module in MODULES:
			if not frappe.db.exists("Module Web Profile", module):
				frappe.get_doc({"doctype": "Module Web Profile", "name": module, "module": module}).db_insert()

		def clear_cache():
			frappe.cache.delete_value(CACHE_KEY)
			frappe.local.web_profile_items = None

		clear_cache()
		self.addCleanup(clear_cache)

	def reference(self, name, modules, industry=None, sort_order=0):
		doc = frappe.get_doc({"doctype": "Implementation Web Profile", "name": PREFIX + name, "published": 1,
			"industry": industry, "sort_order": sort_order, "route": name.lower().replace(" ", "-"),
			"implementation_status": "Completed"})
		doc.db_insert()
		for idx, module in enumerate(modules, 1):
			frappe.get_doc({"doctype": "Web Profile Module", "name": frappe.generate_hash(length=10), "parent": doc.name,
				"parenttype": "Implementation Web Profile", "parentfield": "modules", "idx": idx,
				"module": module}).db_insert()
		return doc.name

	def config(self, modules=3, industry=None, consent=True, email="cfu-prospect@example.com"):
		configuration = self.configuration(self.lead(email), modules=modules, email=email)
		if industry:
			frappe.db.set_value("Lead", configuration.lead, "industry", industry)
		if consent:
			configuration.db_set("reference_consent", 1)
		return frappe.get_doc("Implementation Configuration", configuration.name)

	def row(self, configuration):
		row = engine.schedule_set(configuration, self.KEY)
		row.db_set("status", "Sent")
		return frappe.get_doc("Configurator Follow-up", row.name)

	def page(self, row):
		return self.as_guest(engine.get_followup, row.name, self.token(row.name))

	def test_the_picker_prefers_the_industry_then_modules_in_common(self):
		configuration = self.config(modules=3, industry=self.INDUSTRY)
		two = self.reference("Two modules", MODULES[:2])
		self.reference("One module", MODULES[:1])
		self.assertEqual(engine.find_reference(configuration), two)
		industry = self.reference("Same industry", [MODULES[5]], industry=self.INDUSTRY)
		self.assertEqual(engine.find_reference(configuration), industry, "the industry (+3) beats two modules")
		first = self.reference("A tie, sorted first", MODULES[5:6], industry=self.INDUSTRY, sort_order=-1)
		self.assertEqual(engine.find_reference(configuration), first, "ties go by sort order")

	def test_below_the_threshold_there_is_no_reference_and_no_consent_question(self):
		configuration = self.config(modules=3, consent=False)
		self.reference("One module", MODULES[:1])
		self.assertIsNone(engine.find_reference(configuration), "one module in common is not enough")
		kickoff = engine.start_chain(configuration.name) or self.rows(configuration.name)[0].name
		row = frappe.get_doc("Configurator Follow-up", kickoff)
		row.db_set("status", "Sent")
		keys = lambda: [q["key"] for s in self.page(row)["sections"] for q in s["questions"]]  # noqa: E731
		self.assertNotIn("reference_consent", keys())
		self.reference("Two modules", MODULES[1:3])
		self.assertIn("reference_consent", keys(), "a match: the kick-off asks for the yes")

	def test_offered_only_with_the_yes_and_a_match(self):
		self.reference("Two modules", MODULES[:2])
		self.assertNotIn(self.KEY, engine.remaining_sets(self.config(consent=False)))
		self.assertIn(self.KEY, engine.remaining_sets(self.config(email="cfu-second@example.com")))

	def test_the_page_shows_the_reference_and_its_modules_as_options(self):
		name = self.reference("Two modules", MODULES[:2])
		row = self.row(self.config())
		self.assertEqual(row.reference, name, "stored on the row")
		questions = {q["key"]: q for s in self.page(row)["sections"] for q in s["questions"]}
		card = questions["read"]["reference"]
		self.assertEqual((card["name"], card["url"]), (name, "/en/implementations/two-modules"))
		self.assertEqual([o["value"] for o in questions["match"]["options"]],
			[*MODULES[:2], "Industry", "Company size"])
		self.assertEqual(questions["not_apply"]["options"], questions["match"]["options"])

	def test_answers_are_checked_against_the_reference(self):
		self.reference("Two modules", MODULES[:2])
		row = self.row(self.config())
		for missing in self.ANSWERS:
			self.assertRaises(frappe.ValidationError, self.as_guest, engine.save_followup, row.name,
				self.token(row.name), {k: v for k, v in self.ANSWERS.items() if k != missing}, 1)
		self.as_guest(engine.save_followup, row.name, self.token(row.name),
			{**self.ANSWERS, "match": [MODULES[0], "Industry", "Not a module"], "not_apply": ["Company size"]}, 1)
		row.reload()
		self.assertEqual(sorted((a.question_key, a.value) for a in row.answers if a.question_key in ("match", "not_apply")),
			[("match", "Industry"), ("match", MODULES[0]), ("not_apply", "Company size")], "unknown options are dropped")

	def test_a_reference_gone_before_sending_skips_the_set_with_a_todo(self):
		name = self.reference("Two modules", MODULES[:2])
		configuration = self.config()
		row = engine.schedule_set(configuration, self.KEY)
		frappe.db.set_value("Implementation Web Profile", name, "published", 0)
		self.assertFalse(engine.send_invite(frappe.get_doc("Configurator Follow-up", row.name)))
		row.reload()
		self.assertEqual((row.status, row.skip_reason), ("Skipped", "no_matching_reference"))
		self.assertEqual(frappe.db.get_value("ToDo", row.todo, "allocated_to"), SALES)
		self.assertTrue(self.rows(configuration.name, question_set=["not in", [self.KEY, followups.KICKOFF]]),
			"the next set is planned")

	def test_a_cancelled_reference_on_the_row_is_not_sent(self):
		name = self.reference("Two modules", MODULES[:2])
		configuration = self.config()
		row = engine.schedule_set(configuration, self.KEY)
		frappe.db.set_value("Implementation Web Profile", name, "implementation_status", "Cancelled")
		self.assertFalse(engine.send_invite(frappe.get_doc("Configurator Follow-up", row.name)))
		row.reload()
		self.assertEqual((row.status, row.skip_reason), ("Skipped", "no_matching_reference"),
			"published but Cancelled counts as gone, as in the picker")

	def test_choosing_it_now_without_a_reference_leaves_the_skipped_row_alone(self):
		name = self.reference("Two modules", MODULES[:2])
		configuration = self.config()
		# The reference goes between listing and sending: schedule_set stores None, send_invite skips.
		original = engine.find_reference
		calls = []

		def first_then_none(config):
			calls.append(1)
			return name if len(calls) == 1 else None

		engine.find_reference = first_then_none
		self.addCleanup(setattr, engine, "find_reference", original)
		frappe.db.set_value("Implementation Web Profile", name, "published", 0)
		row = engine.schedule_set(configuration, self.KEY, now=True)
		row.reload()
		self.assertEqual((row.status, row.scheduled_on), ("Skipped", None), "not given a due date again")

	def test_sales_picks_a_reference_by_hand_and_it_is_sent(self):
		from phamos.configurator.followups import sales

		name = self.reference("Two modules", MODULES[:2])
		configuration = self.config()
		row = engine.schedule_set(configuration, self.KEY)
		frappe.db.set_value("Implementation Web Profile", name, "published", 0)
		engine.send_invite(frappe.get_doc("Configurator Follow-up", row.name))
		row.reload()
		todo = row.todo
		self.assertEqual(sales.available_actions(row), ["pick_reference"])
		self.assertRaises(frappe.ValidationError, sales.run, row.name, "pick_reference", name)
		frappe.db.set_value("Implementation Web Profile", name, "published", 1)
		sales.run(row.name, "pick_reference", name)
		row.reload()
		self.assertEqual((row.status, row.reference, row.skip_reason), ("Sent", name, None))
		self.assertEqual(frappe.db.get_value("ToDo", todo, "status"), "Closed")


class TestSalesView(FollowupTestBase):
	"""Sales' actions, the band on the Lead and the digest (phamos/phamos#1793)."""

	def setUp(self):
		super().setUp()
		from phamos.configurator.followups import sales

		self.sales = sales

	def sent(self, configuration, set_key="_test_a"):
		self.finish_kickoff(configuration, set_key)
		[row] = self.rows(configuration.name, question_set=set_key)
		row = frappe.get_doc("Configurator Follow-up", row.name)
		self.assertTrue(engine.send_invite(row))
		return row

	def test_send_now_sends_a_planned_row_unless_the_chain_is_paused(self):
		configuration = self.configuration(self.lead())
		[row] = self.rows(configuration.name)
		self.sales.set_paused(configuration.name, 1)
		self.assertRaises(frappe.ValidationError, self.sales.run, row.name, "send_now")
		self.sales.set_paused(configuration.name, 0)
		self.sales.run(row.name, "send_now")
		row = frappe.get_doc("Configurator Follow-up", row.name)
		self.assertEqual(row.status, "Sent")
		self.assertTrue(row.sent_on and row.communication)

	def test_skip_moves_the_chain_on_without_a_mail_and_closes_the_todo(self):
		configuration = self.configuration(self.lead())
		row = self.sent(configuration)
		engine._assign(row, configuration, "stalled")
		row.save(ignore_permissions=True)
		todo = row.todo
		mails = frappe.db.count("Communication", {"reference_name": configuration.opportunity})
		self.sales.run(row.name, "skip")
		row.reload()
		self.assertEqual((row.status, row.skip_reason), ("Skipped", "by_sales"))
		self.assertEqual(frappe.db.get_value("ToDo", todo, "status"), "Closed")
		self.assertEqual([r.status for r in self.rows(configuration.name, question_set="_test_b")], ["Planned"],
			"the next set is planned")
		self.assertEqual(frappe.db.count("Communication", {"reference_name": configuration.opportunity}), mails)

	def test_resend_counts_as_the_reminder(self):
		configuration = self.configuration(self.lead())
		row = self.sent(configuration)
		self.sales.run(row.name, "resend")
		row.reload()
		self.assertEqual(row.reminder_count, 1)
		self.assertEqual(frappe.db.count("Communication", {"reference_name": configuration.opportunity,
			"email_template": "Configurator Follow-up Invite (EN)"}), 3, "kick-off, invite and the resend")
		self.assertRaises(frappe.ValidationError, self.sales.run, row.name, "resend")  # max_reminders = 1

	def test_ask_again_is_a_new_row_and_the_old_one_stays(self):
		configuration = self.configuration(self.lead())
		row = self.sent(configuration)
		self.assertRaises(frappe.ValidationError, self.sales.run, row.name, "ask_again")  # not answered yet
		self.as_guest(engine.save_followup, row.name, self.token(row.name), {"q1": "x"}, 1)
		new = self.sales.run(row.name, "ask_again")
		self.assertNotEqual(new.name, row.name)
		new.reload()
		self.assertEqual((new.question_set, new.status), ("_test_a", "Sent"))
		self.assertGreater(new.sequence, row.sequence)
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "status"), "Completed")

	def test_pause_chain_stops_the_scheduler(self):
		configuration = self.configuration(self.lead())
		[row] = self.rows(configuration.name)
		frappe.db.set_value("Configurator Follow-up", row.name, "scheduled_on", add_days(now_datetime(), -1))
		self.sales.set_paused(configuration.name, 1)
		send_due_on_a_working_day()
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "status"), "Planned")
		self.sales.set_paused(configuration.name, 0)
		send_due_on_a_working_day()
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "status"), "Sent")

	def test_the_band_lists_only_this_leads_rows_in_order_with_the_ranking(self):
		from phamos.configurator.api import list_followups_for_lead

		lead = self.lead()
		configuration = self.configuration(lead)
		configuration.db_set("priority_order", "scope,time,budget")
		self.sent(configuration, "_test_a")
		self.configuration(self.lead(email="cfu-other@example.com"), email="cfu-other@example.com")
		band = list_followups_for_lead(lead)
		self.assertEqual(band["configuration"], configuration.name)
		self.assertEqual(band["ranking"], "Scope › Time › Budget")
		self.assertEqual([(r.question_set, r.sequence) for r in band["rows"]], [("kickoff", 1), ("_test_a", 2)])
		self.assertEqual(band["rows"][1]["actions"], ["skip", "resend"])
		self.assertIsNone(list_followups_for_lead(self.lead(email="cfu-none@example.com")))

	def test_a_user_without_write_on_the_configuration_gets_permission_error(self):
		from phamos.configurator.api import followup_action, set_chain_paused

		reader = "cfu-reader@example.com"
		if not frappe.db.exists("User", reader):
			frappe.get_doc({"doctype": "User", "email": reader, "first_name": "Rita", "send_welcome_email": 0,
				"user_type": "System User"}).insert(ignore_permissions=True)
		configuration = self.configuration(self.lead())
		[row] = self.rows(configuration.name)
		frappe.set_user(reader)
		try:
			self.assertRaises(frappe.PermissionError, followup_action, row.name, "send_now")
			self.assertRaises(frappe.PermissionError, set_chain_paused, configuration.name, 1)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Configurator Follow-up", row.name, "status"), "Planned")

	def test_a_failing_digest_does_not_fail_the_last_answer(self):
		from phamos.configurator.followups import digest

		configuration = self.configuration(self.lead(), modules=1)
		self.finish_kickoff(configuration, "_test_a")
		with patch.object(digest, "render", side_effect=KeyError("gone")):
			for set_key, answers in (("_test_a", {"q1": "x"}), ("_test_b", {f"pain|{MODULES[0]}": "2"})):
				[row] = self.rows(configuration.name, question_set=set_key)
				row = frappe.get_doc("Configurator Follow-up", row.name)
				engine.send_invite(row)
				self.as_guest(engine.save_followup, row.name, self.token(row.name), answers, 1)
		self.assertEqual(frappe.db.get_value("Opportunity", configuration.opportunity, "sales_stage"), "Needs Analysis")
		self.assertTrue(frappe.db.exists("Error Log", {"method": "Configurator follow-up: digest failed"}))

	def test_skipping_the_kickoff_starts_the_recommended_set(self):
		configuration = self.configuration(self.lead())
		[kickoff] = self.rows(configuration.name)
		self.assertIn("skip", self.sales.available_actions(frappe.get_doc("Configurator Follow-up", kickoff.name)))
		self.sales.run(kickoff.name, "skip")
		self.assertEqual([(r.question_set, r.status) for r in self.rows(configuration.name)],
			[("kickoff", "Skipped"), ("_test_b", "Planned")], "the first set of set_order")
