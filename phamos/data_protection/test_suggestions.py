# Copyright (c) 2027, phamos.eu and contributors
# See license.txt

"""Suggestions for the data protection register (#2539).

The tests bring their own suggestions and never add the real ones, so they leave a site as they found it. They
roll back and must not commit.
"""

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.data_protection import suggestions
from phamos.data_protection.doctype.data_protection_category.test_data_protection_category import (
	MANAGER,
	OFFICER,
	PREFIX,
	_user,
)
from phamos.setup import data_protection_suggestions as ours


test_ignore = ["User", "DocType"]

SYSTEM = PREFIX + "Suggested System"
KIND = PREFIX + "Suggested Kind"


def _content():
	return {
		"systems": [
			{
				"system_name": SYSTEM,
				"operator": "Somebody",
				"purpose": "Testing",
				"responsible": "Administrator",  # never read
			}
		],
		"kinds_of_data": [
			{
				"category_name": KIND,
				"purpose": "Testing",
				"data_subjects": "Nobody",
				"files_from_outside": 1,
				# Decisions of people: a suggestion that carries them is not believed.
				"legal_basis": "Contract",
				"responsible": "Administrator",
				"doctypes": [
					{
						"document_type": "User",
						"fields": ["email", "no_such_field"],
						"note": "A note",
						"retention_period": 3,
						"retention_unit": "Years",
						"at_the_end": "Delete",
					},
					{"document_type": PREFIX + "No Such DocType", "fields": ["email"]},
				],
				"systems": [{"system": SYSTEM, "what_it_gets": "Everything"}],
			}
		],
	}


class TestDataProtectionSuggestions(FrappeTestCase):
	def setUp(self):
		_user(MANAGER, "Data Protection Manager")
		_user(OFFICER, "Data Protection Officer")
		patcher = patch.object(
			suggestions, "collect", lambda: (_content()["systems"], _content()["kinds_of_data"])
		)
		patcher.start()
		self.addCleanup(patcher.stop)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_the_manager_adds_the_suggestions_once(self):
		frappe.set_user(MANAGER)
		self.assertEqual(suggestions.preview(), {"systems": [SYSTEM], "kinds_of_data": [KIND]})

		added = suggestions.add()
		self.assertEqual(added["systems"], [SYSTEM])
		self.assertEqual(added["kinds_of_data"], [KIND])
		self.assertEqual(added["left_out"], {KIND: [PREFIX + "No Such DocType"]})

		kind = frappe.get_doc("Data Protection Category", KIND)
		self.assertEqual(kind.purpose, "Testing")
		self.assertEqual(kind.files_from_outside, 1)
		self.assertEqual([row.document_type for row in kind.doctypes], ["User"])
		self.assertEqual(kind.doctypes[0].personal_fields, "email")
		self.assertEqual(kind.doctypes[0].note, "A note")
		self.assertEqual([(row.system, row.what_it_gets) for row in kind.systems], [(SYSTEM, "Everything")])
		self.assertEqual(frappe.db.get_value("Data Protection System", SYSTEM, "operator"), "Somebody")

		# The second click finds nothing to add, and changes nothing.
		self.assertEqual(suggestions.preview(), {"systems": [], "kinds_of_data": []})
		self.assertEqual(suggestions.add(), {"systems": [], "kinds_of_data": [], "left_out": {}})

	def test_a_suggestion_decides_nothing(self):
		frappe.set_user(MANAGER)
		suggestions.add()

		kind = frappe.get_doc("Data Protection Category", KIND)
		self.assertFalse(kind.legal_basis)
		self.assertFalse(kind.responsible)
		self.assertFalse(kind.doctypes[0].retention_period)
		self.assertFalse(kind.doctypes[0].retention_unit)
		self.assertFalse(kind.doctypes[0].at_the_end)
		self.assertFalse(frappe.db.get_value("Data Protection System", SYSTEM, "responsible"))
		# ... and the kind of data says so.
		self.assertEqual(kind.open_points, "legal_basis\nperiods:1/1")
		self.assertEqual(kind.open_count, 2)

	def test_what_a_person_wrote_is_never_touched(self):
		frappe.set_user(MANAGER)
		frappe.get_doc(
			{"doctype": "Data Protection Category", "category_name": KIND, "purpose": "Written by a person"}
		).insert()

		added = suggestions.add()
		self.assertEqual(added["kinds_of_data"], [])
		self.assertEqual(added["systems"], [SYSTEM])
		self.assertEqual(
			frappe.db.get_value("Data Protection Category", KIND, "purpose"), "Written by a person"
		)

	def test_the_officer_cannot_add(self):
		frappe.set_user(OFFICER)
		self.assertEqual(suggestions.preview(), {"systems": [], "kinds_of_data": []})
		self.assertRaises(frappe.PermissionError, suggestions.add)
		self.assertFalse(frappe.db.exists("Data Protection System", SYSTEM))

	def test_open_points_close_one_by_one(self):
		frappe.set_user(MANAGER)
		suggestions.add()
		kind = frappe.get_doc("Data Protection Category", KIND)

		kind.legal_basis = "Contract"
		kind.doctypes[0].retention_period = 3
		kind.doctypes[0].retention_unit = "Years"
		kind.save()
		# A period without what happens at the end is still open.
		self.assertEqual(kind.open_points, "periods:1/1")

		kind.doctypes[0].at_the_end = "Delete"
		kind.save()
		self.assertEqual(kind.open_points, "")
		self.assertEqual(kind.open_count, 0)

		kind.set("systems", [])
		kind.purpose = ""
		kind.save()
		self.assertEqual(kind.open_points, "purpose\nsystems")


class TestSuggestionsOfPhamos(FrappeTestCase):
	"""The content that phamos suggests: its shape, not its wording."""

	def test_the_hook_finds_our_suggestions(self):
		systems, kinds = suggestions.collect()
		self.assertIn("Prospects from the configurator", [kind["category_name"] for kind in kinds])
		self.assertIn("ERPNext on Frappe Cloud", [system["system_name"] for system in systems])

	def test_nothing_in_them_is_a_decision(self):
		decisions = {
			"legal_basis",
			"legal_basis_details",
			"responsible",
			"retention_period",
			"retention_unit",
		}
		decisions |= {"counted_from", "counted_from_detail", "at_the_end"}
		for kind in ours.KINDS_OF_DATA:
			self.assertFalse(decisions & set(kind), kind["category_name"])
			for row in kind["doctypes"]:
				self.assertFalse(decisions & set(row), f"{kind['category_name']}: {row['document_type']}")
		for system in ours.SYSTEMS:
			self.assertFalse(decisions & set(system), system["system_name"])

	def test_they_fit_together(self):
		kinds = [kind["category_name"] for kind in ours.KINDS_OF_DATA]
		systems = [system["system_name"] for system in ours.SYSTEMS]
		self.assertEqual(len(kinds), len(set(kinds)))
		self.assertEqual(len(systems), len(set(systems)))
		self.assertTrue(12 <= len(kinds) <= 15, len(kinds))
		for kind in ours.KINDS_OF_DATA:
			doctypes = [row["document_type"] for row in kind["doctypes"]]
			self.assertEqual(len(doctypes), len(set(doctypes)), kind["category_name"])
			self.assertTrue(kind.get("purpose") and kind.get("data_subjects"), kind["category_name"])
			for row in kind["systems"]:
				self.assertIn(row["system"], systems, kind["category_name"])
