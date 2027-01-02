# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Send to phamos (phamos/phamos#2247): Lead, Opportunity, Sent configuration, consent, summary mail and page.

bench --site <site> run-tests --app phamos --module phamos.tests.test_configurator_submit

Nothing is sent: the summary mail only lands in the Email Queue, which is rolled back with everything else.
"""

import json
import re
from unittest.mock import patch

import frappe
from phamos.marketing import attribution
from phamos.tests.compat import FrappeTestCase, rate_limit_key
from frappe.utils import add_to_date, now_datetime
from frappe.website.serve import get_response

from phamos.configurator import submit as configurator
from phamos.configurator.summary import QUESTION_LABELS, configurator_summary
from phamos.configurator.tokens import make_token
from phamos.marketing.ticketing import consent_token

PREFIX = "_Test Cfg Send "
OFFERED = (PREFIX + "Selling", PREFIX + "Accounting")
NOT_OFFERED = PREFIX + "Hidden"
SALES = "configurator-sales@example.com"
CMD = "phamos.configurator.submit.submit"


def _module(name, offered):
	if not frappe.db.exists("Implementation Module", name):
		# db_insert: only the record is needed, not the module's own rules
		frappe.get_doc({"doctype": "Implementation Module", "name": name, "module_name": name,
			"offered_in_configurator": offered}).db_insert()
	else:
		frappe.db.set_value("Implementation Module", name, "offered_in_configurator", offered)


def payload(email="send-new@example.com", modules=((OFFERED[0], 4), (OFFERED[1], 2)), **answers):
	return json.dumps({
		"schema": 1,
		"answers": {
			"main_interest": "ERPNext",
			"used_erpnext_before": "No",
			"modules": [{"module": m, "target_level": level, "comments": "<b>bold</b>"} for m, level in modules],
			"start_date": "2027-01-15",
			"go_live_target": "2027-06-30",
			"planned_hours_per_week": 10,
			"priority_order": ["time", "budget", "scope"],
			"budget_range": "25–50k",
			"skipped": ["hosting"],
			"answers": {"schema": 1, "migration": "Customers from <script>alert(1)</script>", "wish": "Less Excel"},
			**answers,
		},
		"contact": {"first_name": "Erika", "last_name": "Muster", "email": email, "company_name": "_Test Cfg GmbH",
			"phone": "+49 30 123456"},
		"language": "de",
		"website": "",
		"status": "Won",  # not whitelisted: ignored
	})


def same_on_every_site(test):
	"""What the configurator tests need whatever the site holds: no mail account (muted mails still land in the
	Email Queue), and a fixed exchange rate, as newer ERPNext refuses to fetch one for a Guest. Production needs
	no rate: the company's currency is EUR, like the budget ranges."""
	rate = patch("erpnext.crm.doctype.opportunity.opportunity.get_exchange_rate", return_value=1.1)
	rate.start()
	test.addCleanup(rate.stop)
	test.addCleanup(setattr, frappe.flags, "mute_emails", frappe.flags.mute_emails)
	frappe.flags.mute_emails = True


def _drop_request():
	# Not `request = None`: website rendering (print view, pages) only checks that the attribute exists.
	if hasattr(frappe.local, "request"):
		del frappe.local.request


class TestConfiguratorSubmit(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		for name in OFFERED:
			_module(name, 1)
		_module(NOT_OFFERED, 0)
		if not frappe.db.exists("User", SALES):
			user = frappe.get_doc({"doctype": "User", "email": SALES, "first_name": "Cfg Sales", "send_welcome_email": 0})
			user.insert(ignore_permissions=True)
			user.add_roles("Sales User")
		frappe.db.commit()
		frappe.translate.clear_cache()  # this app's German texts, as the tests run them

	@classmethod
	def tearDownClass(cls):
		# setUpClass commits its modules; remove them so they don't stay on the site as configurator choices.
		frappe.set_user("Administrator")
		for name in (*OFFERED, NOT_OFFERED):
			frappe.db.delete("Implementation Module", {"name": name})
		frappe.db.commit()
		frappe.translate.clear_cache()
		super().tearDownClass()

	def setUp(self):
		frappe.set_user("Administrator")
		# In tests Frappe mails the assignment notification at once, and that commits: keep it out.
		self.notification = patch("frappe.desk.doctype.notification_log.notification_log.send_notification_email")
		self.notification.start()
		same_on_every_site(self)
		frappe.db.savepoint("configurator_submit_test")
		frappe.db.set_single_value("Configurator Settings", {"guests_enabled": 1, "default_sales_contact": SALES,
			"company": (frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")), "max_submissions_per_hour": 5,
			"hosting_item_group": None, "sla_item_group": None})

	def tearDown(self):
		frappe.set_user("Administrator")
		_drop_request()
		frappe.db.rollback(save_point="configurator_submit_test")
		self.notification.stop()

	def send(self, data=None, user="Guest"):
		frappe.set_user(user)
		try:
			return configurator.submit(data or payload())
		finally:
			frappe.set_user("Administrator")

	def configuration_for(self, email):
		return frappe.get_doc("Implementation Configuration", {"contact_email": email})

	# --- who may send ---------------------------------------------------------------------------

	def test_guests_off_refuses_guest_but_not_sales_user(self):
		frappe.db.set_single_value("Configurator Settings", "guests_enabled", 0)
		self.assertRaises(frappe.PermissionError, self.send)
		self.assertFalse(frappe.db.exists("Implementation Configuration", {"contact_email": "send-new@example.com"}))
		answer = self.send(user=SALES)
		self.assertTrue(answer["ok"])
		self.assertEqual(answer["configuration"], self.configuration_for("send-new@example.com").name)

	def test_guest_answer_has_no_internal_names(self):
		answer = self.send()
		self.assertEqual(set(answer), {"ok", "message"})

	def test_honeypot_answers_success_and_stores_nothing(self):
		data = json.loads(payload(email="send-bot@example.com"))
		data["website"] = "https://spam.example.com"
		self.assertEqual(self.send(json.dumps(data)), self.send(payload(email="send-human@example.com")))
		self.assertFalse(frappe.db.exists("Implementation Configuration", {"contact_email": "send-bot@example.com"}))
		self.assertFalse(frappe.db.exists("Lead", {"email_id": "send-bot@example.com"}))

	def test_rate_limit(self):
		from frappe.utils import set_request

		frappe.db.set_single_value("Configurator Settings", "max_submissions_per_hour", 2)
		data = json.loads(payload())
		data["website"] = "bot"  # the honeypot answer is enough to count
		set_request(method="POST", path=f"/api/method/{CMD}")
		frappe.local.request_ip = "203.0.113.47"
		key = rate_limit_key(CMD, "203.0.113.47", 3600)
		frappe.cache.delete(key)
		frappe.set_user("Guest")  # set_user clears form_dict: set the command afterwards
		frappe.form_dict.cmd = CMD
		try:
			for _i in range(2):
				configurator.submit(json.dumps(data))
			self.assertRaises(frappe.RateLimitExceededError, configurator.submit, json.dumps(data))
		finally:
			frappe.cache.delete(key)
			_drop_request()
			frappe.local.request_ip = None
			frappe.set_user("Administrator")

	# --- what is created --------------------------------------------------------------------------

	def test_new_email_creates_lead_opportunity_and_sent_configuration(self):
		self.send()
		configuration = self.configuration_for("send-new@example.com")
		self.assertEqual((configuration.status, configuration.origin, configuration.language), ("Sent", "Visitor", "de"))
		self.assertTrue(configuration.submitted_on)
		self.assertEqual(configuration.contact_name, "Erika Muster")
		self.assertEqual(configuration.company_name, "_Test Cfg GmbH")
		self.assertEqual(configuration.sales_contact, SALES)
		self.assertEqual([(r.module, r.target_level) for r in configuration.modules], [(OFFERED[0], 4), (OFFERED[1], 2)])
		self.assertEqual(configuration.priority_order, "time,budget,scope")
		self.assertEqual(json.loads(configuration.skipped), ["hosting"])

		lead = frappe.get_doc("Lead", configuration.lead)
		self.assertEqual((lead.email_id, lead.get(attribution.source_field())), ("send-new@example.com", "Configurator"))
		opportunity = frappe.get_doc("Opportunity", configuration.opportunity)
		self.assertEqual((opportunity.opportunity_from, opportunity.party_name), ("Lead", lead.name))
		# the language of the page the visitor used, not the site's default (#2542)
		self.assertEqual((lead.language, opportunity.language), ("de", "de"))
		self.assertEqual(opportunity.opportunity_owner, SALES)
		self.assertTrue(frappe.db.exists("ToDo", {"reference_type": "Opportunity", "reference_name": opportunity.name,
			"allocated_to": SALES, "status": "Open"}))

	def test_existing_lead_is_reused(self):
		self.send(payload(email="send-again@example.com"))
		first = self.configuration_for("send-again@example.com")
		self.send(payload(email="Send-Again@example.com"))
		self.assertEqual(frappe.db.count("Lead", {"email_id": "send-again@example.com"}), 1)
		leads = frappe.get_all("Implementation Configuration", filters={"contact_email": "send-again@example.com"},
			pluck="lead")
		self.assertEqual(leads, [first.lead, first.lead])

	def test_existing_lead_keeps_its_language(self):
		self.send(payload(email="send-lang@example.com"))
		lead = self.configuration_for("send-lang@example.com").lead
		frappe.db.set_value("Lead", lead, "language", "en")
		self.send(payload(email="send-lang@example.com"))
		self.assertEqual(frappe.db.get_value("Lead", lead, "language"), "en")
		# each Opportunity follows its own configuration
		self.assertEqual(set(frappe.get_all("Opportunity", filters={"party_name": lead}, pluck="language")), {"de"})

	# --- double opt-in ---------------------------------------------------------------------------

	def consent(self, email="send-new@example.com"):
		return frappe.db.get_value("Lead", {"email_id": email},
			["name", "phamos_contact_consent", "phamos_contact_consent_on"], as_dict=True)

	def confirm(self, name, token):
		frappe.set_user("Guest")
		try:
			return configurator.confirm_followups(name, token)
		finally:
			frappe.set_user("Administrator")

	def test_sending_sets_no_consent(self):
		# Anyone can type any address: sending alone is no consent, a second send neither.
		self.send()
		self.send()
		lead = self.consent()
		self.assertEqual((lead.phamos_contact_consent, lead.phamos_contact_consent_on), (0, None))

	def test_the_yes_from_the_summary_link_sets_consent_once(self):
		self.send()
		name = self.configuration_for("send-new@example.com").name
		self.assertEqual(self.confirm(name, make_token(name, "summary", 90)), {"ok": True})
		lead = self.consent()
		self.assertEqual(lead.phamos_contact_consent, 1)
		self.assertTrue(lead.phamos_contact_consent_on)
		self.assertTrue(frappe.db.exists("Comment", {"reference_doctype": "Lead", "reference_name": lead.name,
			"comment_type": "Info", "content": ["like", f"%{name}%"]}))

		# A second yes on the same link changes nothing.
		self.confirm(name, make_token(name, "summary", 90))
		self.assertEqual(frappe.db.count("Comment", {"reference_doctype": "Lead", "reference_name": lead.name,
			"comment_type": "Info"}), 1)

		# A later configuration asks again (#1787: every configuration needs its own yes). Its yes is recorded
		# for it; the Lead keeps the date of the first one.
		self.send()
		later = frappe.get_all("Implementation Configuration", filters={"contact_email": "send-new@example.com",
			"name": ["!=", name]}, pluck="name")[0]
		self.assertEqual(configurator.followup_state(frappe.get_doc("Implementation Configuration", later)), "ask")
		self.confirm(later, make_token(later, "summary", 90))
		self.assertTrue(frappe.db.get_value("Implementation Configuration", later, "followups_confirmed_on"))
		self.assertEqual(self.consent().phamos_contact_consent_on, lead.phamos_contact_consent_on)
		self.assertEqual(frappe.db.count("Comment", {"reference_doctype": "Lead", "reference_name": lead.name,
			"comment_type": "Info"}), 2)

	def test_the_yes_needs_the_configuration_s_own_summary_token(self):
		self.send(payload(email="send-one@example.com"))
		self.send(payload(email="send-two@example.com"))
		one = self.configuration_for("send-one@example.com").name
		two = self.configuration_for("send-two@example.com").name
		for token in (make_token(two, "summary", 90), make_token(one, "followup", 90), "", "1.forged"):
			with self.subTest(token=token):
				self.assertRaises(frappe.DoesNotExistError, self.confirm, one, token)
		self.assertRaises(frappe.DoesNotExistError, self.confirm, ["x"], "y")
		self.assertEqual(self.consent("send-one@example.com").phamos_contact_consent, 0)

	def test_summary_page_asks_until_confirmed(self):
		self.send()
		name = self.configuration_for("send-new@example.com").name
		token = make_token(name, "summary", 90)
		status, html = self.summary_page(name, token)
		self.assertEqual(status, 200)
		self.assertIn("Ja, schicken Sie mir die Rückfragen", html)
		self.confirm(name, token)
		status, html = self.summary_page(name, token)
		self.assertNotIn("Ja, schicken Sie mir die Rückfragen", html)
		self.assertIn("Vielen Dank. Sie erhalten einige kurze Rückfragen per E-Mail.", html)

	def test_opportunity_amount_and_closing_from_answers(self):
		self.send()
		opportunity = frappe.get_doc("Opportunity", self.configuration_for("send-new@example.com").opportunity)
		self.assertEqual(opportunity.opportunity_amount, 37_500)
		self.assertEqual(str(opportunity.expected_closing), "2027-06-30")

	def test_opportunity_values_only_filled_when_empty(self):
		configuration = frappe._dict(budget_range="> 100k EUR", go_live_target="2027-06-30")
		filled = frappe._dict(opportunity_amount=1234, expected_closing="2027-01-01")
		configurator.fill_opportunity(filled, configuration)
		self.assertEqual((filled.opportunity_amount, filled.expected_closing), (1234, "2027-01-01"))
		empty = frappe._dict(opportunity_amount=0, expected_closing=None)
		configurator.fill_opportunity(empty, configuration)
		self.assertEqual((empty.opportunity_amount, empty.expected_closing), (100_000, "2027-06-30"))
		undecided = frappe._dict(opportunity_amount=0, expected_closing=None)
		configurator.fill_opportunity(undecided, frappe._dict(budget_range="Not decided"))
		self.assertFalse(undecided.opportunity_amount)

	# --- refused: nothing is kept ----------------------------------------------------------------------

	def assert_nothing_created(self, email):
		self.assertFalse(frappe.db.exists("Implementation Configuration", {"contact_email": email}))
		self.assertFalse(frappe.db.exists("Lead", {"email_id": email}))
		self.assertFalse(frappe.db.exists("Opportunity", {"contact_email": email}))
		self.assertFalse(frappe.db.exists("Email Queue Recipient", {"recipient": email}))

	def test_invalid_level_creates_nothing(self):
		for level in (0, 7, "x"):
			with self.subTest(level=level):
				email = f"send-level-{level}@example.com"
				self.assertRaises(frappe.ValidationError, self.send, payload(email=email, modules=[(OFFERED[0], level)]))
				self.assert_nothing_created(email)

	def test_unknown_or_not_offered_module_creates_nothing(self):
		for module in (PREFIX + "Does Not Exist", NOT_OFFERED):
			with self.subTest(module=module):
				email = "send-module@example.com"
				self.assertRaises(frappe.ValidationError, self.send, payload(email=email, modules=[(module, 3)]))
				self.assert_nothing_created(email)

	def test_failure_after_the_lead_rolls_everything_back(self):
		email = "send-late-failure@example.com"
		with patch.object(configurator, "_send_summary", side_effect=frappe.ValidationError("mail broken")):
			self.assertRaises(frappe.ValidationError, self.send, payload(email=email))
		self.assert_nothing_created(email)

	def test_nothing_commits_in_the_middle_of_a_request(self):
		# A commit inside the request (e.g. the print view's Access Log) would keep half of a failed submit.
		# GET: in tests the Access Log only commits within a GET request; outside tests it always does.
		from frappe.utils import set_request

		set_request(method="GET", path=f"/api/method/{CMD}")
		frappe.local.request_ip = "203.0.113.48"
		try:
			with patch.object(frappe.db, "commit") as commit:
				self.send()
			commit.assert_not_called()
		finally:
			frappe.cache.delete(rate_limit_key(None if frappe.__version__.startswith("15.") else CMD, "203.0.113.48", 3600))
			frappe.local.request_ip = None
		self.assertTrue(frappe.db.exists("Implementation Configuration", {"contact_email": "send-new@example.com"}))

	def test_first_name_and_valid_email_required(self):
		data = json.loads(payload())
		data["contact"]["first_name"] = " "
		self.assertRaises(frappe.ValidationError, self.send, json.dumps(data))
		data = json.loads(payload(email="not-an-email"))
		self.assertRaises(frappe.ValidationError, self.send, json.dumps(data))

	# --- review findings !1420 ---------------------------------------------------------------------

	def test_only_one_email_address(self):
		for email in ("send-one@example.com,other@example.org", "send-one@example.com;other@example.org",
				"send-one@example.com other@example.org"):
			with self.subTest(email=email):
				self.assertRaises(frappe.ValidationError, self.send, payload(email=email))
				self.assertFalse(frappe.db.exists("Email Queue Recipient", {"recipient": "other@example.org"}))
				self.assert_nothing_created("send-one@example.com")

	def test_level_with_a_unicode_digit_is_a_validation_error(self):
		email = "send-level-unicode@example.com"
		self.assertRaises(frappe.ValidationError, self.send, payload(email=email, modules=[(OFFERED[0], "²")]))
		self.assert_nothing_created(email)

	def test_company_falls_back_to_the_site_default(self):
		# ERPNext also fills it from the defaults; submit names the fallback so it doesn't depend on that.
		default = frappe.defaults.get_global_default("company")
		if not default:
			self.skipTest("the site has no default company")
		frappe.db.set_single_value("Configurator Settings", "company", None)
		self.send(payload(email="send-company@example.com"))
		opportunity = self.configuration_for("send-company@example.com").opportunity
		self.assertEqual(frappe.db.get_value("Opportunity", opportunity, "company"), default)

	def test_hosting_only_from_the_items_the_page_offers(self):
		group = PREFIX + "Hosting"
		if not frappe.db.exists("Item Group", group):
			frappe.get_doc({"doctype": "Item Group", "item_group_name": group,
				"parent_item_group": "All Item Groups"}).insert(ignore_permissions=True)
		items = {}
		for name, item_group, disabled in (("Offered", group, 0), ("Disabled", group, 1),
				("Internal", "All Item Groups", 0)):
			code = items[name] = f"{PREFIX}{name} Item"
			if not frappe.db.exists("Item", code):
				frappe.get_doc({"doctype": "Item", "item_code": code, "item_group": item_group, "stock_uom": "Nos",
					"is_stock_item": 0, "disabled": disabled}).insert(ignore_permissions=True)

		# No group set: no hosting Item is offered, so none is accepted
		self.assertRaises(frappe.ValidationError, self.send, payload(email="send-host-0@example.com",
			hosting=items["Internal"]))
		frappe.db.set_single_value("Configurator Settings", "hosting_item_group", group)
		for name in ("Disabled", "Internal"):
			with self.subTest(item=name):
				email = f"send-host-{name.lower()}@example.com"
				self.assertRaises(frappe.ValidationError, self.send, payload(email=email, hosting=items[name]))
				self.assert_nothing_created(email)
		self.send(payload(email="send-host-ok@example.com", hosting=items["Offered"]))
		self.assertEqual(self.configuration_for("send-host-ok@example.com").hosting, items["Offered"])

	def test_payload_size_counts_for_a_parsed_body_too(self):
		data = json.loads(payload(email="send-large@example.com"))
		data["padding"] = "x" * configurator.MAX_PAYLOAD  # an ignored key: only the size check refuses it
		self.assertRaises(frappe.ValidationError, self.send, data)
		self.assert_nothing_created("send-large@example.com")

	# --- mail and summary page ---------------------------------------------------------------------

	def test_summary_mail_queued_with_pdf(self):
		self.send()
		configuration = self.configuration_for("send-new@example.com")
		queue = frappe.get_all("Email Queue", filters={"reference_doctype": "Implementation Configuration",
			"reference_name": configuration.name}, fields=["name", "message"])
		self.assertEqual(len(queue), 1)
		self.assertEqual(frappe.get_all("Email Queue Recipient", filters={"parent": queue[0].name}, pluck="recipient"),
			["send-new@example.com"])
		message = queue[0].message
		self.assertTrue("Content-Type: application/pdf" in message, "the mail has no PDF part")
		self.assertTrue(f"Konfiguration-{configuration.name}.pdf" in message, "German file name")
		self.assertTrue("/configurator_summary?c=" in message, "link to the summary page")

	def mail_html(self, email="send-new@example.com"):
		"""The HTML part of the queued summary mail, decoded (the queue keeps it quoted-printable)."""
		from email import message_from_string, policy

		configuration = self.configuration_for(email)
		message = frappe.db.get_value("Email Queue", {"reference_doctype": "Implementation Configuration",
			"reference_name": configuration.name}, "message")
		parts = [part for part in message_from_string(message, policy=policy.default).walk()
			if part.get_content_type() == "text/html"]
		return parts[0].get_content()

	def test_german_mail_is_german_and_links_the_imprint_page(self):
		# #2542: the sentence about follow-up questions stayed English (its de.csv row was read with the wrong
		# columns), and the imprint link led to a page the website doesn't have.
		with patch.object(configurator, "summary_pdf", return_value=b"%PDF-1.4 test"):
			self.send()
		html = self.mail_html()
		self.assertIn("Dürfen wir Ihnen einige kurze Rückfragen", html)
		self.assertNotIn("May we send you", html)
		self.assertIn("Die Zusammenfassung finden Sie als PDF im Anhang", html)
		self.assertIn('/impressum"', html)
		self.assertNotIn("/de/impressum", html)
		self.assertIn("/de/datenschutz", html)

	def test_mail_without_pdf_promises_no_attachment(self):
		with patch.object(configurator, "summary_pdf", side_effect=OSError("no wkhtmltopdf")):
			self.send()
		html = self.mail_html()
		self.assertNotIn("PDF", html)
		self.assertIn("Vielen Dank für Ihre Konfiguration.", html)
		self.assertIn("Sie können die Zusammenfassung in den nächsten 90 Tagen online öffnen:", html)
		self.assertIn("/configurator_summary?c=", html)

	def test_chosen_answers_show_their_words_in_the_summary(self):
		# #2542: the summary showed the stored keys ("master_data", "key_users") and a label the page doesn't use.
		data = json.loads(payload(email="send-words@example.com"))
		data["answers"]["answers"] = {"schema": 1, "migration": "master_data", "training": "key_users",
			"different": "Sondermaschinen"}
		self.send(json.dumps(data))
		name = self.configuration_for("send-words@example.com").name
		status, html = self.summary_page(name, make_token(name, "summary", 90))
		self.assertEqual(status, 200)
		for text in ("Stammdaten", "Key-User", "Anders als andere", "Sondermaschinen"):
			self.assertIn(text, html)
		for text in ("master_data", "key_users", "Was danach anders sein soll"):
			self.assertNotIn(text, html)

	def test_every_skipped_question_shows_its_name_in_the_summary(self):
		# #2542: a skipped apps question showed as "apps". Read from the page's own list, so a new question counts too.
		with open(frappe.get_app_path("phamos", "..", "spa_shared", "configurator", "screens.js"), encoding="utf-8") as f:
			keys = set(re.findall(r'^\s+key: "(\w+)"', f.read(), re.M))
		keys -= {"operation", "timeline"}  # screens of several questions, which are skipped one by one
		self.assertIn("apps", keys)
		self.assertEqual(keys - set(QUESTION_LABELS), set())
		self.send(payload(email="send-skipped@example.com", skipped=["apps", "special_dates"]))
		summary = configurator_summary(self.configuration_for("send-skipped@example.com"))
		self.assertEqual(summary.skipped, ["Erweiterungen und Apps", "Wichtige Termine"])

	def test_number_of_users_is_stored_and_shown(self):
		with patch("frappe.utils.pdf.get_pdf", return_value=b"%PDF") as get_pdf:
			self.send(payload(email="send-users@example.com", number_of_users=37))
		self.assertIn("Anzahl Benutzer", get_pdf.call_args.args[0], "the PDF of the mail")
		configuration = self.configuration_for("send-users@example.com")
		self.assertEqual(configuration.number_of_users, 37)
		self.assertIn(("Anzahl Benutzer", "37"), configurator_summary(configuration).operation)
		_status, html = self.summary_page(configuration.name, make_token(configuration.name, "summary", 90))
		self.assertIn("Anzahl Benutzer", html)
		self.assertFalse(frappe.db.get_value("Lead", configuration.lead, "no_of_employees"), "users are not employees")

	def test_a_number_of_users_that_can_t_be_is_not_answered(self):
		for value in (None, "", 0, -5, "many", 100_001, [], {}):
			self.assertIsNone(configurator._answers({"number_of_users": value})["number_of_users"], value)
		self.assertEqual(configurator._answers({"number_of_users": "100000"})["number_of_users"], 100_000)
		# answers from before the question existed
		self.send(payload(email="send-no-users@example.com"))
		configuration = self.configuration_for("send-no-users@example.com")
		self.assertFalse(configuration.number_of_users)
		self.assertNotIn("Anzahl Benutzer", dict(configurator_summary(configuration).operation))

	def test_company_size_is_not_invented(self):
		# #2542: Frappe fills the first option of the Select, "1-10", into every new Lead and Opportunity.
		self.send(payload(email="send-size@example.com"))
		configuration = self.configuration_for("send-size@example.com")
		lead = frappe.get_doc("Lead", configuration.lead)
		self.assertFalse(lead.no_of_employees)
		self.assertFalse(frappe.db.get_value("Opportunity", configuration.opportunity, "no_of_employees"))
		lead.save(ignore_permissions=True)
		self.assertFalse(frappe.db.get_value("Lead", lead.name, "no_of_employees"), "saving fills nothing in either")

	def test_known_company_size_reaches_the_opportunity(self):
		lead = frappe.get_doc({"doctype": "Lead", "first_name": "Erika", "email_id": "send-known-size@example.com",
			"no_of_employees": "51-200"}).insert(ignore_permissions=True)
		self.send(payload(email="send-known-size@example.com"))
		configuration = self.configuration_for("send-known-size@example.com")
		self.assertEqual(configuration.lead, lead.name)
		self.assertEqual(frappe.db.get_value("Lead", lead.name, "no_of_employees"), "51-200")
		self.assertEqual(frappe.db.get_value("Opportunity", configuration.opportunity, "no_of_employees"), "51-200")

	def summary_page(self, name, token):
		frappe.set_user("Guest")
		try:
			frappe.form_dict.update({"c": name, "t": token})
			response = get_response("configurator_summary")
			return response.status_code, response.get_data(as_text=True)
		finally:
			frappe.set_user("Administrator")
			frappe.local.form_dict = frappe._dict()

	def test_summary_token_opens_the_page_and_escapes(self):
		self.send()
		name = self.configuration_for("send-new@example.com").name
		status, html = self.summary_page(name, make_token(name, "summary", 90))
		self.assertEqual(status, 200)
		self.assertIn("Ihre Konfiguration", html)  # in the configuration's language
		self.assertNotIn("Live mit echten Daten", html)  # no target level: step 1 doesn't ask it (#2375)
		self.assertNotIn("Ziel-Level", html)
		self.assertIn("Erika Muster", html)
		self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
		self.assertNotIn("<script>alert(1)</script>", html)
		self.assertIn("&lt;b&gt;bold&lt;/b&gt;", html)

	def test_module_go_live_and_dates_to_know_reach_the_summary(self):
		data = json.loads(payload(email="send-dates@example.com"))
		modules = data["answers"]["modules"]
		modules[0]["go_live_date"] = "2027-03-31"
		modules[1]["go_live_date"] = ""  # with the whole system
		data["answers"]["answers"]["special_dates"] = [
			{"date": "2027-06-30", "label": "Ende des Geschäftsjahres"}, {"date": "", "label": "<i>Messe</i>"}]
		self.send(json.dumps(data))
		configuration = self.configuration_for("send-dates@example.com")
		self.assertEqual([str(r.go_live_date) if r.go_live_date else None for r in configuration.modules],
			["2027-03-31", None])

		name = configuration.name
		status, html = self.summary_page(name, make_token(name, "summary", 90))
		self.assertEqual(status, 200)
		self.assertIn("31.03.2027", html)
		self.assertIn("Live bis", html)
		self.assertIn("30.06.2027: Ende des Geschäftsjahres", html)
		self.assertIn("&lt;i&gt;Messe&lt;/i&gt;", html)

	def test_summary_refuses_other_wrong_and_expired_tokens(self):
		self.send(payload(email="send-one@example.com"))
		self.send(payload(email="send-two@example.com"))
		one = self.configuration_for("send-one@example.com").name
		two = self.configuration_for("send-two@example.com").name
		expired = consent_token(f"implementation-configuration|summary|{one}",
			int(add_to_date(now_datetime(), days=-1).timestamp()))
		for token in (make_token(two, "summary", 90), make_token(one, "followup", 90), expired, "", "1.forged"):
			with self.subTest(token=token):
				status, html = self.summary_page(one, token)
				self.assertEqual(status, 404)
				self.assertNotIn("send-one@example.com", html)
				self.assertNotIn("_Test Cfg GmbH", html)

	def test_other_apps_are_kept_and_shown_in_the_summary(self):
		data = json.loads(payload(email="send-other-apps@example.com"))
		data["answers"]["answers"]["other_apps"] = ["Frappe Insights", "<b>Our own app</b>"]
		self.send(json.dumps(data))
		configuration = self.configuration_for("send-other-apps@example.com")
		self.assertEqual(json.loads(configuration.answers)["other_apps"], ["Frappe Insights", "<b>Our own app</b>"])
		html = frappe.get_print("Implementation Configuration", configuration.name, print_format="Configuration Summary")
		self.assertIn("Andere Apps", html)
		self.assertIn("Frappe Insights, &lt;b&gt;Our own app&lt;/b&gt;", html)

	def test_felt_depth_is_stored_cut_to_ten_and_shown_in_the_summary(self):
		# #2381: the slider's 0–10 per module; out-of-range values are cut, junk is left empty
		data = json.loads(payload(email="send-depth@example.com"))
		data["answers"]["modules"][0]["felt_depth"] = 14
		self.send(json.dumps(data))
		configuration = self.configuration_for("send-depth@example.com")
		self.assertEqual(configuration.modules[0].felt_depth, 10)
		html = frappe.get_print("Implementation Configuration", configuration.name, print_format="Configuration Summary")
		self.assertIn("Gefühlte Tiefe", html)
		self.assertIn("10/10", html)

		data = json.loads(payload(email="send-depth-junk@example.com"))
		data["answers"]["modules"][0]["felt_depth"] = {"x": 1}
		self.send(json.dumps(data))
		self.assertFalse(self.configuration_for("send-depth-junk@example.com").modules[0].felt_depth)
		# a configuration without any depth (sent before #2381) shows no depth column, not "0/10"
		html = frappe.get_print("Implementation Configuration", self.configuration_for("send-depth-junk@example.com").name,
			print_format="Configuration Summary")
		self.assertNotIn("0/10", html)
		self.assertNotIn("Gefühlte Tiefe", html)

	def test_not_decided_yet_shows_as_an_answer_not_as_skipped(self):
		# user test 2026-12-19: "Not decided yet" is unknown but not skipped; "I don't know" is both
		data = json.loads(payload(email="send-undecided@example.com"))
		data["answers"]["skipped"] = ["sla"]
		data["answers"]["answers"]["unknown"] = ["hosting", "sla"]
		self.send(json.dumps(data))
		configuration = self.configuration_for("send-undecided@example.com")
		html = frappe.get_print("Implementation Configuration", configuration.name, print_format="Configuration Summary")
		self.assertEqual(html.count("Noch nicht entschieden"), 1)  # hosting only; support is listed as skipped

	def test_print_format_renders_in_the_configuration_language(self):
		self.send()
		configuration = self.configuration_for("send-new@example.com")
		html = frappe.get_print("Implementation Configuration", configuration.name, print_format="Configuration Summary")
		self.assertIn("Ihre Konfiguration", html)
		self.assertNotIn("Live mit echten Daten", html)  # no target level (#2375)
		self.assertIn("&lt;script&gt;", html)
		self.assertNotIn("<script>alert(1)</script>", html)
