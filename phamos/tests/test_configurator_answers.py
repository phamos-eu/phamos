"""Sales sees the prospect's answers on Lead and Opportunity (phamos/phamos#2561).

bench --site <site> run-tests --app phamos --module phamos.tests.test_configurator_answers
"""

import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.configurator import answers
from phamos.configurator.submit import submit
from phamos.custom_scripts.custom_python.lead_dashboard import get_lead_dashboard_data
from phamos.custom_scripts.custom_python.opportunity_dashboard import get_opportunity_dashboard_data
from phamos.tests.test_configurator_submit import OFFERED, SALES, _module, payload, same_on_every_site

NOBODY = "configurator-answers-nobody@example.com"
CHALLENGE = "Stock is <script>alert(1)</script> never right"


class TestConfiguratorAnswers(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		# In tests Frappe mails the assignment notification at once, and that commits: keep it out.
		notification = patch("frappe.desk.doctype.notification_log.notification_log.send_notification_email")
		notification.start()
		self.addCleanup(notification.stop)
		same_on_every_site(self)
		frappe.db.savepoint("configurator_answers")
		for name in OFFERED:
			_module(name, 1)
		if not frappe.db.exists("User", SALES):
			frappe.get_doc({"doctype": "User", "email": SALES, "first_name": "Cfg Sales", "send_welcome_email": 0,
				"roles": [{"role": "Sales User"}]}).insert(ignore_permissions=True)
		frappe.db.set_single_value("Configurator Settings", {"guests_enabled": 1, "default_sales_contact": SALES,
			"company": (frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")), "max_submissions_per_hour": 5,
			"hosting_item_group": None, "sla_item_group": None})

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="configurator_answers")
		frappe.clear_document_cache("User", SALES)

	def sent(self, email="answers@example.com", company="_Test Cfg GmbH", lang="de"):
		data = json.loads(payload(email, answers={"schema": 1, "challenge": CHALLENGE, "migration": "master_data"}))
		data["contact"]["company_name"] = company
		data["language"] = lang
		self.as_user("Guest", submit, json.dumps(data))
		return frappe.get_last_doc("Implementation Configuration", {"contact_email": email})

	def as_user(self, user, method, *args, lang="de"):
		before = frappe.local.lang
		frappe.set_user(user)
		frappe.local.lang = lang
		try:
			return method(*args)
		finally:
			frappe.set_user("Administrator")
			frappe.local.lang = before

	def test_lead_and_opportunity_show_the_essentials(self):
		config = self.sent()
		for doctype, name in (("Lead", config.lead), ("Opportunity", config.opportunity)):
			info = self.as_user(SALES, answers.get_for_record, doctype, name)
			self.assertEqual(info["configuration"], config.name)
			values = {row["label"]: row["value"] for row in info["essentials"]}
			self.assertEqual(list(values), ["Module", "Startdatum", "Größte Herausforderung"])
			self.assertIn(OFFERED[0], values["Module"])
			self.assertEqual(values["Startdatum"], "15.01.2027")

	def test_all_answers_in_the_reader_s_language_and_escaped(self):
		config = self.sent(lang="en")
		german = self.as_user(SALES, answers.get_answers, config.name)["html"]
		self.assertIn("Stammdaten", german)
		self.assertIn("Übersprungene Fragen", german)
		self.assertNotIn("<script>alert", german)
		self.assertIn("&lt;script&gt;alert", german)
		# what speaks to the prospect is left out
		self.assertNotIn("Nächste Schritte", german)
		self.assertNotIn("Ihre Wünsche", german)
		self.assertIn("Master data", self.as_user(SALES, answers.get_answers, config.name, lang="en")["html"])

	def test_standard_print_has_no_raw_answers(self):
		config = self.sent()
		revision = answers.first_sent(config.name)
		for doctype, name in ((config.doctype, config.name), (answers.DOCTYPE, revision)):
			for print_format in ("Standard", None):
				self.assertNotIn("<script>alert", frappe.get_print(doctype, name, print_format=print_format))

	def test_says_when_staff_changed_the_answers(self):
		config = self.sent()
		self.assertIsNone(answers.get_answers(config.name)["changed_since"])
		config.reload()
		config.planned_hours_per_week = 4
		config.save()
		revision = answers.get_answers(config.name)["changed_since"]
		self.assertEqual(frappe.db.get_value(answers.DOCTYPE, revision, ["configuration", "revision_number"]),
			(config.name, 1))

	def test_newest_first_on_a_lead_with_several(self):
		first, second = self.sent(), self.sent()
		self.assertEqual(first.lead, second.lead)
		frappe.db.set_value(first.doctype, first.name, "submitted_on", "2026-12-01 10:00:00")
		info = answers.get_for_record("Lead", first.lead)
		self.assertEqual((info["configuration"], info["others"]), (second.name, [first.name]))
		own = answers.get_for_record("Opportunity", first.opportunity)
		self.assertEqual((own["configuration"], own["others"]), (first.name, []))

	def test_opportunity_of_an_existing_customer(self):
		config = self.sent()
		frappe.db.set_value(config.doctype, config.name, "lead", None)
		self.assertEqual(answers.get_for_record("Opportunity", config.opportunity)["configuration"], config.name)

	def test_nothing_without_a_sent_configuration(self):
		config = self.sent()
		frappe.db.set_value(config.doctype, config.name, {"origin": "Staff", "submitted_on": None})
		self.assertIsNone(answers.get_for_record("Lead", config.lead))

	def test_only_who_may_read_configurations(self):
		if not frappe.db.exists("User", NOBODY):
			frappe.get_doc({"doctype": "User", "email": NOBODY, "first_name": "Nobody", "send_welcome_email": 0,
				"roles": [{"role": "Website Manager"}]}).insert(ignore_permissions=True)
		config = self.sent()
		for user in (NOBODY, "Guest"):
			with self.assertRaises(frappe.PermissionError):
				self.as_user(user, answers.get_for_record, "Lead", config.lead)
			with self.assertRaises(frappe.PermissionError):
				self.as_user(user, answers.get_answers, config.name)
		# may read the Lead, but no configurations: the form stays as it was
		allowed = frappe.has_permission
		with patch.object(answers.frappe, "has_permission",
				side_effect=lambda doctype, *a, **k: doctype == "Lead" and allowed(doctype, *a, **k)):
			self.assertIsNone(answers.get_for_record("Lead", config.lead))

	def test_todo_names_the_company_in_the_sales_contact_s_language(self):
		frappe.db.set_value("User", SALES, "language", "de")
		frappe.clear_document_cache("User", SALES)
		config = self.sent(company="Müller & Söhne", lang="en")
		todo = frappe.db.get_value("ToDo", {"reference_name": config.opportunity}, "description")
		self.assertEqual(todo, "Neue Anfrage aus dem Konfigurator: Müller &amp; Söhne")
		config = self.sent(email="answers-private@example.com", company="", lang="en")
		todo = frappe.db.get_value("ToDo", {"reference_name": config.opportunity}, "description")
		self.assertEqual(todo, "Neue Anfrage aus dem Konfigurator: Erika Muster")

	def test_configuration_is_under_the_connections(self):
		for method in (get_lead_dashboard_data, get_opportunity_dashboard_data):
			items = [item for group in method({"transactions": []})["transactions"] for item in group["items"]]
			self.assertIn("Implementation Configuration", items)
