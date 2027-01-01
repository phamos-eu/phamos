# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Migration of the old working-mode Activity Types (phamos/phamos#2410).

1. Timesheet Records of every docstatus get the Working Mode and the fallback Activity Type.
2. Timesheet rows get the Working Mode on every docstatus; only rows of draft Timesheets get the
   fallback. Submitted and cancelled rows keep Activity Type, rates and amounts; `modified` stays.
3. Safe to run twice; the three old Activity Types end up disabled.
4. The dry run changes nothing and lists a draft that would still fail to submit.

The patch runs set-based over the whole site; assertions look only at this test's documents.
Commits are patched out, so every test rolls back.
"""

from pathlib import Path
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.patches.v1_0 import migrate_timesheet_working_modes as the_patch
from phamos.setup import timesheet_activity_type as setup
from phamos.setup import timesheet_migration as migration
from phamos.tests.test_personal_checkin import _ensure_employee, _ensure_user

USER = "tsm-employee@example.com"
SETTINGS = "phamos Settings"
LEGACY = ("Working alone", "Working with Team", "Working with Customer")
OTHER_ENABLED = "TSM Consulting"
OTHER_DISABLED = "TSM Old Execution"


def _activity_type(name, disabled=0):
	if not frappe.db.exists("Activity Type", name):
		frappe.get_doc({"doctype": "Activity Type", "activity_type": name}).insert(ignore_permissions=True)
	frappe.db.set_value("Activity Type", name, "disabled", disabled)
	return name


class _MigrationTestCase(FrappeTestCase):
	def setUp(self):
		patchers = {target: patch(target) for target in ("frappe.db.commit", "frappe.desk.form.assign_to.notify_assignment")}
		mocks = {target: patcher.start() for target, patcher in patchers.items()}
		for patcher in patchers.values():
			self.addCleanup(patcher.stop)
		self.commit = mocks["frappe.db.commit"]
		frappe.set_user("Administrator")
		_ensure_user(USER)
		self.employee = _ensure_employee(USER)
		for name in LEGACY:
			_activity_type(name)  # what the old patch left: the three enabled
		_activity_type(OTHER_ENABLED)
		_activity_type(OTHER_DISABLED, disabled=1)
		self.fallback = setup.ensure_fallback_activity_type()
		from phamos.patches.v1_0 import create_working_modes

		create_working_modes.execute()
		self.project = (
			frappe.get_doc(
				{
					"doctype": "Project",
					"project_name": f"TSM project {frappe.generate_hash(length=5)}",
					"status": "Open",
					"custom_is_internal_project": 1,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
		self._hour = 0

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	# --- fixtures: old data as it is on production, forced into place with SQL ---

	def _slot(self):
		"""A fresh hour in 2019, so no two rows of the test employee overlap."""
		self._hour += 1
		day, hour = divmod(self._hour, 8)
		start = f"2019-03-{day + 1:02d} {hour + 8:02d}:00:00"
		end = f"2019-03-{day + 1:02d} {hour + 8:02d}:45:00"
		return start, end

	def _record(self, activity_type, docstatus=0, working_mode=None, timesheet=None):
		start, end = self._slot()
		doc = frappe.get_doc(
			{
				"doctype": "Timesheet Record",
				"project": self.project,
				"employee": self.employee,
				"goal": "Old work",
				"result": "Done",
				"expected_time": 2700,
				"from_time": start,
				"to_time": end,
				"actual_time": 2700,
			}
		)
		doc.append("item", {"from_time": start, "to_time": end, "duration": 2700})
		doc.insert(ignore_permissions=True)
		frappe.db.set_value(
			"Timesheet Record",
			doc.name,
			{"docstatus": docstatus, "activity_type": activity_type, "working_mode": working_mode, "timesheet": timesheet},
		)
		return doc.name

	def _timesheet(self, activity_types, docstatus=0, working_mode=None):
		"""A Timesheet with one row per Activity Type, booked with rates and amounts."""
		rows = []
		for activity_type in activity_types:
			start, end = self._slot()
			rows.append(
				{"from_time": start, "to_time": end, "hours": 0.75, "activity_type": OTHER_ENABLED, "project": self.project}
			)
		doc = frappe.get_doc(
			{"doctype": "Timesheet", "employee": self.employee, "parent_project": self.project, "time_logs": rows}
		).insert(ignore_permissions=True)
		frappe.db.set_value("Timesheet", doc.name, "docstatus", docstatus)
		for row, activity_type in zip(doc.time_logs, activity_types, strict=True):
			frappe.db.set_value(
				"Timesheet Detail",
				row.name,
				{
					"docstatus": docstatus,
					"activity_type": activity_type,
					"custom_working_mode": working_mode,
					"costing_rate": 80,
					"costing_amount": 60,
					"billing_rate": 120,
					"billing_amount": 90,
				},
			)
		return doc.name

	def _rows(self, timesheet):
		return frappe.get_all(
			"Timesheet Detail",
			filters={"parent": timesheet},
			fields=[
				"activity_type",
				"custom_working_mode",
				"costing_rate",
				"costing_amount",
				"billing_rate",
				"billing_amount",
				"modified",
			],
			order_by="idx",
		)

	def _record_values(self, name):
		return frappe.db.get_value("Timesheet Record", name, ["working_mode", "activity_type", "modified"], as_dict=True)


class TestTimesheetRecords(_MigrationTestCase):
	def test_every_docstatus_gets_the_working_mode_and_the_fallback(self):
		draft = self._record("Working alone", docstatus=0)
		submitted = self._record("WORKING WITH TEAM", docstatus=1)  # case is ignored
		cancelled = self._record("working with customer", docstatus=2)
		before = {name: self._record_values(name).modified for name in (draft, submitted, cancelled)}

		migration.migrate()

		self.assertEqual(self._record_values(draft).working_mode, "Working Alone")
		self.assertEqual(self._record_values(submitted).working_mode, "Working in the Team")
		self.assertEqual(self._record_values(cancelled).working_mode, "Working with Customer")
		for name in (draft, submitted, cancelled):
			self.assertEqual(self._record_values(name).activity_type, self.fallback)
			self.assertEqual(self._record_values(name).modified, before[name])

	def test_a_working_mode_already_set_and_an_enabled_activity_type_are_kept(self):
		with_mode = self._record("Working alone", docstatus=1, working_mode="Working with Customer")
		enabled = self._record(OTHER_ENABLED, docstatus=1)
		disabled = self._record(OTHER_DISABLED, docstatus=0)

		migration.migrate()

		self.assertEqual(self._record_values(with_mode).working_mode, "Working with Customer")
		self.assertEqual(self._record_values(with_mode).activity_type, self.fallback)
		self.assertEqual(self._record_values(enabled).activity_type, OTHER_ENABLED)
		self.assertIsNone(self._record_values(enabled).working_mode)
		self.assertEqual(self._record_values(disabled).activity_type, self.fallback)


class TestTimesheetRows(_MigrationTestCase):
	def test_a_draft_gets_the_working_mode_and_the_fallback(self):
		draft = self._timesheet(["Working alone", "Working With Team"], docstatus=0)

		migration.migrate()

		rows = self._rows(draft)
		self.assertEqual([r.custom_working_mode for r in rows], ["Working Alone", "Working in the Team"])
		self.assertEqual([r.activity_type for r in rows], [self.fallback, self.fallback])

	def test_submitted_and_cancelled_rows_keep_activity_type_rates_and_amounts(self):
		submitted = self._timesheet(["Working with Customer"], docstatus=1)
		cancelled = self._timesheet(["Working alone"], docstatus=2)
		before = {name: self._rows(name) for name in (submitted, cancelled)}

		migration.migrate()

		for name, mode in ((submitted, "Working with Customer"), (cancelled, "Working Alone")):
			(row,) = self._rows(name)
			(old,) = before[name]
			self.assertEqual(row.custom_working_mode, mode)
			for field in ("activity_type", "costing_rate", "costing_amount", "billing_rate", "billing_amount", "modified"):
				self.assertEqual(row[field], old[field], field)
		self.assertEqual(self._rows(submitted)[0].activity_type, "Working with Customer")

	def test_a_row_without_an_old_type_takes_the_mode_of_its_record(self):
		timesheet = self._timesheet([self.fallback], docstatus=1)
		self._record(self.fallback, docstatus=1, working_mode="Working in the Team", timesheet=timesheet)
		other = self._timesheet([self.fallback], docstatus=1)

		migration.migrate()

		self.assertEqual(self._rows(timesheet)[0].custom_working_mode, "Working in the Team")
		self.assertIsNone(self._rows(other)[0].custom_working_mode)  # no record, no old type: left empty

	def test_a_row_keeps_a_working_mode_it_already_has(self):
		timesheet = self._timesheet(["Working alone"], docstatus=1, working_mode="Working with Customer")
		migration.migrate()
		self.assertEqual(self._rows(timesheet)[0].custom_working_mode, "Working with Customer")

	def test_draft_rows_on_a_disabled_empty_or_missing_type_get_the_fallback_submitted_ones_do_not(self):
		draft = self._timesheet([OTHER_DISABLED, OTHER_ENABLED, None, "TSM Deleted Type"], docstatus=0)
		submitted = self._timesheet([OTHER_DISABLED], docstatus=1)

		migration.migrate()

		self.assertEqual(
			[r.activity_type for r in self._rows(draft)], [self.fallback, OTHER_ENABLED, self.fallback, self.fallback]
		)
		self.assertEqual(self._rows(submitted)[0].activity_type, OTHER_DISABLED)


class TestRunningThePatch(_MigrationTestCase):
	def test_runs_twice_and_disables_the_three_old_types(self):
		draft = self._timesheet(["Working alone"], docstatus=0)
		submitted = self._timesheet(["Working with Team"], docstatus=1)
		record = self._record("Working with Customer", docstatus=1)

		the_patch.execute()
		after_first = (self._rows(draft), self._rows(submitted), self._record_values(record))
		second = migration.migrate()

		self.assertEqual((self._rows(draft), self._rows(submitted), self._record_values(record)), after_first)
		for step in migration.STEPS:
			self.assertEqual(second.counts[step], {}, step)  # nothing left to change on the whole site
		self.assertEqual(second.disabled, [])
		for name in LEGACY:
			self.assertEqual(frappe.db.get_value("Activity Type", name, "disabled"), 1, name)
		self.assertEqual(frappe.db.get_value("Activity Type", self.fallback, "disabled"), 0)

	def test_without_a_usable_fallback_only_the_working_modes_are_filled(self):
		frappe.db.set_value("Activity Type", self.fallback, "disabled", 1)  # a fallback is set, so it stays
		record = self._record("Working alone", docstatus=1)
		draft = self._timesheet(["Working alone"], docstatus=0)

		migration.migrate()

		self.assertEqual(self._record_values(record).working_mode, "Working Alone")
		self.assertEqual(self._record_values(record).activity_type, "Working alone")
		self.assertEqual(self._rows(draft)[0].activity_type, "Working alone")
		self.assertEqual(self._rows(draft)[0].custom_working_mode, "Working Alone")
		for name in LEGACY:
			self.assertEqual(frappe.db.get_value("Activity Type", name, "disabled"), 0, name)

	def test_the_patch_runs_after_the_working_modes_and_the_fallback(self):
		lines = (Path(frappe.get_app_path("phamos")) / "patches.txt").read_text().splitlines()
		names = [line.split()[0] for line in lines if line.strip() and not line.startswith(("[", "#"))]
		post = lines.index("[post_model_sync]")
		mine = next(i for i, line in enumerate(lines) if "migrate_timesheet_working_modes" in line)
		self.assertGreater(mine, post)
		for before in ("create_working_modes", "set_fallback_activity_type"):
			other = next(i for i, line in enumerate(lines) if f"v1_0.{before}" in line)
			self.assertLess(other, mine, before)
		self.assertEqual(len(names), len(set(names)))


class TestDryRun(_MigrationTestCase):
	def test_changes_nothing_and_reports_a_draft_that_still_fails(self):
		ok = self._timesheet(["Working alone"], docstatus=0)
		broken = self._timesheet(["Working with Team"], docstatus=0)
		# Something the migration does not fix: the row ends before it starts.
		row = frappe.db.get_value("Timesheet Detail", {"parent": broken}, "name")
		frappe.db.set_value(
			"Timesheet Detail", row, {"from_time": "2019-06-01 10:00:00", "to_time": "2019-06-01 09:00:00"}
		)
		submitted = self._timesheet(["Working with Customer"], docstatus=1)
		record = self._record("Working alone", docstatus=1)
		before = (self._rows(ok), self._rows(broken), self._rows(submitted), self._record_values(record))
		legacy_before = [frappe.db.get_value("Activity Type", n, "disabled") for n in LEGACY]

		report = migration.dry_run(timesheets=[ok, broken], verbose=False)

		self.assertEqual((self._rows(ok), self._rows(broken), self._rows(submitted), self._record_values(record)), before)
		self.assertEqual([frappe.db.get_value("Activity Type", n, "disabled") for n in LEGACY], legacy_before)
		self.commit.assert_not_called()

		self.assertEqual(report["fallback_activity_type"], self.fallback)
		self.assertEqual(report["draft_timesheets_checked"], 2)
		failing = {row["timesheet"]: row["error"] for row in report["draft_timesheets_failing"]}
		self.assertEqual(list(failing), [broken], failing)
		self.assertRegex(failing[broken], "To (date|Time) cannot be before from date")
		self.assertEqual(sorted(report["activity_types_to_disable"]), sorted(LEGACY))
		changes = report["changes"]
		self.assertGreaterEqual(changes["Timesheet Record: working_mode from the old Activity Type"].get("submitted", 0), 1)
		rows_mode = changes["Timesheet Detail: custom_working_mode from the row's old Activity Type"]
		self.assertGreaterEqual(rows_mode.get("draft", 0), 2)
		self.assertGreaterEqual(rows_mode.get("submitted", 0), 1)
		self.assertGreaterEqual(
			changes["Timesheet Detail: activity_type → fallback (draft Timesheets only, also empty or missing)"].get("draft", 0), 2
		)
		self.assertNotIn(
			"submitted", changes["Timesheet Detail: activity_type → fallback (draft Timesheets only, also empty or missing)"]
		)
		text = migration.format_report(report)
		self.assertIn("DRY RUN", text)
		self.assertIn(broken, text)

	def test_counts_what_the_patch_then_changes(self):
		self._timesheet(["Working alone", OTHER_DISABLED, None], docstatus=0)
		self._timesheet(["Working with Team"], docstatus=1)
		timesheet = self._timesheet([self.fallback], docstatus=1)
		self._record(self.fallback, docstatus=1, working_mode="Working in the Team", timesheet=timesheet)
		self._record("Working with Customer", docstatus=2)

		report = migration.dry_run(timesheets=[], verbose=False)
		done = migration.migrate()

		self.assertEqual(report["changes"], {f"{t}: {label}": done.counts[(t, label)] for t, label in migration.STEPS})
		self.assertEqual(report["activity_types_to_disable"], done.disabled)

	def test_before_the_migrate_it_counts_with_execution_and_changes_nothing(self):
		# On new code before the migrate, phamos Settings has no Fallback Activity Type field yet. The
		# dry run counts with "Execution", as the patch set_fallback_activity_type will set it.
		record = self._record("Working alone", docstatus=1)
		frappe.db.set_value("Activity Type", setup.DEFAULT_FALLBACK_ACTIVITY_TYPE, "disabled", 1)
		before = self._record_values(record)
		meta = frappe.get_meta(SETTINGS)
		real_has_field = meta.has_field
		with patch.object(meta, "has_field", side_effect=lambda f: f != "fallback_activity_type" and real_has_field(f)):
			report = migration.dry_run(timesheets=[], verbose=False)
		self.assertEqual(report["fallback_activity_type"], setup.DEFAULT_FALLBACK_ACTIVITY_TYPE)
		self.assertIsNone(report["fallback_problem"])
		self.assertGreaterEqual(
			report["changes"]["Timesheet Record: activity_type → fallback"].get("submitted", 0), 1
		)
		self.assertEqual(self._record_values(record), before)
		self.assertEqual(frappe.db.get_value("Activity Type", setup.DEFAULT_FALLBACK_ACTIVITY_TYPE, "disabled"), 1)
		self.commit.assert_not_called()

	def test_a_draft_that_passes_after_the_migration_is_not_listed(self):
		# A draft the migration fixes (a disabled Activity Type gets the fallback) is not listed.
		draft = self._timesheet([OTHER_DISABLED], docstatus=0)
		report = migration.dry_run(timesheets=[draft], verbose=False)
		self.assertEqual(report["draft_timesheets_failing"], [], report["draft_timesheets_failing"])
		self.assertEqual(self._rows(draft)[0].activity_type, OTHER_DISABLED)

	def test_the_draft_check_runs_hooks_but_no_notifications_webhooks_or_server_scripts(self):
		draft = self._timesheet(["Working alone"], docstatus=0)
		with (
			patch("frappe.model.document.Document.run_notifications") as notifications,
			patch("frappe.model.document.run_webhooks") as webhooks,
			patch("frappe.model.document.run_server_script_for_doc_event") as server_scripts,
			patch("hrms.hr.utils.validate_active_employee") as active_employee,
		):
			migration.dry_run(timesheets=[draft], verbose=False)
		notifications.assert_not_called()
		webhooks.assert_not_called()
		server_scripts.assert_not_called()
		self.assertTrue(active_employee.called)  # doc_events of other apps still run

	def test_errors_read_well_and_group_in_the_report(self):
		missing = migration._error_text(frappe.MandatoryError("[Timesheet, TS-1]: naming_series"), "TS-1")
		self.assertEqual(missing, "Missing mandatory fields: naming_series")
		overlap = migration._error_text(frappe.ValidationError("Row 1: <b>TS-2</b> overlaps"), "TS-2")
		self.assertEqual(overlap, "Row 1: this Timesheet overlaps")
		report = {
			"fallback_activity_type": "Execution",
			"fallback_problem": None,
			"changes": {},
			"skipped": {},
			"activity_types_to_disable": [],
			"draft_records_without_working_mode": 0,
			"draft_timesheets_checked": 12,
			"draft_timesheets_failing": [
				{"timesheet": f"TS-{i:02d}", "employee": None, "error": missing} for i in range(12)
			],
			"draft_timesheets_with_changed_amounts": [],
		}
		text = migration.format_report(report)
		self.assertIn("12 × Missing mandatory fields: naming_series", text)
		self.assertIn("TS-09 and 2 more", text)

	def test_a_commit_during_the_dry_run_is_refused_and_rolled_back(self):
		record = self._record("Working alone", docstatus=1)

		def run_and_commit(self_):
			self_.record_working_mode()
			frappe.db.commit()

		with patch.object(migration._Migration, "run", run_and_commit):
			with self.assertRaises(migration._CommitDuringDryRun):
				migration.dry_run(timesheets=[], verbose=False)
		self.assertIsNone(self._record_values(record).working_mode)
		self.commit.assert_not_called()
