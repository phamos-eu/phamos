from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase


class TestMonthlySalaryInvoiceBeneficiary(FrappeTestCase):
    def _doc(self, supplier_name="Jane Doe", beneficiary_name=None):
        doc = frappe.new_doc("Monthly Salary Invoice")
        doc.supplier_name = supplier_name
        doc.beneficiary_name = beneficiary_name
        return doc

    def test_new_invoice_gets_beneficiary_from_supplier(self):
        doc = self._doc()
        doc.set_beneficiary_from_supplier()
        self.assertEqual(doc.beneficiary_name, "Jane Doe")

    def test_empty_beneficiary_on_saved_invoice_is_filled(self):
        doc = self._doc()
        with patch.object(doc, "is_new", return_value=False), patch.object(
            doc, "has_value_changed", return_value=False
        ):
            doc.set_beneficiary_from_supplier()
        self.assertEqual(doc.beneficiary_name, "Jane Doe")

    def test_manual_beneficiary_kept_when_supplier_unchanged(self):
        doc = self._doc(beneficiary_name="Other Person")
        with patch.object(doc, "is_new", return_value=False), patch.object(
            doc, "has_value_changed", return_value=False
        ):
            doc.set_beneficiary_from_supplier()
        self.assertEqual(doc.beneficiary_name, "Other Person")

    def test_changed_supplier_replaces_beneficiary(self):
        doc = self._doc(beneficiary_name="Old Name")
        with patch.object(doc, "is_new", return_value=False), patch.object(
            doc, "has_value_changed", return_value=True
        ):
            doc.set_beneficiary_from_supplier()
        self.assertEqual(doc.beneficiary_name, "Jane Doe")

    def test_no_supplier_name_leaves_beneficiary_unchanged(self):
        doc = self._doc(supplier_name=None, beneficiary_name="Typed Name")
        doc.set_beneficiary_from_supplier()
        self.assertEqual(doc.beneficiary_name, "Typed Name")
