# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The fields once made in the UI that now belong to the app (phamos/phamos#2523).

Run with
    bench --site <site> run-tests --module phamos.tests.test_carried_fields
"""

import json
from contextlib import contextmanager
from unittest.mock import patch

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.model import table_fields
from phamos.tests.compat import FrappeTestCase

from phamos.setup import carried_fields
from phamos.setup.carried_fields import MODULE, ensure_carried_fields, get_carried_fields


def record(doctype, fieldname):
	rows = frappe.get_all("Custom Field", filters={"dt": doctype, "fieldname": fieldname}, fields=["*"])
	return rows[0] if rows else None


def all_records():
	return {
		(doctype, field["fieldname"]): record(doctype, field["fieldname"])
		for doctype, fields in get_carried_fields().items()
		for field in fields
	}


class TestCarriedFields(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_carried_fields()  # a site that was installed but never migrated lacks them
		frappe.db.commit()  # the new columns are committed, so their records must be too

	def tearDown(self):
		frappe.db.rollback()
		for doctype in get_carried_fields():
			frappe.clear_cache(doctype=doctype)

	@contextmanager
	def no_schema_change(self):
		"""The columns are there already; changing a table would commit the test's own changes."""
		with patch.object(frappe.db, "updatedb"):
			yield

	def test_runs_on_every_migrate(self):
		self.assertIn(
			"phamos.setup.carried_fields.ensure_carried_fields",
			frappe.get_hooks("after_migrate", app_name="phamos"),
		)

	def test_site_has_all_fields_with_the_module(self):
		records = all_records()
		self.assertEqual(len(records), 28)
		for key, row in records.items():
			with self.subTest(field=key):
				self.assertIsNotNone(row)
				self.assertTrue(row.module)
				if row.fieldtype not in table_fields:  # a table field has no column of its own
					self.assertTrue(frappe.db.has_column(*key))

	def test_field_of_the_site_only_gets_the_module(self):
		name = record("Sales Order", "verantwortung_bei").name
		changed = {
			"module": None,
			"label": "Changed on the site",
			"default": "Administrator",
			"reqd": 1,
			"insert_after": "customer",
			"options": "Employee",
			"description": "Written on the site",
			"is_system_generated": 0,
			"modified": "2024-01-01 00:00:00",
		}
		frappe.db.set_value("Custom Field", name, changed, update_modified=False)
		setter = make_property_setter("Sales Order", "verantwortung_bei", "reqd", 0, "Check")
		before = record("Sales Order", "verantwortung_bei")
		setter_before = frappe.get_doc("Property Setter", setter.name).as_dict()

		ensure_carried_fields()

		self.assertEqual(record("Sales Order", "verantwortung_bei"), {**before, "module": MODULE})
		self.assertEqual(frappe.get_doc("Property Setter", setter.name).as_dict(), setter_before)

	def test_field_of_another_module_stays(self):
		name = record("Lead", "tax_category").name
		frappe.db.set_value("Custom Field", name, "module", "CRM", update_modified=False)
		ensure_carried_fields()
		self.assertEqual(record("Lead", "tax_category").module, "CRM")

	def test_missing_field_is_created(self):
		for doctype, fieldname in (("Sales Invoice", "an_datev_übertragen"), ("Project", "project_owner")):
			with self.subTest(doctype=doctype, fieldname=fieldname):
				frappe.db.delete("Custom Field", {"dt": doctype, "fieldname": fieldname})
				frappe.clear_cache(doctype=doctype)
				with self.no_schema_change():
					ensure_carried_fields()

				row = record(doctype, fieldname)
				definition = next(f for f in get_carried_fields()[doctype] if f["fieldname"] == fieldname)
				self.assertEqual({key: row[key] for key in definition}, definition)
				self.assertEqual(row.module, MODULE)

	def test_standard_field_of_the_same_name_stays(self):
		taken = {"Quotation": [{"fieldname": "order_type", "label": "Order Type", "fieldtype": "Data"}]}
		with patch.object(carried_fields, "get_carried_fields", return_value=taken):
			ensure_carried_fields()
		self.assertIsNone(record("Quotation", "order_type"))

	def test_second_run_changes_nothing(self):
		before = all_records()
		with (
			patch.object(frappe.db, "set_value") as set_value,
			patch.object(carried_fields, "create_custom_fields") as create,
		):
			ensure_carried_fields()
		set_value.assert_not_called()
		create.assert_not_called()
		self.assertEqual(all_records(), before)

	def test_project_json_sets_the_module_itself(self):
		"""Every migrate writes project.json over the records; without the module it would empty it."""
		fields = get_carried_fields()["Project"]
		self.assertEqual({field["fieldname"] for field in fields}, set(carried_fields.PROJECT_FIELDS))
		for field in fields:
			with self.subTest(field=field["fieldname"]):
				self.assertEqual(field.get("module"), MODULE)

	def test_new_fields_follow_their_anchor_in_a_visible_section(self):
		for doctype, fields in carried_fields.CARRIED_FIELDS.items():
			meta = frappe.get_meta(doctype, cached=False)
			order = [df.fieldname for df in meta.fields]
			for field in fields:
				with self.subTest(doctype=doctype, field=field["fieldname"]):
					position = order.index(field["fieldname"])
					self.assertIn(field["insert_after"], order[:position])
					sections = [df for df in meta.fields[:position] if df.fieldtype == "Section Break"]
					self.assertFalse(sections and sections[-1].hidden)

	def test_fields_stay_out_of_the_fixtures(self):
		"""The fixture export writes whole records, so also the DATEV address set on the site."""
		names = {
			f"{doctype}-{field['fieldname']}"
			for doctype, fields in get_carried_fields().items()
			for field in fields
		}
		fixture = next(
			row
			for row in frappe.get_hooks("fixtures", app_name="phamos")
			if isinstance(row, dict) and row["dt"] == "Custom Field"
		)
		exported = frappe.get_all("Custom Field", filters=fixture["filters"], pluck="name")
		self.assertTrue(exported)
		self.assertFalse(names & set(exported))
		with open(frappe.get_app_path("phamos", "fixtures", "custom_field.json")) as file:
			self.assertFalse(names & {row["name"] for row in json.load(file)})

	def test_no_address_in_the_definitions(self):
		definitions = [(doctype, f) for doctype, fields in get_carried_fields().items() for f in fields]
		datev = next(f for doctype, f in definitions if f["fieldname"] == "datev_email")
		self.assertNotIn("default", datev)
		for doctype, field in definitions:
			# Names the field only: a failing test must not print the address.
			self.assertFalse("@" in str(field.get("default", "")), f"{doctype}.{field['fieldname']}")

	def test_only_project_json_makes_a_field_required(self):
		required = {
			(doctype, field["fieldname"])
			for doctype, fields in get_carried_fields().items()
			for field in fields
			if field.get("reqd")
		}
		self.assertEqual(required, {("Project", "project_owner")})
