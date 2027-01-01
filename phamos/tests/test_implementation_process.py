"""Implementation Process and Implementation Customer Process (phamos/phamos#2268).

bench --site <site> run-tests --app phamos --module phamos.tests.test_implementation_process
"""

import frappe
from phamos.tests.compat import FrappeTestCase

PREFIX = "_Test Proc "
NOBODY = "implementation-process-nobody@example.com"


def _entry(doctype_name):
	name = PREFIX + doctype_name
	if not frappe.db.exists("Implementation Doctype", name):
		frappe.get_doc({"doctype": "Implementation Doctype", "doctype_name": name, "kind": "Standard DocType"}).insert(
			ignore_permissions=True)
	return name


class TestImplementationProcess(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("implementation_process")
		self.account, self.template, self.invoice = (_entry("Account"), _entry("Item Tax Template"),
			_entry("Sales Invoice"))
		self.implementation = PREFIX + "Impl"
		if not frappe.db.exists("Implementation", self.implementation):
			frappe.get_doc({"doctype": "Implementation", "name": self.implementation, "customer": "_Test Customer",
				"status": "Open"}).db_insert()
		self.path = frappe.get_doc({"doctype": "Implementation Process", "title": PREFIX + "Tax setup, domestic",
			"steps": [{"implementation_doctype": e, "note": note} for e, note in ((self.account, "type Tax"),
				(self.template, None), (self.invoice, None))]}).insert()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="implementation_process")

	def customer_process(self, **values):
		return frappe.get_doc({"doctype": "Implementation Customer Process", "title": PREFIX + "Taxes",
			"implementation": self.implementation, **values}).insert()

	def test_a_path_is_named_by_its_unique_title(self):
		self.assertEqual(self.path.name, PREFIX + "Tax setup, domestic")
		self.assertEqual([s.doctype_name for s in self.path.steps], [self.account, self.template, self.invoice],
			"the library entry's doctype name is fetched")
		self.assertRaises(frappe.DuplicateEntryError, frappe.get_doc({"doctype": "Implementation Process",
			"title": PREFIX + "Tax setup, domestic"}).insert)

	def test_a_step_needs_a_library_entry(self):
		path = frappe.get_doc({"doctype": "Implementation Process", "title": PREFIX + "Empty step",
			"steps": [{"implementation_doctype": None}]})
		self.assertRaises(frappe.MandatoryError, path.insert)

	def test_choosing_a_path_copies_its_steps_in_order(self):
		process = self.customer_process(implementation_process=self.path.name)
		self.assertEqual([s.implementation_doctype for s in process.steps], [self.account, self.template, self.invoice])
		self.assertEqual([s.note for s in process.steps], ["type Tax", None, None], "notes are copied too")

	def test_choosing_a_path_later_also_copies(self):
		process = self.customer_process()
		process.implementation_process = self.path.name
		process.save()
		self.assertEqual(len(process.steps), 3)

	def test_existing_steps_are_never_replaced(self):
		process = self.customer_process(implementation_process=self.path.name)
		process.remove(process.steps[1])
		process.save()
		self.assertEqual([s.implementation_doctype for s in process.steps], [self.account, self.invoice],
			"an edited copy stays as edited")
		own = self.customer_process(title=PREFIX + "Own", steps=[{"implementation_doctype": self.invoice}],
			implementation_process=self.path.name)
		self.assertEqual([s.implementation_doctype for s in own.steps], [self.invoice])

	def test_the_copy_is_not_synced_with_the_path(self):
		process = self.customer_process(implementation_process=self.path.name)
		self.path.append("steps", {"implementation_doctype": _entry("Tax Rule")})
		self.path.save()
		process.reload()
		process.save()
		self.assertEqual(len(process.steps), 3)

	def test_only_system_managers_see_them(self):
		process = self.customer_process(implementation_process=self.path.name)
		if not frappe.db.exists("User", NOBODY):
			frappe.get_doc({"doctype": "User", "email": NOBODY, "first_name": "Nobody", "send_welcome_email": 0,
				"roles": [{"role": "Sales User"}, {"role": "phamos Implementation"}]}).insert(ignore_permissions=True)
		frappe.set_user(NOBODY)
		self.assertFalse(frappe.has_permission("Implementation Process", "read", doc=self.path.name))
		self.assertFalse(frappe.has_permission("Implementation Customer Process", "read", doc=process.name))
