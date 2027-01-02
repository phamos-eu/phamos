# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Files of the app that version 16 reads more strictly, without always saying so (#2593)."""

import glob
import json

import frappe

from phamos.marketing.doctype.marketing_content.marketing_content import create_newsletter_for_event
from phamos.setup.newsletter_field import NEWSLETTER_FIELD, ensure_newsletter_field
from phamos.tests.compat import FrappeTestCase
from phamos.tests.marketing_fixtures import make_event


def _json_files(pattern):
	for path in sorted(glob.glob(frappe.get_app_path("phamos", *pattern), recursive=True)):
		with open(path, encoding="utf-8") as handle:
			yield path, json.load(handle)


class TestFixtures(FrappeTestCase):
	def test_every_custom_field_belongs_to_a_doctype_of_the_site(self):
		"""One field of an unknown DocType makes Frappe 16 skip the whole file, without an error."""
		[(_path, fields)] = _json_files(("fixtures", "custom_field.json"))
		missing = {f["dt"] for f in fields if not frappe.db.exists("DocType", f["dt"])}
		self.assertEqual(missing, set())

	def test_the_custom_fields_of_the_file_are_on_the_site(self):
		[(_path, fields)] = _json_files(("fixtures", "custom_field.json"))
		names = {f["name"] for f in fields}
		self.assertEqual(names - set(frappe.get_all("Custom Field", {"name": ("in", list(names))}, pluck="name")), set())

	def test_the_newsletter_field_follows_the_doctype(self):
		ensure_newsletter_field()
		self.assertEqual(
			bool(frappe.db.exists("Custom Field", f"Newsletter-{NEWSLETTER_FIELD['fieldname']}")),
			bool(frappe.db.exists("DocType", "Newsletter")),
		)

	def test_the_newsletter_field_comes_with_the_newsletter_app(self):
		"""Frappe calls these hooks with the name of the app that was just installed (#2601)."""
		if not frappe.db.exists("DocType", "Newsletter"):
			self.skipTest("Newsletter is not installed")
		name = f"Newsletter-{NEWSLETTER_FIELD['fieldname']}"
		frappe.db.delete("Custom Field", {"name": name})
		for method in frappe.get_hooks("after_app_install", app_name="phamos"):
			frappe.get_attr(method)("newsletter")
		self.assertTrue(frappe.db.exists("Custom Field", name))

	def test_a_newsletter_for_an_event_is_linked_to_it(self):
		if not frappe.db.exists("DocType", "Newsletter"):
			self.skipTest("Newsletter is not installed")
		ensure_newsletter_field()
		group = frappe.get_doc({"doctype": "Email Group", "title": "_Test Event News"}).insert(ignore_if_duplicate=True)
		event = make_event("Newsletter Event", paid=False, email_group=group.name)
		newsletter = frappe.get_doc("Newsletter", create_newsletter_for_event(event.name))
		self.assertEqual(newsletter.custom_marketing_content, event.name)
		self.assertEqual([row.email_group for row in newsletter.email_group], [group.name])


class TestStoredFilters(FrappeTestCase):
	def test_filters_have_four_parts(self):
		"""DocType, field, operator, value. Older exports have a fifth part, which Frappe 16 refuses."""
		for folder in ("number_card", "dashboard_chart"):
			for path, doc in _json_files(("**", folder, "*", "*.json")):
				for key in ("filters_json", "dynamic_filters_json"):
					filters = json.loads(doc.get(key) or "[]")
					if isinstance(filters, list):
						self.assertFalse([f for f in filters if isinstance(f, list) and len(f) > 4], f"{path} {key}")
