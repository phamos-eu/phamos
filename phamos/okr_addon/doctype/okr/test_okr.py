# Copyright (c) 2025, Phamos and Contributors
# See license.txt

import re
from pathlib import Path

import frappe
from phamos.tests.compat import FrappeTestCase
from frappe.utils import add_days, getdate, nowdate

from phamos.okr_addon.doctype.okr.okr import (
	OKR_ID_PATTERN,
	check_in,
	get_child_okr_options,
	get_next_okr_id,
	get_okr_progress,
	get_okr_type_options,
	get_parent_kr_options,
	get_parent_target_date,
	get_status_update_rows,
	okr_progress_status,
	parent_okr_query,
)
from phamos.okr_addon.okr_test_setup import (
	any_department,
	clear_okr_meta,
	ensure_company,
	make_okr_type_fields_optional,
)


class TestOKR(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		ensure_company()

	def setUp(self):
		"""Set up test data before each test."""
		frappe.set_user("Administrator")
		make_okr_type_fields_optional()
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

	def _comments(self, okr):
		return frappe.get_all(
			"Comment",
			filters={"reference_doctype": "OKR", "reference_name": okr.name, "comment_type": "Comment"},
			pluck="content",
		)

	def test_check_in_writes_one_comment_with_a_line_per_changed_key_result(self):
		self._set_levels()
		okr = self._okr(
			"Sales",
			okr_type="Company",
			check_in_frequency="Weekly",
			measurables=[
				self._row(kr_title="Win customers", current_value=2),
				self._row(kr_title="Send offers", current_value=4),
				self._row(kr_title="Unchanged", current_value=1),
			],
		)
		won, offers, unchanged = okr.measurables

		check_in(
			okr.name,
			[
				{"name": won.name, "current_value": 3, "confidence": 80, "notes": "One more signed."},
				{"name": offers.name, "current_value": 4, "confidence": 70, "notes": "No change this week."},
				{"name": unchanged.name, "current_value": 1, "confidence": 70, "notes": ""},
			],
		)

		okr.reload()
		comments = self._comments(okr)
		self.assertEqual(len(comments), 1)
		self.assertIn("KR 'Win customers': value 2 → 3 (30 %), confidence 70 → 80 %", comments[0])
		self.assertIn("One more signed.", comments[0])
		self.assertIn("KR 'Send offers': value 4 → 4 (40 %), confidence 70 → 70 %", comments[0])
		self.assertNotIn("Unchanged", comments[0])
		won, offers, unchanged = okr.measurables
		self.assertEqual([str(r.last_check_in) for r in (won, offers)], [nowdate()] * 2)
		self.assertIsNone(unchanged.last_check_in)
		self.assertEqual(okr.confidence_level, round((80 + 70 + 70) / 3, 9))
		self.assertEqual(str(okr.last_check_in), nowdate())
		self.assertEqual(str(okr.next_check_in), add_days(nowdate(), 7))

	def test_a_form_edit_of_a_key_result_writes_the_same_comment(self):
		self._set_levels()
		okr = self._okr("Form", okr_type="Company", measurables=[self._row(kr_title="Revenue")])
		self.assertIsNone(okr.last_check_in)
		self.assertEqual(self._comments(okr), [])

		okr.measurables[0].current_value = 5
		okr.save()

		comments = self._comments(okr)
		self.assertEqual(len(comments), 1)
		self.assertIn("KR 'Revenue': value 0 → 5 (50 %), confidence 70 → 70 %", comments[0])
		self.assertEqual(str(okr.measurables[0].last_check_in), nowdate())

	def test_okr_check_in_dates_come_from_its_key_results(self):
		okr = self._okr(
			"Dates", okr_type="Company", check_in_frequency="Bi-weekly", measurables=[self._row()]
		)
		self.assertIsNone(okr.last_check_in)
		self.assertIsNone(okr.next_check_in)

		frappe.db.set_value("Measurable", okr.measurables[0].name, "last_check_in", add_days(nowdate(), -3))
		okr.reload()
		okr.save()

		self.assertEqual(str(okr.last_check_in), add_days(nowdate(), -3))
		self.assertEqual(str(okr.next_check_in), add_days(nowdate(), 11))

	def test_okr_keeps_its_last_check_in_while_no_key_result_has_one(self):
		okr = self._okr("Old", okr_type="Company", check_in_frequency="Weekly", measurables=[self._row()])
		okr.db_set("last_check_in", add_days(nowdate(), -10))
		okr.reload()

		okr.title = "Old, renamed"
		okr.save()

		self.assertEqual(str(okr.last_check_in), add_days(nowdate(), -10))

	def test_okr_without_check_in_frequency_has_no_next_check_in(self):
		# A new OKR gets the first option, Weekly; older OKRs can have no frequency.
		okr = self._okr("No rhythm", okr_type="Company", measurables=[self._row()])
		okr.db_set("check_in_frequency", "")
		frappe.db.set_value("Measurable", okr.measurables[0].name, "last_check_in", add_days(nowdate(), -3))
		okr.reload()
		okr.save()

		self.assertEqual(str(okr.last_check_in), add_days(nowdate(), -3))
		self.assertIsNone(okr.next_check_in)

	def test_check_in_refuses_values_that_are_not_numbers(self):
		okr = self._okr("Numbers", okr_type="Company", measurables=[self._row()])
		name = okr.measurables[0].name
		for row in (
			{"name": name, "current_value": "abc", "confidence": 70, "notes": ""},
			{"name": name, "current_value": 5, "confidence": "high", "notes": ""},
		):
			with self.assertRaisesRegex(frappe.ValidationError, "is not a number"):
				check_in(okr.name, [row])

	def _employee_user(self, email):
		"""A user with only the Employee role; ERPNext keeps that role only on a user with an Employee record."""
		from erpnext.setup.doctype.employee.test_employee import make_employee

		make_employee(email)
		user = frappe.get_doc("User", email)
		user.remove_roles(*[row.role for row in user.roles])
		user.add_roles("Employee")
		return email

	def test_responsible_person_with_only_employee_can_check_in(self):
		owner = self._employee_user("okr-owner@example.com")
		other = self._employee_user("okr-other@example.com")
		okr = self._okr("Mine", okr_type="Company", responsible_person=owner, measurables=[self._row()])
		row = {"name": okr.measurables[0].name, "current_value": 6, "confidence": 60, "notes": ""}

		frappe.set_user(other)
		with self.assertRaises(frappe.PermissionError):
			check_in(okr.name, [row])

		frappe.set_user(owner)
		check_in(okr.name, [row])
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Measurable", row["name"], "current_value"), 6)

	def test_check_in_refuses_a_key_result_fed_by_child_okrs(self):
		self._set_levels()
		parent = self._okr("Parent", okr_type="Company", measurables=[self._row()])
		self._okr("Child", okr_type="Company", parent_okr=parent.name, parent_kra="Company KR")
		parent.reload()

		with self.assertRaises(frappe.ValidationError):
			check_in(
				parent.name,
				[{"name": parent.measurables[0].name, "current_value": 9, "confidence": 90, "notes": ""}],
			)

	def test_check_in_refuses_rows_that_are_not_key_results_of_the_okr(self):
		okr = self._okr("Rows", okr_type="Company", measurables=[self._row()])
		other = self._okr("Other", okr_type="Company", measurables=[self._row()])
		for rows in (["not a row"], [{"name": ["a list"]}], [{"name": other.measurables[0].name}]):
			with self.assertRaises(frappe.ValidationError):
				check_in(okr.name, rows)

	# "No change" (#2363): the key result is checked in today and keeps its values.

	def test_no_change_checks_in_a_key_result_and_keeps_its_values(self):
		okr = self._okr(
			"Steady",
			okr_type="Company",
			check_in_frequency="Weekly",
			measurables=[
				self._row(
					kr_title="Kept", current_value=4, confidence=60, notes="Old note", ref_link="Drive"
				),
				self._row(kr_title="Moved", current_value=1),
			],
		)
		kept, moved = okr.measurables

		check_in(
			okr.name,
			[
				# The values sent with "unchanged" do not count
				{"name": kept.name, "unchanged": 1, "current_value": 9, "notes": ""},
				{"name": moved.name, "current_value": 2, "confidence": 70, "notes": ""},
			],
		)

		okr.reload()
		kept = okr.measurables[0]
		self.assertEqual(
			(kept.current_value, kept.confidence, kept.notes, kept.ref_link), (4, 60, "Old note", "Drive")
		)
		self.assertEqual(str(kept.last_check_in), nowdate())
		self.assertEqual(str(okr.next_check_in), add_days(nowdate(), 7))
		comments = self._comments(okr)
		self.assertEqual(len(comments), 1)
		self.assertIn("KR 'Kept': no change", comments[0])
		self.assertIn("KR 'Moved': value 1 → 2", comments[0])

	def test_no_change_alone_writes_a_comment(self):
		okr = self._okr("Alone", okr_type="Company", measurables=[self._row(kr_title="Kept")])

		check_in(okr.name, [{"name": okr.measurables[0].name, "unchanged": True}])

		self.assertEqual(len(self._comments(okr)), 1)
		self.assertEqual(
			str(frappe.db.get_value("Measurable", okr.measurables[0].name, "last_check_in")), nowdate()
		)

	def test_no_change_on_a_calculated_key_result_is_refused(self):
		parent, _child = self._fed_parent()

		with self.assertRaisesRegex(frappe.ValidationError, "is calculated from its child OKRs"):
			check_in(parent.name, [{"name": parent.measurables[0].name, "unchanged": 1}])

	def test_no_change_needs_the_rights_of_a_check_in(self):
		owner = self._employee_user("okr-owner@example.com")
		other = self._employee_user("okr-other@example.com")
		okr = self._okr("Mine", okr_type="Company", responsible_person=owner, measurables=[self._row()])
		row = {"name": okr.measurables[0].name, "unchanged": 1}

		frappe.set_user(other)
		with self.assertRaises(frappe.PermissionError):
			check_in(okr.name, [row])
		frappe.set_user(owner)
		check_in(okr.name, [row])
		frappe.set_user("Administrator")

		self.assertEqual(str(frappe.db.get_value("Measurable", row["name"], "last_check_in")), nowdate())

	def test_a_check_in_with_the_same_note_keeps_the_note_and_writes_no_note_line(self):
		okr = self._okr(
			"Notes", okr_type="Company", measurables=[self._row(kr_title="Revenue", notes="Old note")]
		)
		row = {"name": okr.measurables[0].name, "current_value": 3, "confidence": 70, "notes": "Old note"}

		check_in(okr.name, [row])

		self.assertEqual(frappe.db.get_value("Measurable", row["name"], "notes"), "Old note")
		self.assertNotIn("Old note", self._comments(okr)[0])

	def test_status_update_rows_mark_rows_fed_by_child_okrs(self):
		self._set_levels()
		parent = self._okr(
			"Parent", okr_type="Company", measurables=[self._row(kr_title="Fed"), self._row(kr_title="Own")]
		)
		self._okr("Child", okr_type="Company", parent_okr=parent.name, parent_kra="Company KR||0")

		rows = get_status_update_rows(parent.name)

		self.assertEqual([(r["title"], r["calculated"]) for r in rows], [("Fed", True), ("Own", False)])

	def test_status_update_rows_have_the_measurable_result(self):
		okr = self._okr(
			"Results",
			okr_type="Company",
			measurables=[
				self._row(kr_title="In words", measurable_result="One tool chosen\nTeam informed"),
				self._row(kr_title="Title only"),
			],
		)

		rows = {row["title"]: row["measurable_result"] for row in get_status_update_rows(okr.name)}

		self.assertEqual(rows["In words"], "One tool chosen\nTeam informed")
		self.assertFalse(rows["Title only"])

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

	def _past_okr(self, title, **extra):
		"""An OKR due yesterday: saved with a later date first, as a new OKR cannot be due in the past (#2372)."""
		okr = self._okr(title, **extra)
		frappe.db.set_value("OKR", okr.name, "target_date", add_days(nowdate(), -1))
		return okr

	def test_parent_okr_must_be_due_today_or_later(self):
		parent = self._past_okr("Past parent")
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

	def test_type_options_for_a_parent_leave_out_higher_levels(self):
		self._set_levels()
		department_okr = self._okr("Department parent", okr_type="Department")
		self.assertEqual(get_okr_type_options(), ["Company", "Department", "User"])
		self.assertEqual(get_okr_type_options(department_okr.name), ["Department", "User"])

	def test_type_rules_follow_the_levels_not_the_type_names(self):
		setting = frappe.get_single("OKR Setting")
		setting.okr_types = []
		for okr_type, level in (("Department", 1), ("Company", 2)):
			setting.append("okr_types", {"okr_type": okr_type, "level": level})
		setting.save()
		company_okr = self._okr("Level 2 parent", okr_type="Company")
		self.assertEqual(get_okr_type_options(company_okr.name), ["Company"])
		with self.assertRaises(frappe.ValidationError):
			self._okr("Level 1 child", okr_type="Department", parent_okr=company_okr.name)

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
		past_company = self._past_okr("Past company", okr_type="Company")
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

	def test_parent_kr_options_need_read_access_on_the_parent_okr(self):
		parent = self._okr("Parent")
		email = "okr-no-roles@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc({"doctype": "User", "email": email, "first_name": "No roles"}).insert()
		frappe.set_user(email)
		with self.assertRaises(frappe.PermissionError):
			get_parent_kr_options(parent.name)
		frappe.set_user("Administrator")

	def test_parent_kr_options_list_only_open_rows(self):
		past_kr, open_kr, undated_kr = self._kr("Past"), self._kr("Open"), self._kr("Undated")
		parent = self._okr(
			"Parent",
			measurables=[
				{
					"metric_name": past_kr,
					"baseline_value": 0,
					"committed_target": 10,
					"time_bound": nowdate(),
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

		frappe.db.set_value("Measurable", parent.measurables[0].name, "time_bound", add_days(nowdate(), -1))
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

	# One KR per OKR type (#2309, note 124322).

	def _row(self, **extra):
		return {"baseline_value": 0, "committed_target": 10, **extra}

	def test_progress_status(self):
		# Quarter from 2026-12-31 to 2027-03-31 (90 days); on 2027-02-15 progress should be about 51 %
		due, today = "2027-03-31", "2027-02-15"
		self.assertEqual(okr_progress_status(100, due, 3, today), "done")
		self.assertEqual(okr_progress_status(50, "2027-02-01", 3, today), "overdue")
		self.assertEqual(okr_progress_status(45, due, 3, today), "on track")
		self.assertEqual(okr_progress_status(40, due, 3, today), "behind")
		self.assertEqual(okr_progress_status(0, None, 3, today), "on track")

	def test_parent_kr_must_be_a_key_result_of_the_parent_okr(self):
		self._set_levels()
		parent = self._okr("Parent", okr_type="Company", measurables=[self._row()])
		other = self._okr("Other", okr_type="Company", measurables=[self._row(), self._row()])

		with self.assertRaises(frappe.ValidationError):
			self._okr("No parent", okr_type="Company", parent_kra="Company KR")
		with self.assertRaises(frappe.ValidationError):
			# Row 2 exists in Other, not in Parent
			self._okr("Wrong parent", okr_type="Company", parent_okr=parent.name, parent_kra="Company KR||1")
		self._okr("Right parent", okr_type="Company", parent_okr=other.name, parent_kra="Company KR||1")

	def test_saving_a_child_updates_the_parent_key_result_and_progress(self):
		self._set_levels()
		parent = self._okr(
			"Parent",
			okr_type="Company",
			measurables=[self._row(current_value=5), self._row(current_value=0)],
		)
		child = self._okr(
			"Child",
			okr_type="Company",
			parent_okr=parent.name,
			parent_kra="Company KR||1",
			measurables=[self._row(current_value=2)],
		)
		parent.reload()
		self.assertEqual([round(r.percent_complete) for r in parent.measurables], [50, 20])
		# Progress: the rows (50, 20); the child counts only through the row it feeds (#2365)
		self.assertEqual(round(parent.progress), 35)

		child.measurables[0].current_value = 8
		child.save()

		parent.reload()
		self.assertEqual(round(parent.measurables[1].percent_complete), 80)
		self.assertEqual(round(parent.progress), 65)
		progress = get_okr_progress(parent.name)
		self.assertEqual(round(progress["kr_progress"]), 65)
		self.assertIsNone(progress["child_progress"])
		self.assertEqual(round(progress["progress"]), 65)

		child.delete()

		parent.reload()
		self.assertEqual([round(r.percent_complete) for r in parent.measurables], [50, 0])
		self.assertEqual(round(parent.progress), 25)
		self.assertFalse(parent.is_group)

	def test_a_parent_with_invalid_data_does_not_block_its_child(self):
		self._set_levels()
		parent = self._okr("Parent", okr_type="Company", measurables=[self._row(current_value=5)])
		# Old data the parent's own validation refuses: stretch target below committed target
		frappe.db.set_value("Measurable", parent.measurables[0].name, "stretch_target", 1)
		modified = frappe.db.get_value("OKR", parent.name, "modified")

		child = self._okr(
			"Child", okr_type="Company", parent_okr=parent.name, measurables=[self._row(current_value=10)]
		)

		parent.reload()
		self.assertEqual(round(parent.progress), 75)  # row 50 and child 100
		self.assertEqual(parent.modified, modified)
		child.delete()
		self.assertEqual(round(frappe.db.get_value("OKR", parent.name, "progress")), 50)

	def test_okr_progress_nests_direct_children_under_their_key_result(self):
		self._set_levels()
		parent = self._okr(
			"Parent",
			okr_type="Company",
			measurables=[self._row(kr_title="Jan"), self._row(kr_title="Feb")],
			responsible_person="Administrator",
		)
		feb = self._okr("Feb", okr_type="Company", parent_okr=parent.name, parent_kra="Company KR||1")
		loose = self._okr("Loose", okr_type="Company", parent_okr=parent.name)
		self._okr("Grandchild", okr_type="Company", parent_okr=feb.name)

		progress = get_okr_progress(parent.name)

		self.assertEqual([row["title"] for row in progress["rows"]], ["Jan", "Feb"])
		self.assertEqual({c.name: c.row for c in progress["children"]}, {feb.name: 1, loose.name: None})
		# Key results show the OKR's responsible person; a child OKR shows its own (none here)
		self.assertEqual([row["responsible"] for row in progress["rows"]], ["Administrator"] * 2)
		self.assertEqual({c.responsible for c in progress["children"]}, {""})
		self.assertEqual({row["okr_type"] for row in progress["rows"]}, {"Company"})
		self.assertEqual({c.okr_type for c in progress["children"]}, {"Company"})

	def test_child_target_date_comes_from_parent_kr_else_parent_okr(self):
		self._set_levels()
		okr_date, kr_date = add_days(nowdate(), 90), add_days(nowdate(), 30)
		parent = self._okr(
			"Parent",
			okr_type="Company",
			target_date=okr_date,
			measurables=[self._row(time_bound=kr_date), self._row()],
		)
		dated, undated = "Company KR||0", "Company KR||1"

		self.assertEqual(getdate(get_parent_target_date(parent.name, dated)), getdate(kr_date))
		self.assertEqual(getdate(get_parent_target_date(parent.name, undated)), getdate(okr_date))
		self.assertEqual(getdate(get_parent_target_date(parent.name)), getdate(okr_date))

	def test_key_result_rows_have_no_kr_type_or_confidence_and_a_target_date(self):
		meta = frappe.get_meta("Measurable")
		self.assertFalse(meta.has_field("kr_type"))
		self.assertFalse(meta.has_field("confidence_level"))
		self.assertEqual(meta.get_field("time_bound").label, "Target Date")

	def test_rows_get_the_kr_of_the_okr_type(self):
		self._set_levels()
		okr = self._okr("Department OKR", okr_type="Department", measurables=[self._row(), self._row()])

		self.assertEqual([row.metric_name for row in okr.measurables], ["Department KR", "Department KR"])
		self.assertTrue(frappe.db.exists("KR", "Department KR"))

	def test_a_type_missing_from_okr_setting_gets_no_kr(self):
		self._set_levels()
		kr = self._kr("Own")
		okr = self._okr("Guild OKR", okr_type="Guild", measurables=[self._row(metric_name=kr)])

		self.assertEqual(okr.measurables[0].metric_name, kr)
		self.assertFalse(frappe.db.exists("KR", "Guild KR"))

	def test_type_change_moves_rows_and_child_links_to_the_new_kr(self):
		self._set_levels()
		parent = self._okr("Parent", okr_type="Company", measurables=[self._row(), self._row()])
		child = self._okr("Child", okr_type="Department", parent_okr=parent.name, parent_kra="Company KR||1")

		parent.reload()
		parent.okr_type = "Department"
		parent.save()

		self.assertEqual([row.metric_name for row in parent.measurables], ["Department KR", "Department KR"])
		self.assertEqual(frappe.db.get_value("OKR", child.name, "parent_kra"), "Department KR||1")

	def test_child_link_follows_its_row_when_rows_are_added_or_moved(self):
		self._set_levels()
		parent = self._okr("Parent", okr_type="Company", measurables=[self._row(kr_title="Revenue")])
		child = self._okr("Child", okr_type="Company", parent_okr=parent.name, parent_kra="Company KR")

		parent.reload()
		parent.append("measurables", self._row(kr_title="Margin"))
		parent.save()
		self.assertEqual(frappe.db.get_value("OKR", child.name, "parent_kra"), "Company KR||0")

		parent.reload()
		revenue, margin = parent.measurables
		parent.measurables = [margin, revenue]
		for idx, row in enumerate(parent.measurables, 1):
			row.idx = idx
		parent.save()
		self.assertEqual(frappe.db.get_value("OKR", child.name, "parent_kra"), "Company KR||1")

	def test_child_of_a_removed_row_loses_its_parent_kr(self):
		self._set_levels()
		parent = self._okr("Parent", okr_type="Company", measurables=[self._row(), self._row(), self._row()])
		first = self._okr("First", okr_type="Company", parent_okr=parent.name, parent_kra="Company KR||0")
		second = self._okr("Second", okr_type="Company", parent_okr=parent.name, parent_kra="Company KR||1")

		parent.reload()
		parent.remove(parent.measurables[0])
		parent.save()

		self.assertFalse(frappe.db.get_value("OKR", first.name, "parent_kra"))
		self.assertEqual(frappe.db.get_value("OKR", second.name, "parent_kra"), "Company KR||0")

	def test_patch_moves_rows_to_the_kr_of_their_type(self):
		from phamos.patches.v1_0.kr_per_okr_type import execute

		self._set_levels()
		old_kr = self._kr("Revenue")
		parent = self._okr("Parent", okr_type="Company", measurables=[self._row()])
		row = parent.measurables[0]
		child = self._okr("Child", okr_type="Company", parent_okr=parent.name)
		# The data as it was before the patch: saving the child saves the parent, so write it after that
		frappe.db.set_value("Measurable", row.name, "metric_name", old_kr)
		frappe.db.set_value("OKR", child.name, "parent_kra", old_kr)

		execute()

		self.assertEqual(frappe.db.get_value("Measurable", row.name, "metric_name"), "Company KR")
		self.assertEqual(frappe.db.get_value("Measurable", row.name, "kr_title"), old_kr)
		self.assertEqual(frappe.db.get_value("OKR", child.name, "parent_kra"), "Company KR")
		self.assertFalse(frappe.db.exists("KR", old_kr))

	def test_patch_recalculates_the_stored_progress(self):
		from phamos.patches.v1_0.recalculate_okr_progress import execute

		self._set_levels()
		parent = self._okr("Parent", okr_type="Company", measurables=[self._row(current_value=5)])
		child = self._okr(
			"Child", okr_type="Company", parent_okr=parent.name, measurables=[self._row(current_value=2)]
		)
		# Values saved before #2309: stale progress on both
		frappe.db.set_value("OKR", child.name, "progress", 90, update_modified=False)
		frappe.db.set_value("OKR", parent.name, "progress", 90, update_modified=False)
		# lft is not reliable on every site (it was wrong on CI): the order must not depend on it
		frappe.db.set_value("OKR", parent.name, "lft", 999999, update_modified=False)
		frappe.db.set_value("OKR", child.name, "lft", 1, update_modified=False)
		modified = frappe.db.get_value("OKR", parent.name, "modified")

		execute()

		self.assertEqual(round(frappe.db.get_value("OKR", child.name, "progress")), 20)
		# Parent: its row (50) and the child (20), each counted once
		self.assertEqual(round(frappe.db.get_value("OKR", parent.name, "progress")), 35)
		self.assertEqual(frappe.db.get_value("OKR", parent.name, "modified"), modified)

	def test_patch_skips_an_okr_that_fails_and_logs_it(self):
		from unittest.mock import patch

		from phamos.okr_addon.doctype.okr.okr import OKR
		from phamos.patches.v1_0.recalculate_okr_progress import execute

		self._set_levels()
		broken = self._okr("Broken", okr_type="Company", measurables=[self._row(current_value=5)])
		fine = self._okr("Fine", okr_type="Company", measurables=[self._row(current_value=2)])
		for name in (broken.name, fine.name):
			frappe.db.set_value("OKR", name, "progress", 90, update_modified=False)
		original = OKR.refresh_progress

		def refresh_or_fail(doc, *args, **kwargs):
			if doc.name == broken.name:
				raise frappe.ValidationError("broken data")
			return original(doc, *args, **kwargs)

		with patch.object(OKR, "refresh_progress", refresh_or_fail):
			execute()

		self.assertEqual(frappe.db.get_value("OKR", broken.name, "progress"), 90)
		self.assertEqual(round(frappe.db.get_value("OKR", fine.name, "progress")), 20)
		self.assertTrue(frappe.db.exists("Error Log", {"method": f"recalculate_okr_progress: {broken.name}"}))

	# Key results drive the OKR (#2365).

	def test_progress_counts_own_key_results_and_unlinked_child_okrs_once(self):
		self._set_levels()
		parent = self._okr(
			"Parent", okr_type="Company", measurables=[self._row(current_value=5), self._row()]
		)
		self._okr(
			"Linked",
			okr_type="Company",
			parent_okr=parent.name,
			parent_kra="Company KR||1",
			measurables=[self._row(current_value=2)],
		)
		self._okr(
			"Loose", okr_type="Company", parent_okr=parent.name, measurables=[self._row(current_value=8)]
		)

		parent.reload()
		# Rows 50 and 20 (fed by Linked), and Loose (80); Linked is not counted a second time
		self.assertEqual(round(parent.progress), 50)

	def test_confidence_is_the_average_of_key_results_and_unlinked_child_okrs(self):
		self._set_levels()
		parent = self._okr(
			"Parent", okr_type="Company", measurables=[self._row(confidence=60), self._row(confidence=80)]
		)
		self.assertEqual(parent.confidence_level, 70)

		self._okr("Loose", okr_type="Company", parent_okr=parent.name, measurables=[self._row(confidence=40)])
		parent.reload()
		self.assertEqual(parent.confidence_level, 60)

	def test_okr_without_key_results_or_children_has_no_confidence(self):
		okr = self._okr("Empty", okr_type="Company")
		self.assertFalse(okr.confidence_level)

	def test_new_key_result_starts_with_70_percent_confidence(self):
		okr = self._okr("Default", okr_type="Company", measurables=[self._row()])
		self.assertEqual(okr.measurables[0].confidence, 70)

	def test_key_result_confidence_is_1_to_100_percent(self):
		with self.assertRaises(frappe.ValidationError):
			self._okr("Zero", okr_type="Company", measurables=[self._row(confidence=0)])
		self._okr("One", okr_type="Company", measurables=[self._row(confidence=1)])

	def test_key_result_fed_by_child_okrs_takes_their_progress_and_confidence(self):
		self._set_levels()
		parent = self._okr("Parent", okr_type="Company", measurables=[self._row(confidence=90)])
		for confidence in (40, 60):
			self._okr(
				f"Child {confidence}",
				okr_type="Company",
				parent_okr=parent.name,
				parent_kra="Company KR",
				measurables=[self._row(current_value=5, confidence=confidence)],
			)

		parent.reload()
		self.assertEqual(round(parent.measurables[0].percent_complete), 50)
		self.assertEqual(parent.measurables[0].confidence, 50)
		self.assertEqual(parent.confidence_level, 50)

	def test_okr_has_no_risk_status_and_calculated_confidence(self):
		meta = frappe.get_meta("OKR")
		self.assertFalse(meta.has_field("risk_status"))
		self.assertTrue(meta.get_field("confidence_level").read_only)

	def test_patch_gives_key_results_the_okr_confidence_and_drops_the_double_count(self):
		from phamos.patches.v1_0.key_result_confidence import execute

		self._set_levels()
		parent = self._okr(
			"Parent", okr_type="Company", measurables=[self._row(current_value=5), self._row()]
		)
		child = self._okr(
			"Child",
			okr_type="Company",
			parent_okr=parent.name,
			parent_kra="Company KR||1",
			measurables=[self._row(current_value=2)],
		)
		# Data from before #2365: a typed OKR confidence, rows without one, progress with the double count
		for name, confidence in ((parent.name, 60), (child.name, 40)):
			frappe.db.set_value("OKR", name, "confidence_level", confidence, update_modified=False)
			frappe.db.set_value("Measurable", {"parent": name}, "confidence", 0, update_modified=False)
		frappe.db.set_value("OKR", parent.name, "progress", 30, update_modified=False)

		execute()

		parent.reload()
		self.assertEqual(parent.measurables[0].confidence, 60)
		# Row 2 is fed by Child, so it takes Child's confidence
		self.assertEqual(parent.measurables[1].confidence, 40)
		self.assertEqual(frappe.db.get_value("OKR", child.name, "confidence_level"), 40)
		self.assertEqual(parent.confidence_level, 50)
		# Rows 50 and 20; Child counts only through row 2
		self.assertEqual(round(parent.progress), 35)

	# Target dates are required (#2364).

	def test_okr_cannot_be_saved_without_a_target_date(self):
		self._set_levels()
		okr = frappe.get_doc(
			{"doctype": "OKR", "title": "No date", "okr_type": "User", "specific_okr_type": "Administrator"}
		)
		with self.assertRaises(frappe.MandatoryError) as error:
			okr.insert()
		# Only the date is missing: OKR Type is set, so the error is about target_date
		self.assertIn("target_date", str(error.exception))
		self.assertNotIn("okr_type", str(error.exception))

	def test_key_result_row_without_a_date_takes_the_okr_date(self):
		okr = self._okr("Rows", okr_type="Company", measurables=[self._row()])
		self.assertEqual(getdate(okr.measurables[0].time_bound), getdate(okr.target_date))

		okr.target_date = None
		with self.assertRaises(frappe.MandatoryError):
			okr.save()

	def test_patch_backfills_the_target_dates(self):
		from phamos.patches.v1_0.backfill_okr_target_dates import execute

		self._set_levels()
		top = self._okr("Top", okr_type="Company", measurables=[self._row()])
		middle = self._okr("Middle", okr_type="Company", parent_okr=top.name)
		bottom = self._okr("Bottom", okr_type="Company", parent_okr=middle.name)
		alone = self._okr("Alone", okr_type="Company")
		# Data from before #2364: OKRs and a key result row without a date
		for name in (middle.name, bottom.name, alone.name):
			frappe.db.set_value("OKR", name, "target_date", None, update_modified=False)
		frappe.db.set_value("Measurable", top.measurables[0].name, "time_bound", None, update_modified=False)
		modified = frappe.db.get_value("OKR", bottom.name, "modified")

		execute()

		top_date = getdate(top.target_date)
		self.assertEqual(getdate(frappe.db.get_value("OKR", middle.name, "target_date")), top_date)
		self.assertEqual(getdate(frappe.db.get_value("OKR", bottom.name, "target_date")), top_date)
		row_date = frappe.db.get_value("Measurable", top.measurables[0].name, "time_bound")
		self.assertEqual(getdate(row_date), top_date)
		self.assertIsNone(frappe.db.get_value("OKR", alone.name, "target_date"))
		self.assertEqual(frappe.db.get_value("OKR", bottom.name, "modified"), modified)

	# Allow past dates switch in OKR Setting (#2372).

	def _allow_past_dates(self, allow):
		frappe.db.set_single_value("OKR Setting", "allow_past_dates", 1 if allow else 0)

	def test_new_okr_cannot_be_due_in_the_past(self):
		self._allow_past_dates(False)
		with self.assertRaises(frappe.ValidationError):
			self._okr("Past", target_date=add_days(nowdate(), -1))
		self._okr("Today", target_date=nowdate())

	def test_new_okr_cannot_have_a_key_result_due_in_the_past(self):
		self._allow_past_dates(False)
		with self.assertRaises(frappe.ValidationError):
			self._okr("Past row", measurables=[self._row(time_bound=add_days(nowdate(), -1))])

	def test_existing_okr_can_be_moved_to_a_past_date(self):
		self._allow_past_dates(False)
		okr = self._okr("Existing", measurables=[self._row()])
		okr.target_date = add_days(nowdate(), -1)
		okr.measurables[0].time_bound = add_days(nowdate(), -1)
		okr.save()

	def test_new_key_result_on_an_existing_okr_cannot_be_due_in_the_past(self):
		self._allow_past_dates(False)
		okr = self._okr("Existing", measurables=[self._row()])
		okr.append("measurables", self._row(time_bound=add_days(nowdate(), -1)))
		with self.assertRaises(frappe.ValidationError):
			okr.save()

	def test_allow_past_dates_lets_a_past_okr_tree_be_created(self):
		self._set_levels()
		self._allow_past_dates(True)
		past = add_days(nowdate(), -30)
		parent = self._okr(
			"Past parent", okr_type="Company", target_date=past, measurables=[self._row(time_bound=past)]
		)
		row_kr = parent.measurables[0].metric_name
		child = self._okr(
			"Past child", okr_type="Company", target_date=past, parent_okr=parent.name, parent_kra=row_kr
		)
		self.assertEqual(child.parent_okr, parent.name)

		names = [row[0] for row in parent_okr_query("OKR", "", "name", 0, 500, {})]
		self.assertIn(parent.name, names)
		values = [o["value"] for o in get_parent_kr_options(parent.name)]
		self.assertIn(row_kr, values)

	def test_allow_past_dates_keeps_the_level_rule(self):
		self._set_levels()
		self._allow_past_dates(True)
		past = add_days(nowdate(), -30)
		user_okr = self._okr("User parent", okr_type="User", target_date=past)
		with self.assertRaises(frappe.ValidationError):
			self._okr("Company child", okr_type="Company", target_date=past, parent_okr=user_okr.name)

	# Create Child OKR: Parent KR first, title and responsible person (#2390).

	def test_parent_kr_options_include_the_title_of_the_key_result(self):
		self._set_levels()
		parent = self._okr(
			"Parent", okr_type="Company", measurables=[self._row(kr_title="Win customers"), self._row()]
		)
		self.assertEqual(
			get_parent_kr_options(parent.name),
			[
				{"value": "Company KR||0", "label": "Company KR — Win customers", "title": "Win customers"},
				{"value": "Company KR||1", "label": "Company KR", "title": ""},
			],
		)

	def test_child_okr_options_list_the_open_key_results(self):
		self._set_levels()
		self._allow_past_dates(False)
		parent = self._okr(
			"Parent", okr_type="Company", measurables=[self._row(kr_title="Past"), self._row(kr_title="Open")]
		)
		frappe.db.set_value("Measurable", parent.measurables[0].name, "time_bound", add_days(nowdate(), -1))

		options = get_child_okr_options(parent.name)

		self.assertIsNone(options["problem"])
		self.assertEqual([o["title"] for o in options["parent_krs"]], ["Open"])

	def test_child_okr_options_give_the_reason_for_a_past_due_parent(self):
		self._allow_past_dates(False)
		parent = self._past_okr("Past parent")
		due = frappe.format(add_days(nowdate(), -1), "Date")
		self.assertEqual(
			get_child_okr_options(parent.name)["problem"],
			f"This OKR was due on <strong>{due}</strong>. A child OKR needs a parent that is due today or later.",
		)

		self._allow_past_dates(True)
		self.assertIsNone(get_child_okr_options(parent.name)["problem"])

	def test_child_okr_options_need_read_access_on_the_okr(self):
		parent = self._okr("Parent")
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			get_child_okr_options(parent.name)

	def test_only_an_okr_of_a_person_gets_an_empty_responsible_person_filled(self):
		okr = self._okr("Mine", okr_type="User", specific_okr_type="Guest")
		self.assertEqual(okr.responsible_person, "Guest")

		okr.responsible_person = "Administrator"
		okr.save()
		self.assertEqual(okr.responsible_person, "Administrator")

		department_okr = self._okr("Ours", okr_type="Department", specific_okr_type=any_department())
		self.assertFalse(department_okr.responsible_person)

	# Own Current Value or child OKRs, chosen per key result (#2391).

	def _fed_parent(self, parent_row=None, child_row=None):
		"""A parent whose only key result is fed by one child: the child is at 20 % with confidence 40."""
		self._set_levels()
		parent = self._okr(
			"Parent",
			okr_type="Company",
			measurables=[self._row(current_value=9, confidence=90, **(parent_row or {}))],
		)
		child = self._okr(
			"Child",
			okr_type="Company",
			parent_okr=parent.name,
			parent_kra="Company KR",
			measurables=[self._row(current_value=2, confidence=40, **(child_row or {}))],
		)
		parent.reload()
		return parent, child

	def _override(self, okr, on=1):
		okr.measurables[0].override_child_progress = on
		okr.save()
		okr.reload()

	def _values(self, okr):
		"""(%, Confidence) of the first key result, then (Progress, Confidence) of the OKR, as stored."""
		okr.reload()
		row = okr.measurables[0]
		values = (row.percent_complete, row.confidence, okr.progress, okr.confidence_level)
		return tuple(round(value) for value in values)

	def _fed(self, okr):
		return frappe.get_all(
			"Measurable", filters={"parent": okr.name}, pluck="fed_by_child_okrs", order_by="idx asc"
		)

	def test_override_lets_the_current_value_set_the_progress(self):
		parent, _child = self._fed_parent()
		self.assertEqual(self._values(parent), (20, 40, 20, 40))

		parent.measurables[0].confidence = 80
		self._override(parent)
		# The child still feeds this key result, so it does not count a second time
		self.assertEqual(self._values(parent), (90, 80, 90, 80))

		self._override(parent, on=0)
		self.assertEqual(self._values(parent), (20, 40, 20, 40))
		self.assertEqual(parent.measurables[0].current_value, 9)

	def test_saving_or_deleting_a_child_leaves_an_overridden_key_result_unchanged(self):
		parent, child = self._fed_parent()
		parent.measurables[0].confidence = 80
		self._override(parent)

		child.measurables[0].current_value = 5
		child.measurables[0].confidence = 10
		child.save()
		self.assertEqual(self._values(parent), (90, 80, 90, 80))

		child.delete()
		self.assertEqual(self._values(parent), (90, 80, 90, 80))

	def test_a_key_result_that_loses_its_last_child_loses_its_override(self):
		parent, child = self._fed_parent()
		parent.measurables[0].confidence = 80
		self._override(parent)

		child.parent_kra = ""
		child.save()
		parent.reload()
		self.assertEqual((self._fed(parent), parent.measurables[0].override_child_progress), ([0], 0))

		# Linked again, the child feeds the key result
		child.parent_kra = "Company KR"
		child.save()
		self.assertEqual(self._values(parent), (20, 40, 20, 40))

	def test_overridden_key_result_needs_a_confidence_of_1_to_100_percent(self):
		parent, _child = self._fed_parent()
		self._override(parent)
		parent.measurables[0].confidence = 101
		with self.assertRaises(frappe.ValidationError):
			parent.save()

	def test_fed_flag_follows_a_child_that_is_linked_moved_and_deleted(self):
		self._set_levels()
		parent = self._okr("Parent", okr_type="Company", measurables=[self._row(), self._row()])
		other = self._okr("Other", okr_type="Company", measurables=[self._row()])
		self.assertEqual(self._fed(parent), [0, 0])

		child = self._okr("Child", okr_type="Company", parent_okr=parent.name)
		self.assertEqual(self._fed(parent), [0, 0])
		child.parent_kra = "Company KR||0"
		child.save()
		self.assertEqual(self._fed(parent), [1, 0])
		child.parent_kra = "Company KR||1"
		child.save()
		self.assertEqual(self._fed(parent), [0, 1])

		child.parent_okr, child.parent_kra = other.name, "Company KR"
		child.save()
		self.assertEqual((self._fed(parent), self._fed(other)), ([0, 0], [1]))

		child.delete()
		self.assertEqual(self._fed(other), [0])

	def test_a_child_without_key_results_feeds_its_parent_key_result(self):
		self._set_levels()
		parent = self._okr("Parent", okr_type="Company", measurables=[self._row()])
		self._okr("Empty child", okr_type="Company", parent_okr=parent.name, parent_kra="Company KR")
		self.assertEqual(self._fed(parent), [1])

	def test_fed_flag_and_progress_stay_on_the_row_when_rows_are_added_moved_or_removed(self):
		parent, child = self._fed_parent(parent_row={"kr_title": "Revenue"})

		def state():
			parent.reload()
			return [(r.kr_title, r.fed_by_child_okrs, round(r.percent_complete)) for r in parent.measurables]

		parent.append("measurables", self._row(kr_title="Margin", current_value=7))
		parent.save()
		self.assertEqual(state(), [("Revenue", 1, 20), ("Margin", 0, 70)])

		parent.measurables = [parent.measurables[1], parent.measurables[0]]
		for idx, row in enumerate(parent.measurables, 1):
			row.idx = idx
		parent.save()
		self.assertEqual(state(), [("Margin", 0, 70), ("Revenue", 1, 20)])
		self.assertEqual(round(parent.progress), 45)

		parent.remove(parent.measurables[0])
		parent.save()
		self.assertEqual(state(), [("Revenue", 1, 20)])

		parent.append("measurables", self._row(kr_title="New", current_value=3))
		parent.remove(parent.measurables[0])
		parent.save()
		# The child lost its key result: it counts on its own
		self.assertEqual(state(), [("New", 0, 30)])
		self.assertEqual(round(parent.progress), 25)
		self.assertFalse(frappe.db.get_value("OKR", child.name, "parent_kra"))

	def test_fed_flag_cannot_be_set_by_the_user(self):
		okr = self._okr("Own", okr_type="Company", measurables=[self._row(fed_by_child_okrs=1)])
		self.assertEqual(self._fed(okr), [0])

	def test_check_in_accepts_an_overridden_key_result_and_refuses_a_calculated_one(self):
		parent, _child = self._fed_parent()
		row = {"name": parent.measurables[0].name, "current_value": 6, "confidence": 60, "notes": ""}
		with self.assertRaisesRegex(frappe.ValidationError, "is calculated from its child OKRs"):
			check_in(parent.name, [row])
		self.assertEqual(self._comments(parent), [])

		self._override(parent)
		check_in(parent.name, [row])

		self.assertEqual(self._values(parent), (60, 60, 60, 60))
		self.assertEqual(str(parent.measurables[0].last_check_in), nowdate())
		self.assertIn("value 9 → 6 (60 %), confidence 40 → 60 %", self._comments(parent)[0])
		self.assertFalse(get_status_update_rows(parent.name)[0]["calculated"])

	def test_check_in_saves_a_changed_ref_link_and_writes_it_to_the_comment(self):
		okr = self._okr(
			"Links", okr_type="Company", measurables=[self._row(ref_link="https://old.example.com")]
		)
		name = okr.measurables[0].name
		row = {"name": name, "current_value": 0, "confidence": 70, "notes": ""}

		# Without a ref link in the update, the stored one stays
		check_in(okr.name, [row])
		self.assertEqual(self._comments(okr), [])
		self.assertEqual(get_status_update_rows(okr.name)[0]["ref_link"], "https://old.example.com")

		check_in(okr.name, [{**row, "ref_link": " https://new.example.com/r?a=1&b=2 "}])

		okr.reload()
		self.assertEqual(okr.measurables[0].ref_link, "https://new.example.com/r?a=1&b=2")
		self.assertEqual(str(okr.measurables[0].last_check_in), nowdate())
		comments = self._comments(okr)
		self.assertEqual(len(comments), 1)
		self.assertIn('href="https://new.example.com/r?a=1&amp;b=2"', comments[0])
		self.assertIn('rel="noopener noreferrer"', comments[0])

	def test_the_comment_links_only_web_addresses(self):
		for ref_link in (
			"javascript:alert(1)",
			"data:text/html,x",
			"Report in the drive",
			"https://a.example.com x",
			'https://a.example.com/"onmouseover="alert(1)',
			"<img src=x onerror=alert(1)>",
		):
			with self.subTest(ref_link=ref_link):
				okr = self._okr("Links", okr_type="Company", measurables=[self._row()])
				row = {"name": okr.measurables[0].name, "current_value": 0, "confidence": 70, "notes": ""}
				check_in(okr.name, [{**row, "ref_link": ref_link}])
				comment = self._comments(okr)[0]
				self.assertIn("Ref Link: ", comment)
				self.assertNotIn("<a ", comment)
				self.assertNotIn("<img", comment)

	def test_responsible_person_changes_the_ref_link_but_not_the_override(self):
		owner = self._employee_user("okr-owner@example.com")
		parent, _child = self._fed_parent()
		parent.db_set("responsible_person", owner)
		name = parent.measurables[0].name
		update = {
			"name": name,
			"current_value": 6,
			"confidence": 60,
			"notes": "",
			"ref_link": "https://example.com",
			"override_child_progress": 1,
		}

		frappe.set_user(owner)
		with self.assertRaisesRegex(frappe.ValidationError, "is calculated from its child OKRs"):
			check_in(parent.name, [update])
		frappe.set_user("Administrator")
		self._override(parent)
		frappe.set_user(owner)
		check_in(parent.name, [{**update, "override_child_progress": 0}])
		frappe.set_user("Administrator")

		parent.reload()
		self.assertEqual(parent.measurables[0].ref_link, "https://example.com")
		self.assertEqual(parent.measurables[0].override_child_progress, 1)

	def test_patch_sets_the_fed_flag_and_changes_no_progress(self):
		from phamos.patches.v1_0.mark_key_results_fed_by_child_okrs import execute

		parent, child = self._fed_parent()
		# Data from before #2391: no flags. Progress is stale, and the patch leaves it alone
		frappe.db.set_value(
			"Measurable", parent.measurables[0].name, "fed_by_child_okrs", 0, update_modified=False
		)
		frappe.db.set_value("OKR", parent.name, "progress", 33, update_modified=False)
		modified = frappe.db.get_value("OKR", parent.name, "modified")

		for _run in range(2):
			execute()
			self.assertEqual((self._fed(parent), self._fed(child)), ([1], [0]))

		parent.reload()
		self.assertEqual(parent.progress, 33)
		self.assertEqual(parent.modified, modified)
		self.assertEqual(parent.measurables[0].override_child_progress, 0)

	def test_fed_flag_patch_skips_an_okr_that_fails_and_logs_it(self):
		from unittest.mock import patch

		from phamos.okr_addon.doctype.okr.okr import OKR
		from phamos.patches.v1_0.mark_key_results_fed_by_child_okrs import execute

		broken, _child = self._fed_parent()
		fine, _child = self._fed_parent()
		for okr in (broken, fine):
			frappe.db.set_value("Measurable", {"parent": okr.name}, "fed_by_child_okrs", 0)
		original = OKR.child_okrs_by_row

		def split_or_fail(doc):
			if doc.name == broken.name:
				raise frappe.ValidationError("broken data")
			return original(doc)

		with patch.object(OKR, "child_okrs_by_row", split_or_fail):
			execute()

		self.assertEqual((self._fed(broken), self._fed(fine)), ([0], [1]))
		self.assertTrue(
			frappe.db.exists("Error Log", {"method": f"mark_key_results_fed_by_child_okrs: {broken.name}"})
		)

	def tearDown(self):
		"""Clean up test data after each test."""
		frappe.set_user("Administrator")
		frappe.db.rollback()
		clear_okr_meta()


class TestKeyResultRowLayout(FrappeTestCase):
	"""Key result rows (Measurable) as asked in #2309, 2026-12-11."""

	def setUp(self):
		make_okr_type_fields_optional()
		self.meta = frappe.get_meta("Measurable")

	def tearDown(self):
		frappe.db.rollback()
		clear_okr_meta()

	def test_percent_complete_is_read_only_next_to_current_value(self):
		percent = self.meta.get_field("percent_complete")
		self.assertTrue(percent.read_only)
		order = [f.fieldname for f in self.meta.fields]
		# Right column of Progress Tracking, after Ref Link and the column break
		self.assertEqual(
			order[order.index("current_value") : order.index("percent_complete") + 1],
			["current_value", "ref_link", "column_break_grvw", "percent_complete"],
		)

	def test_target_date_is_in_key_result_details(self):
		self.assertEqual(self.meta.get_field("measurement_section").label, "Key Result Details")
		order = [f.fieldname for f in self.meta.fields]
		self.assertLess(order.index("time_bound"), order.index("progress_tracking_section"))
		self.assertIsNone(self.meta.get_field("confidence_and_time_management_section"))

	def test_field_texts(self):
		self.assertEqual(
			self.meta.get_field("ref_link").description,
			"Link to source where progress data is captured e.g. report etc.",
		)
		okr = frappe.get_meta("OKR")
		self.assertEqual(
			okr.get_field("parent_kra").description,
			"Optional: Link this OKR to a Parent KR (Key Result of the Parent OKR).",
		)
		self.assertFalse(okr.has_field("progress_source"))

	def test_ref_link_is_one_line(self):
		ref_link = self.meta.get_field("ref_link")
		self.assertEqual(ref_link.fieldtype, "Data")
		self.assertEqual(ref_link.length, 1000)

	def test_measurable_result_is_a_text_below_the_kr_title(self):
		field = self.meta.get_field("measurable_result")
		self.assertEqual((field.label, field.fieldtype, field.reqd), ("Measurable Result", "Text", 0))
		order = [f.fieldname for f in self.meta.fields]
		self.assertEqual(order[order.index("kr_title") + 1], "measurable_result")

	def test_override_is_off_by_default(self):
		override = self.meta.get_field("override_child_progress")
		self.assertEqual(override.label, "Override progress update from Child OKR")
		self.assertEqual(override.default, "0")
		self.assertTrue(self.meta.get_field("fed_by_child_okrs").hidden)

	def test_grid_columns(self):
		grid = [f.fieldname for f in self.meta.fields if f.in_list_view]
		self.assertEqual(
			grid,
			[
				"kr_title",
				"baseline_value",
				"committed_target",
				"stretch_target",
				"time_bound",
				"current_value",
				"percent_complete",
			],
		)
		self.assertLessEqual(sum(f.columns for f in self.meta.fields if f.in_list_view), 10)

	def test_baseline_defaults_to_zero(self):
		okr = frappe.get_doc(
			{
				"doctype": "OKR",
				"title": "Baseline default",
				"target_date": add_days(nowdate(), 30),
				"measurables": [{"kr_title": "No baseline", "committed_target": 10}],
			}
		).insert()
		self.assertEqual(okr.measurables[0].baseline_value, 0)


class TestOKRFormScript(FrappeTestCase):
	"""okr.js holds no dead code: each function once, no unused helpers, no debug logs (#2393)."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.script = (Path(__file__).parent / "okr.js").read_text(encoding="utf-8")

	def test_each_function_is_defined_once(self):
		names = re.findall(r"^function (\w+)\(", self.script, re.MULTILINE)
		duplicates = sorted({name for name in names if names.count(name) > 1})
		self.assertEqual(duplicates, [])

	def test_unused_helpers_are_gone(self):
		for name in (
			"addMarketStandardFeatures",
			"addRiskIndicators",
			"addPerformanceMetrics",
			"addCollaborationFeatures",
			"addComment",
		):
			self.assertIsNone(re.search(rf"\b{name}\b", self.script), name)

	def test_achievement_badge_stays(self):
		# The badge shows in read mode, for users without write access
		self.assertIn("addAchievementBadges(frm);", self.script)

	def test_no_debug_logs(self):
		self.assertNotIn("console.log", self.script)
