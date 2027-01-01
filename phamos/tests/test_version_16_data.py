# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""What the upgrade to version 16 would lose: sources and campaigns of documents, interview rounds (#2593)."""

from unittest import skipUnless
from unittest.mock import patch

import frappe

from phamos.marketing import attribution, crm
from phamos.marketing.defaults import LEAD_DIRECTION_FIELD
from phamos.setup import version_16
from phamos.tests.compat import FrappeTestCase

V16 = bool(frappe.db and attribution.uses_utm())


def _lead(**values):
	return frappe.get_doc({"doctype": "Lead", "first_name": "Ada", "email_id": f"{frappe.generate_hash(length=8)}@example.com",
		**values}).insert(ignore_permissions=True)


class TestAttribution(FrappeTestCase):
	def test_a_new_lead_keeps_its_source_and_campaign(self):
		campaign = frappe.get_doc({"doctype": "Campaign", "campaign_name": f"_Test {frappe.generate_hash(length=6)}"}).insert()
		source = crm.ensure_lead_source(f"_Test Source {frappe.generate_hash(length=6)}")
		name = crm.create_lead(email=f"{frappe.generate_hash(length=8)}@example.com", first_name="Ada",
			campaign=campaign.name, source=source, ignore_permissions=True)
		lead = frappe.get_doc("Lead", name)
		self.assertEqual(lead.get(attribution.source_field()), source)
		self.assertEqual(lead.get(attribution.campaign_field("Lead")), attribution.campaign_link(campaign.name))
		self.assertTrue(lead.get(attribution.campaign_field("Lead")))

	def test_the_fields_exist_on_every_document_we_set_them_on(self):
		for doctype in ("Lead", "Opportunity", "Sales Order"):
			for fieldname in attribution.attribution(doctype):
				self.assertTrue(frappe.get_meta(doctype).has_field(fieldname), f"{doctype}.{fieldname}")

	def test_the_source_brings_its_direction(self):
		source = crm.ensure_lead_source(f"_Test Source {frappe.generate_hash(length=6)}")
		frappe.db.set_value(attribution.source_doctype(), source, LEAD_DIRECTION_FIELD, "Outbound")
		self.assertEqual(_lead(**{attribution.source_field(): source}).get(LEAD_DIRECTION_FIELD), "Outbound")


@skipUnless(V16, "version 16 only")
class TestCarryOver(FrappeTestCase):
	def test_the_old_column_fills_an_empty_source_only(self):
		old, new = (crm.ensure_lead_source(f"_Test {n} {frappe.generate_hash(length=6)}") for n in ("Old", "New"))
		empty, chosen, unknown = _lead(), _lead(utm_source=new), _lead()
		# An upgraded site still has the old column; `company_name` plays it here, a test cannot add a column
		# (that would commit).
		for lead, value in ((empty, old), (chosen, old), (unknown, "not in the list")):
			frappe.db.set_value("Lead", lead.name, "company_name", value)
		with patch.object(frappe.get_meta("Lead"), "has_field", return_value=False):
			version_16._copy_link("Lead", "company_name", "utm_source", "UTM Source")
		self.assertEqual(frappe.db.get_value("Lead", empty.name, "utm_source"), old)
		self.assertEqual(frappe.db.get_value("Lead", chosen.name, "utm_source"), new)
		self.assertFalse(frappe.db.get_value("Lead", unknown.name, "utm_source"))

	def test_a_field_in_use_is_never_taken_for_an_old_column(self):
		source = crm.ensure_lead_source("_Test In Use")
		lead = _lead(company_name=source)
		version_16._copy_link("Lead", "company_name", "utm_source", "UTM Source")
		self.assertFalse(frappe.db.get_value("Lead", lead.name, "utm_source"))

	def test_it_runs_once(self):
		calls = []
		key = f"_test_{frappe.generate_hash(length=6)}"
		for _run in range(2):
			version_16._once(key, lambda: calls.append(1))
		self.assertEqual(calls, [1])

	def test_an_interview_round_becomes_a_type(self):
		name = f"_Test Round {frappe.generate_hash(length=6)}"
		designation = frappe.get_doc({"doctype": "Designation", "designation_name": name}).insert().name
		for _run in range(2):  # the second time the type exists
			version_16._round_to_type(frappe._dict(name=name, designation=designation, expected_average_rating=0.8))
		self.assertEqual(frappe.db.get_value("Interview Type", name, ["designation", "expected_average_rating"]),
			(designation, 0.8))

	def test_our_interview_link_points_to_the_type(self):
		version_16.use_interview_type()
		frappe.clear_cache(doctype="Job Opening Interview Config")
		field = frappe.get_meta("Job Opening Interview Config").get_field("interview_round")
		self.assertEqual(field.options, "Interview Type")
