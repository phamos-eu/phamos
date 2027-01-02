# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Activity Type from the fallback in Phamos Settings (phamos/phamos#2409).

1. Every new Timesheet Record gets the Fallback Activity Type; no entry point reads the Employee's
   default or an activity type sent by a client.
2. On submit an empty or disabled Activity Type becomes the fallback, so old drafts go through.
3. A missing or disabled fallback is an error that names Phamos Settings → Timesheet Settings.
4. The patch enables (or creates) "Execution" and sets it, only when no fallback is set.
5. A disabled Working Mode is refused when it is set or changed.

Commits are patched out, so every test rolls back.
"""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.events import project as project_events
from phamos.patches.v1_0 import set_fallback_activity_type as fallback_patch
from phamos.phamos.doctype.working_mode.test_working_mode import WORKING_MODE, ensure_working_mode
from phamos.phamos.page.dev_action_panel import dev_action_panel as dap
from phamos.phamos.page.project_action_panel import project_action_panel as pap
from phamos.phamos.timesheet_utils import get_fallback_activity_type
from phamos.setup import timesheet_activity_type as setup
from phamos.tests.test_personal_checkin import _ensure_employee, _ensure_user

USER = "fat-employee@example.com"
SETTINGS = "phamos Settings"
FIELD = "fallback_activity_type"
OTHER_TYPE = "FAT Employee Default"  # the Employee's own default, which must no longer be read


def _activity_type(name, disabled=0):
	if not frappe.db.exists("Activity Type", name):
		frappe.get_doc({"doctype": "Activity Type", "activity_type": name}).insert(ignore_permissions=True)
	frappe.db.set_value("Activity Type", name, "disabled", disabled)
	return name


class _FallbackTestCase(FrappeTestCase):
	def setUp(self):
		for target in ("frappe.db.commit", "frappe.desk.form.assign_to.notify_assignment"):
			patcher = patch(target)
			patcher.start()
			self.addCleanup(patcher.stop)
		frappe.set_user("Administrator")
		_ensure_user(USER)
		self.employee = _ensure_employee(USER)
		_ensure_user(USER)  # the Employee role stays only on a user with an Employee record
		frappe.db.set_value("Employee", self.employee, "activity_type", _activity_type(OTHER_TYPE))
		self.fallback = setup.ensure_fallback_activity_type()
		ensure_working_mode()
		self.project = (
			frappe.get_doc(
				{
					"doctype": "Project",
					"project_name": f"FAT project {frappe.generate_hash(length=5)}",
					"status": "Open",
					"custom_is_internal_project": 1,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _record(self, **overrides):
		values = {
			"doctype": "Timesheet Record",
			"project": self.project,
			"employee": self.employee,
			"goal": "Write the weekly report",
			"expected_time": 3600,
			"from_time": "2026-05-10 09:00:00",
			"to_time": "2026-05-10 10:00:00",
			"actual_time": 3600,
			"working_mode": WORKING_MODE,
			"result": "Report written",
		}
		values.update(overrides)
		doc = frappe.get_doc(values)
		doc.append("item", {"from_time": values["from_time"], "to_time": values["to_time"], "duration": 3600})
		return doc

	def _activity(self, name):
		return frappe.db.get_value("Timesheet Record", name, "activity_type")

	def _as_user(self, fn, *args, **kwargs):
		frappe.set_user(USER)
		try:
			return fn(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")


class TestFallbackOnTheRecord(_FallbackTestCase):
	def test_the_helper_returns_the_enabled_fallback(self):
		self.assertTrue(self.fallback)
		self.assertEqual(get_fallback_activity_type(), self.fallback)
		self.assertEqual(get_fallback_activity_type(throw=True), self.fallback)

	def test_a_new_record_gets_the_fallback(self):
		doc = self._record().insert(ignore_permissions=True)
		self.assertEqual(doc.activity_type, self.fallback)

	def test_an_enabled_activity_type_picked_in_desk_is_kept(self):
		doc = self._record(activity_type=_activity_type("FAT Consulting")).insert(ignore_permissions=True)
		self.assertEqual(doc.activity_type, "FAT Consulting")

	def test_an_old_draft_with_a_disabled_activity_type_gets_the_fallback_on_submit(self):
		doc = self._record().insert(ignore_permissions=True)
		# What the old patch left behind: a draft on an Activity Type that was disabled later.
		frappe.db.set_value("Timesheet Record", doc.name, "activity_type", _activity_type("FAT Old Execution", disabled=1))
		doc.reload()
		doc.submit()
		self.assertEqual(self._activity(doc.name), self.fallback)
		self.assertEqual(
			frappe.get_all("Timesheet Detail", filters={"parent": doc.timesheet}, pluck="activity_type"), [self.fallback]
		)

	def test_a_missing_fallback_is_an_error_naming_phamos_settings(self):
		doc = self._record().insert(ignore_permissions=True)
		frappe.db.set_value("Timesheet Record", doc.name, "activity_type", None)
		frappe.db.set_single_value(SETTINGS, FIELD, None)
		doc.reload()
		self.assertIsNone(get_fallback_activity_type())
		with self.assertRaisesRegex(frappe.ValidationError, "No Fallback Activity Type.*Phamos Settings → Timesheet Settings"):
			doc.submit()
		self.assertEqual(frappe.db.get_value("Timesheet Record", doc.name, "docstatus"), 0)

	def test_a_disabled_fallback_is_an_error_naming_phamos_settings(self):
		doc = self._record().insert(ignore_permissions=True)
		frappe.db.set_value("Activity Type", self.fallback, "disabled", 1)
		doc.reload()
		self.assertIsNone(get_fallback_activity_type())
		with self.assertRaisesRegex(frappe.ValidationError, "is disabled.*Phamos Settings → Timesheet Settings"):
			doc.submit()
		self.assertEqual(frappe.db.get_value("Timesheet Record", doc.name, "docstatus"), 0)

	def test_a_fallback_that_no_longer_exists_is_named_in_the_error(self):
		frappe.db.set_single_value(SETTINGS, FIELD, "FAT Deleted Type")
		self.assertIsNone(get_fallback_activity_type())
		with self.assertRaisesRegex(frappe.ValidationError, "FAT Deleted Type does not exist.*Phamos Settings → Timesheet Settings"):
			get_fallback_activity_type(throw=True)

	def test_a_new_record_without_a_fallback_is_still_saved_as_draft(self):
		# Starting a timer must not fail; only submitting needs the fallback.
		frappe.db.set_single_value(SETTINGS, FIELD, None)
		doc = self._record().insert(ignore_permissions=True)
		self.assertFalse(doc.activity_type)


class TestDisabledWorkingMode(_FallbackTestCase):
	def setUp(self):
		super().setUp()
		self.disabled_mode = ensure_working_mode("FAT Disabled Mode")
		frappe.db.set_value("Working Mode", self.disabled_mode, "disabled", 1)

	def test_a_new_record_on_a_disabled_mode_is_refused(self):
		with self.assertRaisesRegex(frappe.ValidationError, "FAT Disabled Mode is disabled"):
			self._record(working_mode=self.disabled_mode).insert(ignore_permissions=True)

	def test_changing_to_a_disabled_mode_is_refused(self):
		doc = self._record().insert(ignore_permissions=True)
		doc.working_mode = self.disabled_mode
		with self.assertRaisesRegex(frappe.ValidationError, "is disabled"):
			doc.save(ignore_permissions=True)

	def test_a_record_whose_mode_was_disabled_later_still_submits(self):
		mode = ensure_working_mode("FAT Later Disabled")
		doc = self._record(working_mode=mode).insert(ignore_permissions=True)
		frappe.db.set_value("Working Mode", mode, "disabled", 1)
		doc.reload()
		doc.submit()
		self.assertEqual(frappe.db.get_value("Timesheet Record", doc.name, "docstatus"), 1)

	def test_the_panel_refuses_a_disabled_mode(self):
		with self.assertRaisesRegex(frappe.ValidationError, "is disabled"):
			self._as_user(
				dap.create_break_timesheet, "2026-05-10 09:00:00", "2026-05-10 09:30:00",
				project=self.project, goal="g", result="r", working_mode=self.disabled_mode,
			)


class TestFallbackPatch(_FallbackTestCase):
	NAME = "FAT Execution"

	def _run_patch_twice(self):
		with patch.object(setup, "DEFAULT_FALLBACK_ACTIVITY_TYPE", self.NAME):
			fallback_patch.execute()
			fallback_patch.execute()

	def test_creates_and_sets_the_fallback_when_none_is_set(self):
		frappe.db.set_single_value(SETTINGS, FIELD, None)
		self.assertFalse(frappe.db.exists("Activity Type", self.NAME))
		self._run_patch_twice()
		self.assertEqual(frappe.db.get_single_value(SETTINGS, FIELD), self.NAME)
		self.assertEqual(frappe.db.count("Activity Type", {"name": self.NAME}), 1)
		self.assertEqual(frappe.db.get_value("Activity Type", self.NAME, "disabled"), 0)

	def test_enables_a_disabled_execution(self):
		frappe.db.set_single_value(SETTINGS, FIELD, None)
		_activity_type(self.NAME, disabled=1)
		self._run_patch_twice()
		self.assertEqual(frappe.db.get_single_value(SETTINGS, FIELD), self.NAME)
		self.assertEqual(frappe.db.get_value("Activity Type", self.NAME, "disabled"), 0)

	def test_keeps_a_fallback_already_chosen_even_a_disabled_one(self):
		chosen = _activity_type("FAT Chosen", disabled=1)
		frappe.db.set_single_value(SETTINGS, FIELD, chosen)
		self._run_patch_twice()
		self.assertEqual(frappe.db.get_single_value(SETTINGS, FIELD), chosen)
		self.assertEqual(frappe.db.get_value("Activity Type", chosen, "disabled"), 1)
		self.assertFalse(frappe.db.exists("Activity Type", self.NAME))


class TestEveryEntryPointBooksTheFallback(_FallbackTestCase):
	"""The Employee's default (OTHER_TYPE) and an activity type sent by an older client are ignored."""

	def test_dev_action_panel_project_timer_and_stop(self):
		started = self._as_user(dap.start_project_timer, self.project, 3600, "Fix the report")
		self.assertEqual(self._activity(started["name"]), self.fallback)
		with patch.object(dap, "compute_time_limit_status", return_value={}):
			stopped = self._as_user(dap.stop_timer, started["name"], "Fixed", activity_type=OTHER_TYPE, working_mode=WORKING_MODE)
		self.assertEqual(stopped["session_state"], "submitted")
		self.assertEqual(self._activity(started["name"]), self.fallback)

	def test_dev_action_panel_break(self):
		logged = self._as_user(
			dap.create_break_timesheet, "2026-05-10 09:00:00", "2026-05-10 09:30:00",
			project=self.project, goal="Call", result="Held", activity_type=OTHER_TYPE, working_mode=WORKING_MODE,
		)
		self.assertEqual(self._activity(logged["name"]), self.fallback)

	def test_project_action_panel_create_and_submit(self):
		created = self._as_user(
			pap.create_and_submit_timesheet,
			project_name=self.project, goal="Docs", from_time="2026-05-10 09:00:00", to_time="2026-05-10 10:00:00",
			expected_time=3600, percent_billable="0", activity_type=OTHER_TYPE, result="Docs written",
			working_mode=WORKING_MODE,
		)
		self.assertEqual(created["status"], "success", created)
		self.assertEqual(self._activity(created["name"]), self.fallback)

	def test_project_action_panel_create_and_submit_without_result_writes_nothing(self):
		created = self._as_user(
			pap.create_and_submit_timesheet,
			project_name=self.project, goal="Docs", from_time="2026-05-10 09:00:00", to_time="2026-05-10 10:00:00",
			expected_time=3600, percent_billable="0", working_mode=WORKING_MODE,
		)
		self.assertEqual(created["status"], "error")
		self.assertFalse(frappe.db.exists("Timesheet Record", {"employee": self.employee, "goal": "Docs"}))

	def test_project_action_panel_start_and_mark_complete(self):
		# create_timesheet_record saves with the user's permissions; Timesheet Record is for System Managers.
		frappe.get_doc("User", USER).add_roles("System Manager")
		project_name = frappe.db.get_value("Project", self.project, "project_name")
		record = self._as_user(
			pap.create_timesheet_record, project_name, None, "2026-05-10 09:00:00", 3600, "Fix the report"
		)
		self.assertTrue(record, "create_timesheet_record returned nothing; see the Error Log")
		self.assertEqual(self._activity(record.name), self.fallback)
		with patch.object(pap, "compute_time_limit_status", return_value={}):
			self._as_user(
				pap.update_and_submit_timesheet_record, record.name, "2026-05-10 10:00:00", "0",
				activity_type=OTHER_TYPE, result="Fixed", working_mode=WORKING_MODE,
			)
		self.assertEqual(frappe.db.get_value("Timesheet Record", record.name, "docstatus"), 1)
		self.assertEqual(self._activity(record.name), self.fallback)

	def test_project_action_panel_mark_complete_needs_a_result(self):
		doc = self._record(to_time=None, actual_time=None)
		doc.item[0].to_time = None
		doc.insert(ignore_permissions=True)
		with self.assertRaisesRegex(frappe.ValidationError, "accomplished"):
			pap.update_and_submit_timesheet_record(doc.name, "2026-05-10 10:00:00", "0", working_mode=WORKING_MODE)

	def test_project_make_timesheet(self):
		name = project_events.make_timesheet(
			frappe._dict({
				"project": self.project,
				"activity_type": OTHER_TYPE,
				"working_mode": WORKING_MODE,
				"from_time": "2026-05-10 09:00:00",
				"expected_time": 3600,
				"goal": "Plan the sprint",
			})
		)
		self.assertEqual(self._activity(name), self.fallback)
