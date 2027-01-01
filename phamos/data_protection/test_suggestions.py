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
from phamos.data_protection.doctype.processing_activity.test_processing_activity import (
	MANAGER,
	OFFICER,
	PREFIX,
	_user,
)
from phamos.setup import data_protection_suggestions as ours


test_ignore = ["User", "DocType"]

SYSTEM = PREFIX + "Suggested System"
ACTIVITY = PREFIX + "Suggested Activity"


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
		"processing_activities": [
			{
				"activity_name": ACTIVITY,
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
			suggestions, "collect", lambda: (_content()["systems"], _content()["processing_activities"])
		)
		patcher.start()
		self.addCleanup(patcher.stop)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_the_manager_adds_the_suggestions_once(self):
		frappe.set_user(MANAGER)
		self.assertEqual(suggestions.preview(), {"systems": [SYSTEM], "processing_activities": [ACTIVITY]})

		added = suggestions.add()
		self.assertEqual(added["systems"], [SYSTEM])
		self.assertEqual(added["processing_activities"], [ACTIVITY])
		self.assertEqual(added["left_out"], {ACTIVITY: [PREFIX + "No Such DocType"]})

		activity = frappe.get_doc("Processing Activity", ACTIVITY)
		self.assertEqual(activity.purpose, "Testing")
		self.assertEqual(activity.files_from_outside, 1)
		self.assertEqual([row.document_type for row in activity.doctypes], ["User"])
		self.assertEqual(activity.doctypes[0].personal_fields, "email")
		self.assertEqual(activity.doctypes[0].note, "A note")
		self.assertEqual(
			[(row.system, row.what_it_gets) for row in activity.systems], [(SYSTEM, "Everything")]
		)
		self.assertEqual(frappe.db.get_value("Data Protection System", SYSTEM, "operator"), "Somebody")

		# The second click finds nothing to add, and changes nothing.
		self.assertEqual(suggestions.preview(), {"systems": [], "processing_activities": []})
		self.assertEqual(suggestions.add(), {"systems": [], "processing_activities": [], "left_out": {}})

	def test_a_suggestion_decides_nothing(self):
		frappe.set_user(MANAGER)
		suggestions.add()

		activity = frappe.get_doc("Processing Activity", ACTIVITY)
		self.assertFalse(activity.legal_basis)
		self.assertFalse(activity.responsible)
		self.assertFalse(activity.doctypes[0].retention_period)
		self.assertFalse(activity.doctypes[0].retention_unit)
		self.assertFalse(activity.doctypes[0].at_the_end)
		self.assertFalse(frappe.db.get_value("Data Protection System", SYSTEM, "responsible"))
		# ... and the processing activity says so.
		self.assertEqual(activity.open_points, "legal_basis\nperiods:1/1")
		self.assertEqual(activity.open_count, 2)

	def test_what_a_person_wrote_is_never_touched(self):
		frappe.set_user(MANAGER)
		frappe.get_doc(
			{"doctype": "Processing Activity", "activity_name": ACTIVITY, "purpose": "Written by a person"}
		).insert()

		added = suggestions.add()
		self.assertEqual(added["processing_activities"], [])
		self.assertEqual(added["systems"], [SYSTEM])
		self.assertEqual(
			frappe.db.get_value("Processing Activity", ACTIVITY, "purpose"), "Written by a person"
		)

	def test_the_officer_cannot_add(self):
		frappe.set_user(OFFICER)
		self.assertEqual(suggestions.preview(), {"systems": [], "processing_activities": []})
		self.assertRaises(frappe.PermissionError, suggestions.add)
		self.assertFalse(frappe.db.exists("Data Protection System", SYSTEM))

	def test_open_points_close_one_by_one(self):
		frappe.set_user(MANAGER)
		suggestions.add()
		activity = frappe.get_doc("Processing Activity", ACTIVITY)

		activity.legal_basis = "Contract"
		activity.doctypes[0].retention_period = 3
		activity.doctypes[0].retention_unit = "Years"
		activity.save()
		# A period without what happens at the end is still open.
		self.assertEqual(activity.open_points, "periods:1/1")

		activity.doctypes[0].at_the_end = "Delete"
		activity.save()
		self.assertEqual(activity.open_points, "")
		self.assertEqual(activity.open_count, 0)

		activity.set("systems", [])
		activity.purpose = ""
		activity.save()
		self.assertEqual(activity.open_points, "purpose\nsystems")


class TestSuggestionsOfPhamos(FrappeTestCase):
	"""The content that phamos suggests: its shape, not its wording."""

	def test_the_hook_finds_our_suggestions(self):
		systems, activities = suggestions.collect()
		self.assertIn(
			"Answering configurator requests", [activity["activity_name"] for activity in activities]
		)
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
		for activity in ours.PROCESSING_ACTIVITIES:
			self.assertFalse(decisions & set(activity), activity["activity_name"])
			for row in activity["doctypes"]:
				self.assertFalse(decisions & set(row), f"{activity['activity_name']}: {row['document_type']}")
		for system in ours.SYSTEMS:
			self.assertFalse(decisions & set(system), system["system_name"])

	def test_they_fit_together(self):
		activities = [activity["activity_name"] for activity in ours.PROCESSING_ACTIVITIES]
		systems = [system["system_name"] for system in ours.SYSTEMS]
		self.assertEqual(len(activities), len(set(activities)))
		self.assertEqual(len(systems), len(set(systems)))
		self.assertTrue(12 <= len(activities) <= 15, len(activities))
		for activity in ours.PROCESSING_ACTIVITIES:
			doctypes = [row["document_type"] for row in activity["doctypes"]]
			self.assertEqual(len(doctypes), len(set(doctypes)), activity["activity_name"])
			self.assertTrue(
				activity.get("purpose") and activity.get("data_subjects"), activity["activity_name"]
			)
			for row in activity["systems"]:
				self.assertIn(row["system"], systems, activity["activity_name"])
