# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Who may call the whitelisted helpers of the receipt review dialog."""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.phamos.doctype.accounting_receipt import data_extract

EMPLOYEE = "ar-extract-employee@example.com"
BUYER = "ar-extract-buyer@example.com"
RECEIPT_READER = "ar-extract-reader@example.com"
TAX_CATEGORY = "AR Extract Test"
ADDRESS = {"address_line1": "Hauptstr. 1", "city": "Tübingen", "country": "Germany"}


def make_user(email, *roles):
	return frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": email.split("@")[0],
			"send_welcome_email": 0,
			"roles": [{"role": role} for role in roles],
		}
	).insert(ignore_permissions=True)


class TestExtractPermissions(FrappeTestCase):
	def setUp(self):
		self.addCleanup(frappe.db.rollback)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.set_user("Administrator")
		# create_address_for_supplier commits, which would keep the test records
		commit = patch.object(frappe.db, "commit")
		commit.start()
		self.addCleanup(commit.stop)

		make_user(EMPLOYEE, "Employee")
		make_user(BUYER, "Purchase Master Manager")
		make_user(RECEIPT_READER, "System Manager")
		# a site without the setup wizard has no template to render addresses with
		if not frappe.db.exists("Address Template", {"is_default": 1}):
			frappe.get_doc({"doctype": "Address Template", "country": "Germany", "is_default": 1}).insert()
		frappe.get_doc({"doctype": "Tax Category", "title": TAX_CATEGORY}).insert()
		self.supplier = (
			frappe.get_doc(
				{"doctype": "Supplier", "supplier_name": "AR Extract Existing", "tax_category": TAX_CATEGORY}
			)
			.insert()
			.name
		)

	def _addresses(self):
		return frappe.get_all(
			"Dynamic Link",
			{"link_doctype": "Supplier", "link_name": self.supplier, "parenttype": "Address"},
			pluck="parent",
		)

	def test_creating_a_supplier_needs_supplier_create(self):
		frappe.set_user(EMPLOYEE)
		with self.assertRaises(frappe.PermissionError):
			data_extract.create_supplier_with_address("AR Extract New", ADDRESS, TAX_CATEGORY)
		self.assertFalse(frappe.db.exists("Supplier", {"supplier_name": "AR Extract New"}))

	def test_a_buyer_creates_a_supplier_with_its_address(self):
		frappe.set_user(BUYER)
		name = data_extract.create_supplier_with_address("AR Extract New", ADDRESS, TAX_CATEGORY)
		supplier = frappe.get_doc("Supplier", name)
		self.assertEqual(supplier.supplier_name, "AR Extract New")
		self.assertEqual(frappe.db.get_value("Address", supplier.supplier_primary_address, "city"), "Tübingen")

	def test_creating_an_address_needs_address_create(self):
		# role "All" may create addresses, so no ordinary user lacks the right on a standard site
		def without_address_create(doctype, ptype="read", *args, throw=False, **kwargs):
			if (doctype, ptype) == ("Address", "create"):
				if throw:
					raise frappe.PermissionError
				return False
			return True

		frappe.set_user(BUYER)
		with (
			patch.object(frappe, "has_permission", side_effect=without_address_create),
			self.assertRaises(frappe.PermissionError),
		):
			data_extract.create_address_for_supplier(self.supplier, ADDRESS)
		self.assertEqual(self._addresses(), [])

	def test_an_address_needs_write_on_the_supplier(self):
		# the new address becomes the supplier's primary address
		frappe.set_user(EMPLOYEE)
		self.assertTrue(frappe.has_permission("Address", "create"))
		with self.assertRaises(frappe.PermissionError):
			data_extract.create_address_for_supplier(self.supplier, ADDRESS)
		self.assertEqual(self._addresses(), [])

	def test_user_permissions_on_the_supplier_count(self):
		other = frappe.copy_doc(frappe.get_doc("Supplier", self.supplier))
		other.supplier_name = "AR Extract Other"
		other.insert()
		frappe.get_doc(
			{"doctype": "User Permission", "user": BUYER, "allow": "Supplier", "for_value": other.name}
		).insert()
		frappe.set_user(BUYER)
		with self.assertRaises(frappe.PermissionError):
			data_extract.create_address_for_supplier(self.supplier, ADDRESS)
		self.assertTrue(data_extract.create_address_for_supplier(other.name, ADDRESS))

	def test_a_buyer_adds_an_address_to_a_supplier(self):
		frappe.set_user(BUYER)
		name = data_extract.create_address_for_supplier(self.supplier, ADDRESS)
		self.assertEqual(self._addresses(), [name])
		self.assertEqual(frappe.db.get_value("Supplier", self.supplier, "supplier_primary_address"), name)

	def test_resolving_links_needs_receipt_read(self):
		links = [{"fieldname": "supplier", "doctype": "Supplier", "value": "AR Extract Existing"}]
		frappe.set_user(EMPLOYEE)
		with self.assertRaises(frappe.PermissionError):
			data_extract.resolve_link_values(links)
		frappe.set_user(RECEIPT_READER)
		self.assertEqual(data_extract.resolve_link_values(links), {"supplier": self.supplier})

	def test_only_link_fields_of_the_receipt_are_resolved(self):
		frappe.set_user(RECEIPT_READER)
		links = [{"fieldname": "supplier", "doctype": "User", "value": EMPLOYEE}]
		self.assertEqual(data_extract.resolve_link_values(links), {})
