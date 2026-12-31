# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Mark on entries outside the working day in the Developer Action Panel (phamos/phamos#371)."""

import frappe
from frappe.utils import nowdate

from phamos.patches.v1_0 import set_working_day_defaults
from phamos.phamos import working_day
from phamos.phamos.page.dev_action_panel import dev_action_panel as dap
from phamos.phamos.page.dev_action_panel.test_dev_action_panel import USER, _DapTestCase
from phamos.tests.test_personal_checkin import _ensure_employee, _ensure_user

SETTINGS = "phamos Settings"
FIELDS = ("working_day_start", "working_day_end")
OTHER_USER = "dap-outside-day@example.com"
DAY = "2026-06-10"
# A zone without daylight saving time, so the shifted times below hold on every day.
SITE_ZONE = "Asia/Kolkata"


class _WorkingDayTestCase(_DapTestCase):
	def setUp(self):
		super().setUp()
		self.site_zone = frappe.db.get_single_value("System Settings", "time_zone")
		frappe.db.set_single_value("System Settings", "time_zone", SITE_ZONE)
		self._forget_cached_settings()
		self.addCleanup(self._forget_cached_settings)
		frappe.db.set_value("User", USER, "time_zone", SITE_ZONE)
		self._set_day("08:00:00", "18:00:00")

	def _forget_cached_settings(self):
		"""The values read in this transaction must not outlive its rollback."""
		frappe.clear_document_cache("System Settings", "System Settings")
		if hasattr(frappe.local, "system_settings"):
			del frappe.local.system_settings
		for doctype in ("System Settings", SETTINGS):
			frappe.db.value_cache.pop(doctype, None)

	def _set_day(self, start, end):
		for field, value in zip(FIELDS, (start, end), strict=True):
			frappe.db.set_single_value(SETTINGS, field, value)

	def _drop_stored_day(self):
		"""A site whose phamos Settings were last saved before the fields existed."""
		frappe.db.delete("Singles", {"doctype": SETTINGS, "field": ["in", FIELDS]})
		frappe.db.value_cache.pop(SETTINGS, None)

	def _outside(self, from_time, to_time, day=DAY):
		frappe.set_user(USER)
		try:
			return working_day.outside_working_day(
				f"{day} {from_time}", to_time and (to_time if " " in to_time else f"{day} {to_time}")
			)
		finally:
			frappe.set_user("Administrator")


class TestOutsideWorkingDay(_WorkingDayTestCase):
	def test_inside_and_outside(self):
		for from_time, to_time, expected in (
			("08:00:00", "18:00:00", False),  # exactly the working day
			("09:00:00", "12:00:00", False),
			("07:59:00", "09:00:00", True),  # starts too early
			("17:00:00", "18:01:00", True),  # runs over
			("19:00:00", "20:00:00", True),
			("18:00:00", "18:30:00", True),
			("16:00:00", "2026-06-11 09:00:00", True),  # over night
			("17:00:00", "18:00:40", False),  # shown as 18:00
			("10:00:00", None, False),  # running, counts by its start
			("18:00:00", None, True),
		):
			with self.subTest(from_time=from_time, to_time=to_time):
				self.assertIs(self._outside(from_time, to_time), expected)

	def test_entry_without_times_is_not_marked(self):
		self.assertFalse(working_day.outside_working_day(None, None))

	def test_working_day_of_the_settings_counts(self):
		self._set_day("06:00:00", "14:00:00")
		self.assertFalse(self._outside("06:30:00", "07:30:00"))
		self.assertTrue(self._outside("13:00:00", "15:00:00"))

	def test_time_zone_of_the_user_counts(self):
		# 09:00 to 10:00 in Kolkata (+05:30) is 05:30 to 06:30 in Berlin in summer (+02:00).
		self.assertFalse(self._outside("09:00:00", "10:00:00"))
		frappe.db.set_value("User", USER, "time_zone", "Europe/Berlin")
		self.assertTrue(self._outside("09:00:00", "10:00:00"))
		# 20:00 to 21:00 in Kolkata is 16:30 to 17:30 in Berlin.
		self.assertFalse(self._outside("20:00:00", "21:00:00"))

	def test_midnight_as_start_is_not_taken_for_empty(self):
		self._set_day("00:00:00", "18:00:00")
		self.assertFalse(self._outside("03:00:00", "04:00:00"))


class TestWorkingDaySettings(_WorkingDayTestCase):
	def test_fields_without_a_stored_value_use_the_defaults(self):
		self._drop_stored_day()
		self.assertEqual(working_day.working_day_label(), {"start": "08:00", "end": "18:00"})

	def test_emptied_fields_use_the_defaults(self):
		settings = frappe.get_doc(SETTINGS)
		settings.working_day_start = settings.working_day_end = ""
		settings.flags.ignore_mandatory = settings.flags.ignore_links = True
		settings.save(ignore_permissions=True)
		self.assertEqual(working_day.working_day_label(), {"start": "08:00", "end": "18:00"})

	def test_patch_fills_only_what_is_missing(self):
		self._drop_stored_day()
		frappe.db.set_single_value(SETTINGS, "working_day_start", "07:30:00")
		set_working_day_defaults.execute()
		set_working_day_defaults.execute()  # safe to run twice
		stored = dict(
			frappe.db.sql(
				"select field, value from `tabSingles` where doctype = %s and field in %s", (SETTINGS, FIELDS)
			)
		)
		self.assertEqual(stored, {"working_day_start": "07:30:00", "working_day_end": "18:00:00"})

	def test_start_must_be_before_end(self):
		settings = frappe.get_doc(SETTINGS)
		for start, end in (("18:00:00", "08:00:00"), ("09:00:00", "09:00:00"), ("19:00:00", None)):
			with self.subTest(start=start, end=end):
				settings.working_day_start, settings.working_day_end = start, end
				self.assertRaises(frappe.ValidationError, settings.validate_working_day)
		settings.working_day_start, settings.working_day_end = "9:30:00", "17:00:00"
		settings.validate_working_day()


class TestPanelOutsideWorkingDay(_WorkingDayTestCase):
	def _record(self, employee, from_time, to_time):
		"""A Timesheet Record of today, written without its submit logic: only the times matter here."""
		doc = frappe.new_doc("Timesheet Record")
		doc.update(
			{
				"name": f"TR-371-{frappe.generate_hash(length=8)}",
				"employee": employee,
				"from_time": f"{nowdate()} {from_time}",
				"to_time": f"{nowdate()} {to_time}",
				"actual_time": 3600,
			}
		)
		doc.db_insert()

	def _timesheet(self, employee, from_time, to_time):
		doc = frappe.new_doc("Timesheet")
		doc.update(
			{"name": f"TS-371-{frappe.generate_hash(length=8)}", "employee": employee, "start_date": DAY}
		)
		doc.db_insert()
		log = frappe.new_doc("Timesheet Detail", parent_doc=doc, parentfield="time_logs")
		log.update({"parent": doc.name, "parenttype": "Timesheet", "idx": 1, "hours": 1})
		log.update({"from_time": f"{DAY} {from_time}", "to_time": f"{DAY} {to_time}"})
		log.db_insert()
		return doc.name

	def _other_employee(self):
		_ensure_user(OTHER_USER)
		return _ensure_employee(OTHER_USER)

	def test_share_counts_only_my_entries(self):
		self._record(self.employee, "09:00:00", "10:00:00")
		self._record(self.employee, "10:00:00", "11:00:00")
		self._record(self.employee, "11:00:00", "12:00:00")
		self._record(self.employee, "19:00:00", "20:00:00")
		for _i in range(4):
			self._record(self._other_employee(), "20:00:00", "21:00:00")
		stats = self._as_user(dap.get_time_stats)
		self.assertEqual(stats["today"]["outside_working_day"], 25)
		self.assertEqual(stats["working_day"], {"start": "08:00", "end": "18:00"})

	def test_no_entries_no_share(self):
		self.assertEqual(self._as_user(dap.get_time_stats)["today"]["outside_working_day"], 0)

	def test_user_without_employee_gets_an_empty_share(self):
		stats = dap._empty_stats()
		self.assertEqual(stats["month"]["outside_working_day"], 0)
		self.assertEqual(stats["working_day"]["start"], "08:00")

	def test_mark_in_my_timesheets(self):
		inside = self._timesheet(self.employee, "09:00:00", "10:00:00")
		outside = self._timesheet(self.employee, "17:30:00", "18:30:00")
		foreign = self._timesheet(self._other_employee(), "19:00:00", "20:00:00")
		answer = self._as_user(dap.get_my_timesheets, from_date=DAY, to_date=DAY)
		marks = {row["name"]: row["outside_working_day"] for row in answer["timesheets"]}
		self.assertEqual(marks, {inside: False, outside: True})
		self.assertNotIn(foreign, marks)
		self.assertEqual(answer["working_day"], {"start": "08:00", "end": "18:00"})

	def test_mark_is_stored_nowhere(self):
		"""Nobody else may read who worked outside the day, so no document has a field for it."""
		for doctype in ("Timesheet Record", "Timesheet", "Timesheet Detail"):
			names = [df.fieldname for df in frappe.get_meta(doctype).fields]
			self.assertFalse([name for name in names if "working_day" in name], doctype)
