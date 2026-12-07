# Copyright (c) 2025, Phamos and Contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import nowdate, add_days, getdate
from phamos.okr_addon.doctype.okr.okr import (
	OKR_ID_PATTERN,
	check_in,
	get_next_okr_id,
	get_parent_kr_options,
	parent_okr_query,
)


class TestOKR(FrappeTestCase):
	def setUp(self):
		"""Set up test data before each test."""
		frappe.set_user("Administrator")
		self.test_okr_data = {
			"doctype": "OKR",
			"title": "Test OKR",
			"target_date": nowdate(),
			"owner": "Administrator"
		}

	def test_okr_id_generation(self):
		"""Test automatic OKR ID generation in YYYY-Qx-#### format."""
		okr_id = get_next_okr_id()
		self.assertIsNotNone(okr_id)
		self.assertRegex(okr_id, r"^\d{4}-Q[1-4]-\d{4}$")
		
	def test_okr_id_pattern_validation(self):
		"""Test OKR ID pattern regex."""
		valid_ids = ["2026-Q1-0001", "2025-Q4-9999", "2024-Q2-0123"]
		invalid_ids = ["2026-Q5-0001", "2026-Q1-001", "Q1-0001", "2026-0001"]
		
		for okr_id in valid_ids:
			self.assertTrue(OKR_ID_PATTERN.match(okr_id), f"Expected {okr_id} to be valid")
		
		for okr_id in invalid_ids:
			self.assertFalse(OKR_ID_PATTERN.match(okr_id), f"Expected {okr_id} to be invalid")
	
	def test_okr_id_increments_correctly(self):
		"""Test that OKR IDs increment sequentially within same quarter."""
		# Create first OKR
		okr1 = frappe.get_doc(self.test_okr_data.copy())
		okr1.insert()
		first_id = okr1.name
		
		# Create second OKR - should increment
		okr2 = frappe.get_doc(self.test_okr_data.copy())
		okr2.title = "Test OKR 2"
		okr2.insert()
		second_id = okr2.name
		
		# Extract numbers from IDs
		first_num = int(first_id.split("-")[-1])
		second_num = int(second_id.split("-")[-1])
		
		self.assertEqual(second_num, first_num + 1)
		
		# Cleanup
		okr1.delete()
		okr2.delete()
	
	def test_okr_id_with_specific_quarter(self):
		"""Test OKR ID generation for specific quarters."""
		# Q1 (January)
		q1_id = get_next_okr_id("2026-01-15")
		self.assertIn("-Q1-", q1_id)
		
		# Q2 (April)
		q2_id = get_next_okr_id("2026-04-15")
		self.assertIn("-Q2-", q2_id)
		
		# Q3 (July)
		q3_id = get_next_okr_id("2026-07-15")
		self.assertIn("-Q3-", q3_id)
		
		# Q4 (October)
		q4_id = get_next_okr_id("2026-10-15")
		self.assertIn("-Q4-", q4_id)
	
	def test_create_okr_with_valid_data(self):
		"""Test creating OKR with valid data."""
		okr = frappe.get_doc(self.test_okr_data.copy())
		okr.insert()
		
		self.assertIsNotNone(okr.name)
		self.assertEqual(okr.title, "Test OKR")
		self.assertTrue(OKR_ID_PATTERN.match(okr.name))
		
		okr.delete()
	
	def test_okr_is_group_validation(self):
		"""Test that parent OKR is marked as is_group when child is linked."""
		# Create parent OKR
		parent_okr = frappe.get_doc(self.test_okr_data.copy())
		parent_okr.title = "Parent OKR"
		parent_okr.insert()
		
		# Create child OKR
		child_okr = frappe.get_doc(self.test_okr_data.copy())
		child_okr.title = "Child OKR"
		child_okr.parent_okr = parent_okr.name
		child_okr.insert()
		
		# Reload parent and check is_group flag
		parent_okr.reload()
		self.assertEqual(parent_okr.is_group, 1)
		
		# Cleanup
		child_okr.delete()
		parent_okr.delete()

	def test_check_in_records_a_comment_and_updates_the_okr(self):
		okr = frappe.get_doc({**self.test_okr_data, "check_in_frequency": "Weekly"}).insert()
		progress_before = okr.progress

		check_in(okr.name, "Two offers sent, one signed.", 60, "Yellow")

		okr.reload()
		self.assertEqual(str(okr.last_check_in), nowdate())
		self.assertEqual(str(okr.next_check_in), add_days(nowdate(), 7))
		self.assertEqual(okr.confidence_level, 60)
		self.assertEqual(okr.risk_status, "Yellow")
		self.assertEqual(okr.progress, progress_before)
		comments = frappe.get_all(
			"Comment",
			filters={"reference_doctype": "OKR", "reference_name": okr.name, "comment_type": "Comment"},
			pluck="content",
		)
		self.assertEqual(len(comments), 1)
		self.assertIn("Two offers sent, one signed.", comments[0])
		self.assertIn("60", comments[0])
		self.assertIn("Yellow", comments[0])

	def test_check_in_needs_write_permission(self):
		okr = frappe.get_doc(self.test_okr_data.copy()).insert()
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			check_in(okr.name, "Update", 50, "Green")

	# Parent rules (#2309): a parent is due today or later, and of the same or a higher level.

	def _set_levels(self):
		setting = frappe.get_single("OKR Setting")
		setting.okr_types = []
		for okr_type, level in (("Company", 1), ("Department", 2), ("User", 4)):
			setting.append("okr_types", {"okr_type": okr_type, "level": level})
		setting.save()

	def _okr(self, title, okr_type=None, target_date=None, **extra):
		return frappe.get_doc(
			{
				"doctype": "OKR",
				"title": title,
				"okr_type": okr_type,
				"target_date": target_date or add_days(nowdate(), 30),
				**extra,
			}
		).insert()

	def _kr(self, title):
		return (
			frappe.get_doc({"doctype": "KR", "title": f"{title} {frappe.generate_hash(length=6)}"})
			.insert()
			.name
		)

	def test_parent_okr_must_be_due_today_or_later(self):
		parent = self._okr("Past parent", target_date=add_days(nowdate(), -1))
		with self.assertRaises(frappe.ValidationError):
			self._okr("Child", parent_okr=parent.name)

	def test_parent_okr_must_be_same_or_higher_level(self):
		self._set_levels()
		user_okr = self._okr("User parent", okr_type="User")
		with self.assertRaises(frappe.ValidationError):
			self._okr("Company child", okr_type="Company", parent_okr=user_okr.name)
		company_okr = self._okr("Company parent", okr_type="Company")
		self._okr("Department child", okr_type="Department", parent_okr=company_okr.name)
		self._okr("Company child", okr_type="Company", parent_okr=company_okr.name)

	def test_okr_below_in_the_tree_cannot_become_parent(self):
		top = self._okr("Top")
		below = self._okr("Below", parent_okr=top.name)
		top.parent_okr = below.name
		with self.assertRaises(frappe.ValidationError):
			top.save()

	def test_parent_link_stays_valid_after_its_date_passes(self):
		parent = self._okr("Parent")
		child = self._okr("Child", parent_okr=parent.name)
		frappe.db.set_value("OKR", parent.name, "target_date", add_days(nowdate(), -1))
		child.description = "Edited after the parent's target date"
		child.save()

	def test_type_change_under_an_expired_parent_checks_the_level_only(self):
		self._set_levels()
		parent = self._okr("Company parent", okr_type="Company")
		child = self._okr("Department child", okr_type="Department", parent_okr=parent.name)
		frappe.db.set_value("OKR", parent.name, "target_date", add_days(nowdate(), -1))

		child.okr_type = "Company"
		child.save()

		frappe.db.set_value("OKR", parent.name, "okr_type", "User")
		child.reload()
		child.okr_type = "Department"
		with self.assertRaises(frappe.ValidationError):
			child.save()

	def test_type_change_checks_the_child_okrs(self):
		self._set_levels()
		parent = self._okr("Company parent", okr_type="Company")
		self._okr("Department child", okr_type="Department", parent_okr=parent.name)
		parent.reload()

		parent.okr_type = "User"
		with self.assertRaises(frappe.ValidationError):
			parent.save()

		parent.reload()
		parent.okr_type = "Department"
		parent.save()

	def test_parent_okr_query_lists_only_open_okrs_of_same_or_higher_level(self):
		self._set_levels()
		child = self._okr("Department OKR", okr_type="Department")
		open_company = self._okr("Open company", okr_type="Company")
		past_company = self._okr("Past company", okr_type="Company", target_date=add_days(nowdate(), -1))
		open_user = self._okr("Open user", okr_type="User")
		below = self._okr("Below", okr_type="Department", parent_okr=child.name)

		names = [
			row[0]
			for row in parent_okr_query(
				"OKR", "", "name", 0, 500, {"okr": child.name, "okr_type": "Department"}
			)
		]

		self.assertIn(open_company.name, names)
		self.assertNotIn(past_company.name, names)
		self.assertNotIn(open_user.name, names)
		self.assertNotIn(child.name, names)
		self.assertNotIn(below.name, names)

	def test_parent_kr_options_list_only_open_rows(self):
		past_kr, open_kr, undated_kr = self._kr("Past"), self._kr("Open"), self._kr("Undated")
		parent = self._okr(
			"Parent",
			measurables=[
				{
					"metric_name": past_kr,
					"baseline_value": 0,
					"committed_target": 10,
					"time_bound": add_days(nowdate(), -1),
				},
				{
					"metric_name": open_kr,
					"baseline_value": 0,
					"committed_target": 10,
					"time_bound": nowdate(),
				},
				{"metric_name": undated_kr, "baseline_value": 0, "committed_target": 10},
			],
		)

		values = [o["value"] for o in get_parent_kr_options(parent.name)]
		self.assertEqual(values, [open_kr, undated_kr])
		values = [o["value"] for o in get_parent_kr_options(parent.name, current=past_kr)]
		self.assertIn(past_kr, values)

		with self.assertRaises(frappe.ValidationError):
			self._okr("Child", parent_okr=parent.name, parent_kra=past_kr)
		self._okr("Child", parent_okr=parent.name, parent_kra=open_kr)

	def test_okr_form_has_no_risks_section(self):
		meta = frappe.get_meta("OKR")
		self.assertFalse(meta.has_field("mitigation_plan"))
		self.assertFalse(meta.has_field("section_break_2"))

	def tearDown(self):
		"""Clean up test data after each test."""
		frappe.set_user("Administrator")
		frappe.db.rollback()
