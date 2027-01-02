"""Configurator staff mode (phamos/phamos#2248).

bench --site <site> run-tests --app phamos --module phamos.tests.test_configurator_staff
"""

import json

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.configurator import revisions, staff

PREFIX = "_Test Cfg Staff "
PM = "configurator-staff-pm@example.com"
SALES = "configurator-staff-sales@example.com"
NOBODY = "configurator-staff-nobody@example.com"


def _user(email, roles):
	if not frappe.db.exists("User", email):
		frappe.get_doc({"doctype": "User", "email": email, "first_name": "Staff", "send_welcome_email": 0,
			"roles": [{"role": role} for role in roles]}).insert(ignore_permissions=True)
	return email


def _module(name, offered=1):
	name = PREFIX + name
	if not frappe.db.exists("Implementation Module", name):
		frappe.get_doc({"doctype": "Implementation Module", "name": name, "module_name": name,
			"offered_in_configurator": offered}).db_insert()
	return name


def _implementation(name, rows):
	"""An Implementation written directly with Implementation Items (module, target_level, target_date)."""
	name = PREFIX + name
	frappe.get_doc({"doctype": "Implementation", "name": name, "customer": "_Test Customer", "status": "Open",
		"start_date": "2027-01-04"}).db_insert()
	for idx, (module, level, target) in enumerate(rows, 1):
		frappe.get_doc({"doctype": "Implementation Item", "name": frappe.generate_hash(length=10), "parent": name,
			"parenttype": "Implementation", "parentfield": "modules", "idx": idx, "module": module,
			"target_level": level, "target_date": target}).db_insert()
	return name


def _payload(modules, **answers):
	return json.dumps({"schema": 1, "answers": {
		"main_interest": "ERPNext",
		"modules": [{"module": m, "target_level": level} for m, level in modules],
		"answers": {"schema": 1, "wish": "Fewer spreadsheets"},
		**answers,
	}})


class TestConfiguratorStaff(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("configurator_staff")
		self.offered = _module("Offered")
		self.internal = _module("Internal only", offered=0)
		self.implementation = _implementation("Impl", [(self.offered, 0, "2027-03-31"), (self.internal, 5, None),
			(None, 3, None)])
		self.lead = frappe.get_doc({"doctype": "Lead", "lead_name": PREFIX + "Lead", "company_name": PREFIX + "GmbH",
			"email_id": "configurator-staff-lead@example.com"}).insert(ignore_permissions=True).name
		_user(PM, ["phamos Implementation"])
		_user(SALES, ["Sales User"])
		_user(NOBODY, ["Website Manager"])

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="configurator_staff")

	# --- who may ---------------------------------------------------------------------------------------

	def test_guest_and_users_without_the_roles_are_refused(self):
		for user in ("Guest", NOBODY):
			frappe.set_user(user)
			with self.subTest(user=user):
				self.assertRaises(frappe.PermissionError, staff.get_for_record, "Implementation", self.implementation)
				self.assertRaises(frappe.PermissionError, staff.save_for_record, "Implementation", self.implementation,
					_payload([(self.offered, 4)]))

	def test_without_read_permission_on_the_record_is_refused(self):
		frappe.set_user(SALES)  # Sales User reads Leads, not Implementations
		self.assertRaises(frappe.PermissionError, staff.get_for_record, "Implementation", self.implementation)
		frappe.set_user(PM)  # phamos Implementation reads Implementations, not Leads
		self.assertRaises(frappe.PermissionError, staff.save_for_record, "Lead", self.lead, _payload([]))

	def test_only_the_three_record_types(self):
		frappe.set_user(PM)
		self.assertRaises(frappe.ValidationError, staff.get_for_record, "Customer", "_Test Customer")

	# --- prefill ---------------------------------------------------------------------------------------

	def test_prefill_from_the_implementation(self):
		frappe.set_user(PM)
		result = staff.get_for_record("Implementation", self.implementation)
		self.assertEqual(result["source"], "implementation")
		self.assertIsNone(result["configuration"])
		modules = {row["module"]: row for row in result["answers"]["modules"]}
		self.assertEqual(set(modules), {self.offered, self.internal}, "rows without a module are left out")
		self.assertEqual(modules[self.offered]["target_level"], 4, "empty level becomes 4")
		self.assertEqual(modules[self.offered]["go_live_date"], "2027-03-31", "target date becomes the go-live date")
		self.assertEqual(modules[self.internal]["target_level"], 5)
		self.assertEqual(result["answers"]["start_date"], "2027-01-04")

	def test_staff_mode_edits_the_visitors_configuration(self):
		"""One configuration per record (#2269): no second Staff one; revision 1 keeps what the visitor sent."""
		opportunity = frappe.get_doc({"doctype": "Opportunity", "opportunity_from": "Lead",
			"party_name": self.lead}).insert(ignore_permissions=True).name
		visitor = frappe.get_doc({"doctype": "Implementation Configuration", "origin": "Visitor", "status": "Sent",
			"lead": self.lead, "opportunity": opportunity, "main_interest": "Frappe", "company_name": "Visitor AG",
			"modules": [{"module": self.offered, "target_level": 2}]}).insert(ignore_permissions=True)
		frappe.set_user(SALES)
		for doctype, name in (("Lead", self.lead), ("Opportunity", opportunity)):
			result = staff.get_for_record(doctype, name)
			self.assertEqual((result["source"], result["configuration"]), ("visitor", visitor.name), doctype)
		self.assertEqual(result["answers"]["main_interest"], "Frappe")

		saved = staff.save_for_record("Opportunity", opportunity, _payload([(self.offered, 5)]))
		self.assertEqual((saved["configuration"], saved["source"]), (visitor.name, "visitor"))
		frappe.set_user("Administrator")
		visitor.reload()
		self.assertEqual((visitor.origin, visitor.status, visitor.company_name, visitor.modules[0].target_level),
			("Visitor", "Sent", "Visitor AG", 5))
		self.assertEqual(frappe.db.count("Implementation Configuration", {"lead": self.lead}), 1)

	def test_an_implementation_gets_its_own_staff_configuration(self):
		frappe.set_user(PM)
		saved = staff.save_for_record("Implementation", self.implementation, _payload([(self.offered, 4)]))
		self.assertEqual(saved["source"], "staff")
		self.assertEqual(frappe.db.get_value("Implementation Configuration", saved["configuration"], "origin"), "Staff")

	# --- save ------------------------------------------------------------------------------------------

	def test_saving_twice_updates_the_same_draft_configuration(self):
		frappe.set_user(PM)
		first = staff.save_for_record("Implementation", self.implementation,
			_payload([(self.offered, 4), (self.internal, 5)]))
		second = staff.save_for_record("Implementation", self.implementation, _payload([(self.offered, 6)]))
		self.assertEqual(first["configuration"], second["configuration"])
		doc = frappe.get_doc("Implementation Configuration", second["configuration"])
		self.assertEqual((doc.origin, doc.status, doc.implementation), ("Staff", "Draft", self.implementation))
		self.assertEqual([(r.module, r.target_level) for r in doc.modules], [(self.offered, 6)])

		loaded = staff.get_for_record("Implementation", self.implementation)
		self.assertEqual((loaded["source"], loaded["configuration"]), ("staff", doc.name))
		self.assertEqual(loaded["answers"]["answers"]["wish"], "Fewer spreadsheets")

	def test_number_of_users_is_saved_loaded_and_kept_in_a_revision(self):
		frappe.set_user(PM)
		name = staff.save_for_record("Implementation", self.implementation, _payload([], number_of_users=12))["configuration"]
		self.assertEqual(staff.get_for_record("Implementation", self.implementation)["answers"]["number_of_users"], 12)
		doc = frappe.get_doc("Implementation Configuration", name)
		revision = revisions.make_revision(doc, "Saved by hand")
		staff.save_for_record("Implementation", self.implementation, _payload([], number_of_users=0))
		self.assertIsNone(staff.get_for_record("Implementation", self.implementation)["answers"]["number_of_users"])
		doc.reload()
		self.assertEqual(revisions.as_configuration(doc, revision).number_of_users, 12)

	def test_staff_may_keep_modules_not_offered_to_visitors(self):
		frappe.set_user(PM)
		saved = staff.save_for_record("Implementation", self.implementation, _payload([(self.internal, 3)]))
		doc = frappe.get_doc("Implementation Configuration", saved["configuration"])
		self.assertEqual([r.module for r in doc.modules], [self.internal])

	def test_status_stays_draft_even_after_a_change_in_desk(self):
		frappe.set_user(PM)
		name = staff.save_for_record("Implementation", self.implementation, _payload([]))["configuration"]
		frappe.set_user("Administrator")
		frappe.db.set_value("Implementation Configuration", name, "status", "In Review")
		frappe.set_user(PM)
		staff.save_for_record("Implementation", self.implementation, _payload([]))
		self.assertEqual(frappe.db.get_value("Implementation Configuration", name, "status"), "Draft")

	def test_no_lead_no_mail_no_consent(self):
		leads = frappe.db.count("Lead")
		mails = frappe.db.count("Email Queue")
		consent = frappe.db.get_value("Lead", self.lead, "phamos_contact_consent") if frappe.db.has_column(
			"Lead", "phamos_contact_consent") else None
		frappe.set_user(SALES)
		saved = staff.save_for_record("Lead", self.lead, _payload([(self.offered, 4)]))
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.count("Lead"), leads)
		self.assertEqual(frappe.db.count("Email Queue"), mails)
		if consent is not None:
			self.assertEqual(frappe.db.get_value("Lead", self.lead, "phamos_contact_consent"), consent)
		doc = frappe.get_doc("Implementation Configuration", saved["configuration"])
		self.assertEqual((doc.origin, doc.status, doc.lead, doc.company_name), ("Staff", "Draft", self.lead,
			PREFIX + "GmbH"))

	def test_opportunity_of_a_lead_links_both(self):
		opportunity = frappe.get_doc({"doctype": "Opportunity", "opportunity_from": "Lead",
			"party_name": self.lead}).insert(ignore_permissions=True).name
		frappe.set_user(SALES)
		saved = staff.save_for_record("Opportunity", opportunity, _payload([]))
		doc = frappe.get_doc("Implementation Configuration", saved["configuration"])
		self.assertEqual((doc.opportunity, doc.lead), (opportunity, self.lead))

	# --- review findings !1427 ----------------------------------------------------------------------------

	def test_budget_range_survives_reload_and_a_second_save(self):
		frappe.set_user(PM)
		staff.save_for_record("Implementation", self.implementation, _payload([], budget_range="25–50k"))
		loaded = staff.get_for_record("Implementation", self.implementation)
		self.assertEqual(loaded["answers"]["budget_range"], "25–50k")
		saved = staff.save_for_record("Implementation", self.implementation,
			json.dumps({"schema": 1, "answers": loaded["answers"]}))
		self.assertEqual(frappe.db.get_value("Implementation Configuration", saved["configuration"], "budget_range"),
			"25–50k")

	def test_lead_and_its_opportunity_each_have_their_own(self):
		opportunity = frappe.get_doc({"doctype": "Opportunity", "opportunity_from": "Lead",
			"party_name": self.lead}).insert(ignore_permissions=True).name
		frappe.set_user(SALES)
		of_opportunity = staff.save_for_record("Opportunity", opportunity, _payload([(self.offered, 5)]))["configuration"]
		self.assertEqual(staff.get_for_record("Lead", self.lead)["source"], "empty", "the Opportunity's is not the Lead's")
		of_lead = staff.save_for_record("Lead", self.lead, _payload([(self.offered, 2)]))["configuration"]
		self.assertNotEqual(of_lead, of_opportunity)
		levels = frappe.get_all("Configuration Module", filters={"parent": of_opportunity}, pluck="target_level")
		self.assertEqual(levels, [5], "saving the Lead did not touch the Opportunity's configuration")
		self.assertEqual(staff.get_for_record("Lead", self.lead)["configuration"], of_lead)


	def test_staff_keep_a_hosting_item_no_longer_offered(self):
		code = PREFIX + "Old Hosting"
		if not frappe.db.exists("Item", code):
			frappe.get_doc({"doctype": "Item", "item_code": code, "item_group": "All Item Groups", "stock_uom": "Nos",
				"is_stock_item": 0, "disabled": 1}).insert(ignore_permissions=True)
		frappe.db.set_single_value("Configurator Settings", "hosting_item_group", None)
		frappe.set_user(PM)
		saved = staff.save_for_record("Implementation", self.implementation, _payload([], hosting=code))
		self.assertEqual(frappe.db.get_value("Implementation Configuration", saved["configuration"], "hosting"), code)
