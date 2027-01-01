# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Privacy, URL and contact rules of the Web Profile pages (phamos/phamos#1492, #1505–#1512).

Integration tests: they create their own Employee, Customer, Contact and Web Profiles and roll
everything back afterwards. Run with
    bench --site <site> run-tests --module phamos.tests.test_web_profile
"""

import frappe
from phamos.marketing import attribution
from phamos.tests.compat import FrappeTestCase
from frappe.utils import add_years, getdate, nowdate

from phamos.web_profile import contact
from phamos.web_profile.i18n import localized
from phamos.web_profile.sections import build_profile, find_item, get_items

CUSTOMER = "WP Test Kunde GmbH"


def _reset_items():
	"""Rendered items are cached in redis and per request; tests change records between reads."""
	frappe.local.web_profile_items = None
	frappe.cache.delete_value("web_profile_items")


def _person_item(profile_name):
	_reset_items()
	return next(i for i in get_items("people", "en") if i.name == profile_name)


class TestWebProfile(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.local.lang = "en"
		company = frappe.defaults.get_global_default("company") or frappe.get_all("Company", pluck="name", limit=1)[0]
		gender = frappe.get_all("Gender", pluck="name", limit=1)[0]

		cls.employee = frappe.get_doc({
			"doctype": "Employee", "first_name": "Testa", "last_name": "Webprofil", "company": company,
			"gender": gender, "date_of_birth": "1990-01-01", "date_of_joining": add_years(nowdate(), -3),
			"status": "Active",
		}).insert(ignore_permissions=True).name
		cls.person = frappe.get_doc({
			"doctype": "Person Web Profile", "party_type": "Employee", "party": cls.employee, "published": 1,
		}).insert(ignore_permissions=True)

		if not frappe.db.exists("Customer", CUSTOMER):
			frappe.get_doc({
				"doctype": "Customer", "customer_name": CUSTOMER, "customer_type": "Company",
				"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}) or "All Customer Groups",
				"territory": frappe.db.get_value("Territory", {"is_group": 0}) or "All Territories",
			}).insert(ignore_permissions=True)
		cls.stakeholder = frappe.get_doc({
			"doctype": "Stakeholder Web Profile", "stakeholder_type": "Customer", "party_type": "Customer",
			"party": CUSTOMER, "publish_as": "Anonymous", "region": "DACH", "published": 1,
		}).insert(ignore_permissions=True)

		cls.contact = frappe.get_doc({
			"doctype": "Contact", "first_name": "Tina", "last_name": "Kontakt",
			"email_ids": [{"email_id": "tina.kontakt@example.com", "is_primary": 1}],
			"links": [{"link_doctype": "Customer", "link_name": CUSTOMER}],
		}).insert(ignore_permissions=True).name
		cls.external = frappe.get_doc({
			"doctype": "Person Web Profile", "party_type": "Customer", "party": CUSTOMER, "contact": cls.contact,
			"publication_consent": 1, "publication_consent_date": nowdate(),
			"contact_consent": 1, "contact_consent_date": nowdate(), "published": 1,
		}).insert(ignore_permissions=True)

	@classmethod
	def tearDownClass(cls):
		super().tearDownClass()  # rolls back the records above
		_reset_items()  # the cache may still hold items built from them

	def setUp(self):
		frappe.local.lang = "en"
		_reset_items()
		# Every test starts from the records of setUpClass: changes are undone after each test.
		frappe.db.savepoint("web_profile_test")

	def tearDown(self):
		frappe.db.rollback(save_point="web_profile_test")
		_reset_items()

	def _submit(self, slug, section="people", **overrides):
		values = {"section": section, "slug": slug, "lang": "en", "sender_name": "Test Visitor",
			"sender_email": "visitor@example.com", "message": "Hello", "privacy_consent": 1}
		values.update(overrides)
		return contact.submit(**values)

	# --- texts -------------------------------------------------------------------------------------

	def test_localized_falls_back_to_german_then_any_language(self):
		record = frappe._dict(texts={"de": {"summary": "Deutsch"}, "fr": {"summary": "Français", "title": "Titre"}})
		self.assertEqual(localized(record, "summary", "en"), "Deutsch")
		self.assertEqual(localized(record, "title", "en"), "Titre")
		self.assertEqual(localized(record, "title", "en", fallback=False), "")

	def test_one_text_row_per_language(self):
		doc = frappe.get_doc("Person Web Profile", self.person.name)
		doc.append("translations", {"language": "de", "summary": "Eins"})
		doc.append("translations", {"language": "de", "summary": "Zwei"})
		self.assertRaises(frappe.ValidationError, doc.save)

	# --- person URLs -------------------------------------------------------------------------------

	def test_person_route_is_a_neutral_code(self):
		self.assertRegex(self.person.route, r"^p-[a-z2-9]{5}$")
		self.assertNotIn("testa", self.person.route)

	def test_person_route_with_a_name_is_refused(self):
		for route in ("testa-w", "webprofil"):
			doc = frappe.get_doc("Person Web Profile", self.person.name)
			doc.route = route
			self.assertRaises(frappe.ValidationError, doc.save)

	# --- Frappe / ERPNext experience (#1527) -------------------------------------------------------

	def test_experience_years_come_from_the_start_year(self):
		doc = frappe.get_doc("Person Web Profile", self.person.name)
		doc.frappe_experience_since = getdate().year - 5
		doc.save(ignore_permissions=True)
		item = _person_item(doc.name)
		self.assertEqual(item.numbers["experience"], 5)
		# Two year chips, each saying what it counts.
		self.assertIn("5 years Frappe/ERPNext", item.chips)
		self.assertIn("3 years at phamos", item.chips)

	def test_alumni_experience_counts_up_to_the_leaving_date(self):
		frappe.db.set_value("Person Web Profile", self.person.name, {
			"status": "Left", "relieving_date": add_years(nowdate(), -2), "frappe_experience_since": getdate().year - 6})
		self.assertEqual(_person_item(self.person.name).numbers["experience"], 4)

	def test_experience_since_must_be_a_plausible_year(self):
		for year in (1999, getdate().year + 1):
			doc = frappe.get_doc("Person Web Profile", self.person.name)
			doc.frappe_experience_since = year
			self.assertRaises(frappe.ValidationError, doc.save)

	def test_year_facts_on_the_detail_page_read_the_same_way(self):
		doc = frappe.get_doc("Person Web Profile", self.person.name)
		doc.frappe_experience_since = getdate().year - 5
		doc.save(ignore_permissions=True)
		facts = {f["label"]: f["value"] for f in build_profile(_person_item(doc.name), "en")["facts"]}
		joined = getdate(add_years(nowdate(), -3)).year
		self.assertEqual(facts["Time at phamos"], f"3 years (since {joined})")
		self.assertEqual(facts["Experience with Frappe / ERPNext"], f"5 years (since {getdate().year - 5})")

	def test_durations_follow_the_page_language(self):
		from phamos.web_profile.sections import _duration

		self.assertEqual(_duration("3–6 weeks"), "3–6 weeks")
		self.assertEqual(_duration("3-6 Weeks"), "3–6 weeks")
		self.assertEqual(_duration("about a month"), "about a month")  # free text stays as written
		frappe.local.lang = "de"
		self.assertEqual(_duration("3–6 weeks"), "3–6 Wochen")

	# --- anonymous people --------------------------------------------------------------------------

	def _make_anonymous(self):
		doc = frappe.get_doc("Person Web Profile", self.person.name)
		doc.publish_as = "Anonymous"
		doc.save(ignore_permissions=True)
		return doc

	def test_anonymous_person_hides_name_and_cannot_be_contacted(self):
		doc = self._make_anonymous()
		item = _person_item(doc.name)
		self.assertTrue(item.masked)
		self.assertNotIn("Testa", item.title)
		self.assertIsNone(item.image)
		self.assertFalse(item.data["contactable"])

		profile = build_profile(item, "en")
		self.assertIsNone(profile["cta"])
		self.assertTrue(all(not card["contact"] for card in profile["key_people"]))
		self.assertIsNone(profile["schema"])

	def test_anonymous_people_are_described_by_who_they_are(self):
		# Only alumni are former colleagues: a current team member and a customer contact are not.
		self._make_anonymous()
		item = _person_item(self.person.name)
		self.assertEqual(item.title, "Team member")
		profile = build_profile(item, "en")
		self.assertTrue(profile["overview"].startswith("A team member"))
		self.assertTrue(profile["anonymous_note"].startswith("This team member"))

		doc = frappe.get_doc("Person Web Profile", self.external.name)
		doc.publish_as = "Anonymous"
		doc.save(ignore_permissions=True)
		item = _person_item(doc.name)
		self.assertEqual(item.title, "Former customer")
		profile = build_profile(item, "en")
		self.assertTrue(profile["overview"].startswith("A former customer"))
		self.assertTrue(profile["anonymous_note"].startswith("This former customer"))
		self.assertNotIn("colleague", profile["overview"] + profile["anonymous_note"])

	def test_url_stays_the_same_when_a_person_becomes_anonymous(self):
		route = self.person.route
		doc = self._make_anonymous()
		self.assertEqual(doc.route, route)
		_reset_items()
		item = find_item("people", route, "en")
		self.assertTrue(item and item.masked)

	def test_contact_request_to_anonymous_person_is_refused(self):
		doc = self._make_anonymous()
		_reset_items()
		self.assertRaises(frappe.PermissionError, self._submit, doc.route)

	# --- external people and anonymous stakeholders ------------------------------------------------

	def test_anonymous_stakeholder_is_not_named_through_its_people(self):
		item = _person_item(self.external.name)
		self.assertFalse(item.masked)  # the person itself agreed to be named
		self.assertNotEqual(item.data["organization"], CUSTOMER)
		self.assertNotIn(CUSTOMER, item.chips)
		self.assertNotIn(CUSTOMER.lower(), item.search)
		self.assertNotIn(CUSTOMER, item.subtitle)
		stakeholder = frappe.get_doc("Stakeholder Web Profile", self.stakeholder.name)
		self.assertEqual(item.data["organization_url"], f"/en/customers/{stakeholder.route}")

	def test_named_stakeholder_is_shown_with_its_name(self):
		frappe.db.set_value("Stakeholder Web Profile", self.stakeholder.name,
			{"publish_as": "Named", "naming_approved": 1, "naming_approval_date": nowdate()})
		item = _person_item(self.external.name)
		self.assertEqual(item.data["organization"], CUSTOMER)
		self.assertIn(CUSTOMER, item.chips)

	def test_named_stakeholder_needs_approval(self):
		doc = frappe.get_doc("Stakeholder Web Profile", self.stakeholder.name)
		doc.publish_as = "Named"
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_anonymous_stakeholder_text_must_not_name_it(self):
		doc = frappe.get_doc("Stakeholder Web Profile", self.stakeholder.name)
		doc.append("translations", {"language": "de", "summary": "WP Test Kunde führt ERPNext ein."})
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_stakeholder_route_never_names_it(self):
		doc = frappe.get_doc("Stakeholder Web Profile", self.stakeholder.name)
		self.assertTrue(doc.route)
		self.assertNotIn("kunde", doc.route)
		doc.route = "wp-test-kunde-dach"
		self.assertRaises(frappe.ValidationError, doc.save)

	def test_stakeholder_url_stays_the_same_when_named(self):
		route = self.stakeholder.route
		doc = frappe.get_doc("Stakeholder Web Profile", self.stakeholder.name)
		doc.update({"publish_as": "Named", "naming_approved": 1, "naming_approval_date": nowdate()})
		doc.save(ignore_permissions=True)
		self.assertEqual(doc.route, route)

	# --- contact buttons: only named, contactable people ------------------------------------------

	def test_alumni_cannot_be_contacted_even_with_consent(self):
		frappe.db.set_value("Person Web Profile", self.person.name, {
			"status": "Left", "relieving_date": nowdate(), "alumni_consent": 1, "alumni_consent_date": nowdate(),
			"contact_consent": 1, "contact_consent_date": nowdate(), "email_id": "testa@example.com"})
		item = _person_item(self.person.name)
		self.assertFalse(item.masked)  # named alumni with consent
		self.assertFalse(item.data["contactable"])
		profile = build_profile(item, "en")
		self.assertIsNone(profile["cta"])
		self.assertTrue(all(not card["contact"] for card in profile["key_people"]))
		self.assertRaises(frappe.PermissionError, self._submit, self.person.route)

	def test_profile_pages_only_have_person_contact_buttons(self):
		_reset_items()
		item = find_item("customers", self.stakeholder.route, "en")
		profile = build_profile(item, "en")
		self.assertFalse(profile["cta"] and not profile["cta"].get("url"))  # a link at most, never a dialog
		for card in profile["key_people"]:
			if card["contact"]:
				self.assertEqual(card["contact"]["section"], "people")
				self.assertTrue(card["contact"]["label"].startswith("Contact "))

	def test_contact_request_for_a_page_is_refused(self):
		self.assertRaises(frappe.PermissionError, self._submit, self.stakeholder.route, section="customers")

	# --- contact workflow --------------------------------------------------------------------------

	def test_contact_form_uses_the_shared_crm_step(self):
		# phamos/phamos#1724: the contact form and every event order link people the same way.
		from unittest.mock import patch

		from phamos.marketing import crm

		with patch.object(crm, "match_or_create_lead", wraps=crm.match_or_create_lead) as match:
			self._submit(self.person.route)
		match.assert_called_once()
		lead = frappe.db.get_value("Lead", {"email_id": "visitor@example.com"}, ["lead_owner", attribution.source_field()], as_dict=True)
		self.assertEqual((lead.lead_owner or "Guest", lead[attribution.source_field()]), ("Guest", "Website"))

	def test_contact_request_needs_consent(self):
		self.assertRaises(frappe.ValidationError, self._submit, self.person.route, privacy_consent=0)

	def test_contact_request_to_phamos_person_creates_opportunity(self):
		result = self._submit(self.person.route)
		self.assertEqual(result["flow"], "opportunity")
		opportunity = frappe.get_all("Opportunity", filters={"contact_email": "visitor@example.com"},
			fields=["name", "title"], order_by="creation desc", limit=1)
		self.assertTrue(opportunity)
		self.assertTrue(frappe.db.exists("Communication",
			{"reference_doctype": "Opportunity", "reference_name": opportunity[0].name}))

	def _submit_as_guest_to_person_with_user(self, roles=()):
		user = frappe.get_doc({"doctype": "User", "email": "testa.webprofil@example.com", "first_name": "Testa",
			"send_welcome_email": 0, "roles": [{"role": role} for role in roles]}).insert(ignore_permissions=True).name
		frappe.db.set_value("Employee", self.employee, "user_id", user)
		_reset_items()
		frappe.clear_messages()  # from creating the user
		frappe.set_user("Guest")
		try:
			result = self._submit(self.person.route)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(result["flow"], "opportunity")
		opportunity = frappe.get_last_doc("Opportunity", {"contact_email": "visitor@example.com"})
		todos = frappe.get_all("ToDo", filters={"reference_type": "Opportunity", "reference_name": opportunity.name,
			"status": "Open"}, pluck="allocated_to")
		return user, opportunity, todos

	def test_contact_request_assigns_the_person(self):
		# phamos/phamos#2521: the request comes from a Guest.
		user, opportunity, todos = self._submit_as_guest_to_person_with_user(roles=["Sales User"])
		self.assertEqual(opportunity.opportunity_owner, user)
		self.assertEqual(todos, [user])

	def test_contact_request_assigns_a_person_who_cannot_read_opportunities(self):
		user, opportunity, todos = self._submit_as_guest_to_person_with_user()
		self.assertEqual(todos, [user])
		self.assertTrue(frappe.has_permission("Opportunity", doc=opportunity, user=user))

	def test_contact_request_survives_a_failed_assignment(self):
		from unittest.mock import patch

		with patch("frappe.desk.form.assign_to.notify_assignment", side_effect=RuntimeError("test")):
			_user, opportunity, todos = self._submit_as_guest_to_person_with_user()
		self.assertTrue(opportunity)
		self.assertEqual(todos, [])  # nothing half done
		self.assertTrue(frappe.db.exists("Error Log", {"reference_name": opportunity.name}))

	def test_failed_assignment_tells_the_visitor_nothing(self):
		# Frappe's error names the account of the person; the visitor must not get to see it.
		from unittest.mock import patch

		original = frappe.get_system_settings
		with patch("frappe.get_system_settings",
				side_effect=lambda key: 1 if key == "disable_document_sharing" else original(key)):
			user, _opportunity, todos = self._submit_as_guest_to_person_with_user()
		self.assertEqual(todos, [])
		self.assertNotIn(user, str(frappe.get_message_log()))

	def test_person_assigned_by_a_rule_is_not_named_to_the_visitor(self):
		# An Assignment Rule assigns first; Frappe then reports the duplicate with the person's account.
		from frappe.cache_manager import clear_doctype_map

		self.addCleanup(clear_doctype_map, "Assignment Rule", "Opportunity")  # cached outside the rollback
		frappe.get_doc({"doctype": "Assignment Rule", "name": "Test Website Opportunity Rule",
			"document_type": "Opportunity", "priority": 0, "description": "An Opportunity for you!",
			"rule": "Based on Field", "field": "opportunity_owner", "assign_condition": "opportunity_owner",
			"assignment_days": [{"day": d} for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
				"Saturday", "Sunday")]}).insert(ignore_permissions=True)
		user, opportunity, todos = self._submit_as_guest_to_person_with_user(roles=["Sales User"])
		self.assertEqual(todos, [user])
		self.assertEqual(frappe.db.get_value("ToDo", {"reference_name": opportunity.name}, "assignment_rule"),
			"Test Website Opportunity Rule")
		self.assertNotIn(user, str(frappe.get_message_log()))

	def test_honeypot_is_ignored_silently(self):
		before = frappe.db.count("Opportunity")
		self.assertEqual(self._submit(self.person.route, website="http://spam.example")["ok"], True)
		self.assertEqual(frappe.db.count("Opportunity"), before)

	# --- implementations ---------------------------------------------------------------------------

	def test_named_implementation_shows_the_customer_name_not_its_id(self):
		# phamos/phamos#1825: the Customer link holds the internal ID ("Knd-00314"); the public page
		# shows the customer's name. Here the ID stays "WP Test Kunde GmbH", the name differs.
		frappe.db.set_value("Customer", CUSTOMER, "customer_name", "WP Druck & Service GmbH")
		implementation = frappe.get_doc({"doctype": "Implementation", "name": "WP-TEST-1825", "customer": CUSTOMER})
		implementation.insert(ignore_permissions=True)
		doc = frappe.get_doc({
			"doctype": "Implementation Web Profile", "implementation": implementation.name, "customer": CUSTOMER,
			"customer_approved": 1, "customer_approval_date": nowdate(), "published": 1,
		}).insert(ignore_permissions=True)

		_reset_items()
		item = find_item("implementations", doc.route, "en")
		self.assertFalse(item.masked)
		self.assertEqual(item.title, "WP Druck & Service GmbH")
		self.assertEqual(item.subtitle, "")  # no title of its own: the name is the title, not repeated
		self.assertIn("wp druck & service gmbh", item.search)

		doc.append("translations", {"language": "en", "title": "A case study"})
		doc.save(ignore_permissions=True)
		_reset_items()
		item = find_item("implementations", doc.route, "en")
		self.assertEqual(item.subtitle, "WP Druck & Service GmbH")
		profile = build_profile(item, "en")
		self.assertIn("WP Druck & Service GmbH", profile["overview"])
		self.assertEqual(profile["schema"]["about"]["name"], "WP Druck & Service GmbH")
		self.assertNotIn(CUSTOMER, item.subtitle + item.search + profile["overview"] + frappe.as_json(profile["schema"]))

		# No customer name to show (it is mandatory, but set by hand here): the case stays anonymous
		# instead of falling back to the ID.
		frappe.db.set_value("Customer", CUSTOMER, "customer_name", "")
		_reset_items()
		item = find_item("implementations", doc.route, "en")
		self.assertTrue(item.masked)
		self.assertNotIn(CUSTOMER, item.title + item.subtitle + item.search)
		self.assertIsNone(item.data["customer"])
