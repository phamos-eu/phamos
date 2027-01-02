# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The Supplier field on Employee, its patch and the Supplier's connections (phamos/phamos#2296).

Run with
    bench --site <site> run-tests --module phamos.tests.test_employee_supplier
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.desk.notifications import get_open_count
from phamos.tests.compat import FrappeTestCase
from frappe.translate import get_translations_from_csv
from frappe.utils import add_years, nowdate

from phamos.patches.v1_0 import add_employee_supplier
from phamos.setup.employee_supplier import ensure_employee_supplier_field
from phamos.tests.marketing_fixtures import ensure_company


SECTION = "custom_implementation_specific"
OLD_FIELD = "custom_test_old_supplier"


def make_supplier(name):
	if not frappe.db.exists("Supplier Group", "_Test Subcontractors"):
		frappe.get_doc({"doctype": "Supplier Group", "supplier_group_name": "_Test Subcontractors"}).insert()
	return (
		frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": name, "supplier_group": "_Test Subcontractors"}
		)
		.insert()
		.name
	)


def make_employee(first_name, **values):
	if not frappe.db.exists("Gender", "_Test Gender"):
		frappe.get_doc({"doctype": "Gender", "gender": "_Test Gender"}).insert()
	return frappe.get_doc(
		{
			"doctype": "Employee",
			"first_name": first_name,
			"company": ensure_company(),
			"gender": "_Test Gender",
			"date_of_birth": "1990-01-01",
			"date_of_joining": add_years(nowdate(), -2),
			"status": "Active",
			**values,
		}
	).insert()


class TestEmployeeSupplier(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_employee_supplier_field()  # a site that was installed but never migrated lacks it

	def test_field_sits_in_the_first_section(self):
		ensure_employee_supplier_field()  # every migrate runs it again
		meta = frappe.get_meta("Employee", cached=False)

		fields = [df.fieldname for df in meta.fields]
		start = fields.index("basic_details_tab")
		self.assertEqual(fields[start + 1 : start + 3], [SECTION, "custom_supplier"])
		self.assertEqual(meta.fields[start + 3].fieldtype, "Section Break")  # nothing standard swallowed
		self.assertFalse(meta.get_field(SECTION).collapsible)

		field = meta.get_field("custom_supplier")
		self.assertEqual((field.fieldtype, field.options), ("Link", "Supplier"))
		self.assertFalse(field.unique)

	def test_created_on_every_migrate_and_by_the_patch(self):
		self.assertIn(
			"phamos.setup.employee_supplier.ensure_employee_supplier_field",
			frappe.get_hooks("after_migrate", app_name="phamos"),
		)
		with open(frappe.get_app_path("phamos", "patches.txt")) as patches:
			self.assertIn("phamos.patches.v1_0.add_employee_supplier", patches.read())

	def test_supplier_connections_list_every_linked_employee(self):
		supplier = make_supplier("_Test Subcontractor Firm")
		employees = {make_employee(name, custom_supplier=supplier).name for name in ("Subo", "Suba")}
		make_employee("Unlinked")

		data = frappe.get_meta("Supplier", cached=False).get_dashboard_data()
		groups = [group for group in data.transactions if "Employee" in group["items"]]
		self.assertEqual(len(groups), 1)
		# ERPNext's own connections stay.
		self.assertIn("Purchase Invoice", [item for group in data.transactions for item in group["items"]])
		self.assertEqual(data.non_standard_fieldnames["Payment Entry"], "party")

		# The form opens the list with this field as filter.
		filters = {data.non_standard_fieldnames["Employee"]: supplier}
		self.assertEqual(set(frappe.get_all("Employee", filters=filters, pluck="name")), employees)
		counts = get_open_count("Supplier", supplier, ["Employee"])["count"]["external_links_found"]
		self.assertEqual([(row["doctype"], row["count"]) for row in counts], [("Employee", 2)])

	def test_german_description(self):
		description = frappe.get_meta("Employee").get_field("custom_supplier").description
		german = get_translations_from_csv("de", "phamos")
		self.assertEqual(
			german.get(description),
			"Lieferant, über den diese Person abrechnet (Freelancer, Subunternehmer)",
		)


class TestAddEmployeeSupplierPatch(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_employee_supplier_field()
		# Adding a column commits, so the field is made before the records and removed by hand.
		create_custom_fields(
			{
				"Employee": [
					{
						"fieldname": OLD_FIELD,
						"label": "Old Supplier",
						"fieldtype": "Link",
						"options": "Supplier",
						"insert_after": "employee_name",
					}
				]
			}
		)
		cls.addClassCleanup(cls.remove_old_field)

	@staticmethod
	def remove_old_field():
		frappe.db.rollback()
		frappe.delete_doc("Custom Field", f"Employee-{OLD_FIELD}", force=True)
		frappe.db.sql_ddl(f"alter table `tabEmployee` drop column if exists `{OLD_FIELD}`")
		frappe.clear_cache(doctype="Employee")

	def test_copies_hand_made_links_into_empty_fields_only(self):
		old, new = make_supplier("_Test Old Firm"), make_supplier("_Test New Firm")
		to_fill = make_employee("Fill", **{OLD_FIELD: old})
		filled = make_employee("Filled", custom_supplier=new, **{OLD_FIELD: old})
		without = make_employee("Without")
		dangling = make_employee("Dangling")
		dangling.db_set(OLD_FIELD, "_Test Deleted Firm", update_modified=False)

		for _run in range(2):  # safe to run again
			add_employee_supplier.execute()
			self.assertEqual(to_fill.reload().custom_supplier, old)
			self.assertEqual(filled.reload().custom_supplier, new)
			self.assertFalse(without.reload().custom_supplier)
			self.assertFalse(dangling.reload().custom_supplier)

		# The old field and its values stay.
		self.assertEqual(to_fill.get(OLD_FIELD), old)
		self.assertTrue(frappe.db.exists("Custom Field", f"Employee-{OLD_FIELD}"))
