"""Revisions of an Implementation Configuration (phamos/phamos#2269).

bench --site <site> run-tests --app phamos --module phamos.tests.test_configuration_revisions
"""

import json

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.configurator import revisions, staff
from phamos.configurator.tokens import make_token
from phamos.www import configurator_summary

PREFIX = "_Test Cfg Rev "
SALES = "configurator-rev-sales@example.com"
REVISION = "Implementation Configuration Revision"


def _module(name):
	name = PREFIX + name
	if not frappe.db.exists("Implementation Module", name):
		frappe.get_doc({"doctype": "Implementation Module", "name": name, "module_name": name,
			"offered_in_configurator": 1}).db_insert()
	return name


def _payload(modules, **answers):
	return json.dumps({"schema": 1, "answers": {
		"main_interest": "ERPNext",
		"modules": [{"module": m, "target_level": level} for m, level in modules],
		"answers": {"schema": 1, "wish": "Refined by staff"},
		**answers,
	}})


class TestConfigurationRevisions(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("configuration_revisions")
		self.selling = _module("Selling")
		self.stock = _module("Stock")
		if not frappe.db.exists("User", SALES):
			frappe.get_doc({"doctype": "User", "email": SALES, "first_name": "Rev", "send_welcome_email": 0,
				"roles": [{"role": "Sales User"}]}).insert(ignore_permissions=True)
		self.lead = frappe.get_doc({"doctype": "Lead", "lead_name": PREFIX + "Lead", "company_name": PREFIX + "GmbH",
			"email_id": "configurator-rev-lead@example.com"}).insert(ignore_permissions=True).name

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.local.form_dict = frappe._dict()
		frappe.db.rollback(save_point="configuration_revisions")

	def sent(self):
		"""A configuration as the visitor sent it."""
		return frappe.get_doc({"doctype": "Implementation Configuration", "origin": "Visitor", "status": "Sent",
			"lead": self.lead, "contact_name": "Ada Visitor", "contact_email": "configurator-rev-lead@example.com",
			"language": "en", "main_interest": "Frappe", "answers": json.dumps({"schema": 1, "wish": "From the visitor"}),
			"modules": [{"module": self.selling, "target_level": 2}]}).insert(ignore_permissions=True)

	def revisions_of(self, name):
		return frappe.get_all(REVISION, filters={"configuration": name},
			fields=["name", "revision_number", "source", "note", "snapshot"], order_by="revision_number asc")

	def summary_html(self, name):
		frappe.set_user("Guest")
		try:
			frappe.local.form_dict = frappe._dict(c=name, t=make_token(name, "summary", 90))
			context = configurator_summary.get_context(frappe._dict())
			return frappe.render_template("phamos/templates/configurator/summary.html", {"s": context.s})
		finally:
			frappe.set_user("Administrator")

	# --- made automatically -----------------------------------------------------------------------------

	def test_sent_makes_revision_1_with_the_visitors_answers(self):
		doc = self.sent()
		[revision] = self.revisions_of(doc.name)
		snapshot = json.loads(revision.snapshot)
		self.assertEqual((revision.revision_number, revision.source), (1, "Sent"))
		self.assertEqual(revision.name, f"{doc.name}-REV-1")
		self.assertEqual(snapshot["main_interest"], "Frappe")
		self.assertEqual([(m["module"], m["target_level"]) for m in snapshot["modules"]], [(self.selling, 2)])
		self.assertEqual(snapshot["answers"]["wish"], "From the visitor")

	def test_quoted_makes_one_revision(self):
		doc = self.sent()
		doc.status = "Quoted"
		doc.save()
		doc.save()  # status unchanged: no further revision
		self.assertEqual([(r.revision_number, r.source) for r in self.revisions_of(doc.name)], [(1, "Sent"), (2, "Quoted")])

	def test_a_draft_makes_none(self):
		doc = frappe.get_doc({"doctype": "Implementation Configuration", "origin": "Staff", "status": "Draft",
			"lead": self.lead}).insert(ignore_permissions=True)
		doc.status = "In Review"
		doc.save()
		self.assertEqual(self.revisions_of(doc.name), [])

	# --- by hand -----------------------------------------------------------------------------------------

	def test_save_revision_keeps_the_note_and_refuses_an_unchanged_state(self):
		doc = self.sent()
		frappe.set_user(SALES)
		unchanged = revisions.save_revision(doc.name, "nothing new")
		self.assertIsNone(unchanged["revision"], "same as revision 1")
		frappe.set_user("Administrator")
		doc.reload()
		doc.append("modules", {"module": self.stock, "target_level": 3})
		doc.save()
		frappe.set_user(SALES)
		saved = revisions.save_revision(doc.name, "  after the call on 3 Dec  ")
		frappe.set_user("Administrator")
		self.assertEqual(saved["revision_number"], 2)
		revision = self.revisions_of(doc.name)[1]
		self.assertEqual((revision.source, revision.note), ("Saved by hand", "after the call on 3 Dec"))
		self.assertEqual(len(json.loads(revision.snapshot)["modules"]), 2)

	def test_save_revision_needs_write_permission(self):
		doc = self.sent()
		frappe.set_user("Guest")
		try:
			self.assertRaises(frappe.PermissionError, revisions.save_revision, doc.name)
		finally:
			frappe.set_user("Administrator")

	# --- immutable ---------------------------------------------------------------------------------------

	def test_a_revision_cannot_be_edited_or_deleted(self):
		doc = self.sent()
		revision = frappe.get_doc(REVISION, self.revisions_of(doc.name)[0].name)
		revision.note = "changed"
		self.assertRaises(frappe.ValidationError, revision.save)
		self.assertRaises(frappe.ValidationError, frappe.delete_doc, REVISION, revision.name)

	def test_revisions_go_with_their_configuration(self):
		doc = self.sent()
		frappe.delete_doc("Implementation Configuration", doc.name)
		self.assertEqual(self.revisions_of(doc.name), [])

	# --- one configuration per record, the visitor's summary stays theirs ------------------------------

	def test_staff_edit_the_visitors_configuration_and_its_summary_stays(self):
		doc = self.sent()
		frappe.set_user(SALES)
		loaded = staff.get_for_record("Lead", self.lead)
		self.assertEqual((loaded["source"], loaded["configuration"]), ("visitor", doc.name))
		saved = staff.save_for_record("Lead", self.lead, _payload([(self.stock, 5)]))
		frappe.set_user("Administrator")
		self.assertEqual((saved["configuration"], saved["source"]), (doc.name, "visitor"), "no second configuration")
		self.assertEqual(frappe.db.count("Implementation Configuration", {"lead": self.lead}), 1)

		doc.reload()
		self.assertEqual([(r.module, r.target_level) for r in doc.modules], [(self.stock, 5)], "the record is refined")
		self.assertEqual((doc.origin, doc.status, doc.contact_email, doc.lead),
			("Visitor", "Sent", "configurator-rev-lead@example.com", self.lead), "contact, status and links stay")
		snapshot = json.loads(self.revisions_of(doc.name)[0].snapshot)
		self.assertEqual([m["module"] for m in snapshot["modules"]], [self.selling], "revision 1 is unchanged")

		html = self.summary_html(doc.name)
		self.assertIn("Selling", html, "the visitor sees what they sent")
		self.assertIn("From the visitor", html)
		self.assertNotIn("Refined by staff", html)
		self.assertNotIn(self.stock, html)

	def test_summary_of_a_configuration_without_revisions_shows_the_record(self):
		doc = self.sent()
		frappe.flags.in_configuration_delete = True
		try:
			frappe.delete_doc(REVISION, self.revisions_of(doc.name)[0].name, force=True)
		finally:
			frappe.flags.in_configuration_delete = False
		self.assertIn("From the visitor", self.summary_html(doc.name))

	def test_a_first_staff_edit_keeps_an_old_configuration_as_sent(self):
		"""Sent before revisions existed: the first staff save keeps the visitor's state as revision 1."""
		doc = self.sent()
		frappe.flags.in_configuration_delete = True
		try:
			frappe.delete_doc(REVISION, self.revisions_of(doc.name)[0].name, force=True)
		finally:
			frappe.flags.in_configuration_delete = False
		frappe.set_user(SALES)
		staff.save_for_record("Lead", self.lead, _payload([(self.stock, 5)]))
		staff.save_for_record("Lead", self.lead, _payload([(self.stock, 6)]))
		frappe.set_user("Administrator")
		[revision] = self.revisions_of(doc.name)
		self.assertEqual(revision.source, "Sent")
		self.assertEqual([m["module"] for m in json.loads(revision.snapshot)["modules"]], [self.selling])
		self.assertIn("From the visitor", self.summary_html(doc.name))

	def test_the_revision_print_format_shows_the_revision(self):
		doc = self.sent()
		doc.reload()
		doc.set("modules", [{"module": self.stock, "target_level": 6}])
		doc.save()
		revision = frappe.get_doc(REVISION, self.revisions_of(doc.name)[0].name)
		html = frappe.get_print(REVISION, revision.name, print_format="Configuration Revision Summary", doc=revision)
		self.assertIn("Selling", html)
		self.assertNotIn(self.stock, html)
