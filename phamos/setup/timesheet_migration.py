# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Move the working mode out of Activity Type on existing timesheets (phamos/phamos#2410).

Until #2406 the old patch v1_0/add_activity_types_update stored who someone worked with as an
Activity Type ("Working alone", "Working with Team", "Working with Customer") and disabled every
other Activity Type, so old drafts could no longer be submitted. This moves those three into the
Working Mode (#2408) and gives drafts the Fallback Activity Type (#2409):

1. Timesheet Record, every docstatus: an empty ``working_mode`` from the old Activity Type.
2. Timesheet Detail, every docstatus: an empty ``custom_working_mode`` from the row's old Activity
   Type, else from the Working Mode of the Timesheet Record that created the Timesheet.
3. Timesheet Record, every docstatus: one of the three, or a disabled Activity Type, becomes the
   fallback. (A record carries no costs; its Timesheet does.)
4. Timesheet Detail, draft Timesheets only: the same, and also an empty or no longer existing
   Activity Type (ERPNext refuses both at submit). Submitted and cancelled Timesheets keep their
   Activity Type, rates and amounts as booked.
5. The three old Activity Types are disabled.

Set-based SQL, no ``doc.save()``, ``modified`` untouched; only empty or old values are changed, so it
is safe to run again. ``migrate()`` is the patch; ``dry_run()`` does the same inside a savepoint that
is always rolled back and reports what would change:

    bench --site <site> execute phamos.setup.timesheet_migration.dry_run
"""

import frappe
from frappe.model.document import Document
from frappe.query_builder.functions import Count, Lower, Max
from frappe.utils import cint, flt, strip_html
from pypika.terms import Case

from phamos.phamos.doctype.working_mode.working_mode import LEGACY_ACTIVITY_TYPES
from phamos.phamos.timesheet_utils import FALLBACK_ACTIVITY_TYPE_FIELD, get_fallback_activity_type
from phamos.setup.timesheet_activity_type import (
	DEFAULT_FALLBACK_ACTIVITY_TYPE,
	SETTINGS,
	ensure_fallback_activity_type,
)
from phamos.setup.timesheet_working_mode import WORKING_MODE_FIELD

DOCSTATUS = {0: "draft", 1: "submitted", 2: "cancelled", None: "no Timesheet"}
LEGACY_NAMES = list(LEGACY_ACTIVITY_TYPES)  # lower-case

# Labels of the counted changes, in report order.
RECORD_MODE = ("Timesheet Record", "working_mode from the old Activity Type")
ROW_MODE = ("Timesheet Detail", "custom_working_mode from the row's old Activity Type")
ROW_MODE_FROM_RECORD = ("Timesheet Detail", "custom_working_mode from its Timesheet Record")
RECORD_ACTIVITY = ("Timesheet Record", "activity_type → fallback")
ROW_ACTIVITY = ("Timesheet Detail", "activity_type → fallback (draft Timesheets only, also empty or missing)")
STEPS = (RECORD_MODE, ROW_MODE, ROW_MODE_FROM_RECORD, RECORD_ACTIVITY, ROW_ACTIVITY)

LISTED = 10  # Timesheet names per error in the printed report; the returned dict has all
CHUNK = 500  # Timesheet names per IN list
DRY_RUN_SAVEPOINT = "timesheet_migration_dry_run"
DRAFT_SAVEPOINT = "timesheet_migration_draft"


def _empty(field):
	return field.isnull() | (field == "")


class _Migration:
	"""The five steps of the module docstring. Each step counts what it changes, per docstatus."""

	def __init__(self, fallback):
		self.fallback = fallback
		self.counts = {step: {} for step in STEPS}
		self.skipped = {}
		self.TR = frappe.qb.DocType("Timesheet Record")
		self.TD = frappe.qb.DocType("Timesheet Detail")
		self.TS = frappe.qb.DocType("Timesheet")
		self.AT = frappe.qb.DocType("Activity Type")
		self.record_has_mode = frappe.db.has_column("Timesheet Record", "working_mode")
		self.row_has_mode = frappe.db.has_column("Timesheet Detail", WORKING_MODE_FIELD)
		if frappe.db.table_exists("Working Mode"):
			# Map only to Working Modes that exist, so no row links to a missing one.
			working_modes = set(frappe.get_all("Working Mode", pluck="name"))
			self.mapping = {old: new for old, new in LEGACY_ACTIVITY_TYPES.items() if new in working_modes}
		else:
			# Dry run on new code before migrate: nothing can be written; count with the full mapping.
			self.mapping = dict(LEGACY_ACTIVITY_TYPES)
			self.record_has_mode = self.row_has_mode = False

	def run(self):
		self.record_working_mode()
		self.row_working_mode()
		self.row_working_mode_from_record()
		if self.fallback:
			self.record_activity_type()
			self.row_activity_type()
			self.disable_legacy_activity_types()
		return self

	# --- helpers ---

	def _mode_case(self, field):
		case = Case()
		for old, new in self.mapping.items():
			case = case.when(Lower(field) == old, new)
		return case

	def _count_records(self, step, criterion):
		rows = (
			frappe.qb.from_(self.TR)
			.select(self.TR.docstatus, Count("*"))
			.where(criterion)
			.groupby(self.TR.docstatus)
			.run()
		)
		self.counts[step] = {DOCSTATUS.get(cint(d), str(d)): cint(n) for d, n in rows}

	def _count_rows(self, step, criterion):
		"""Rows counted by the docstatus of their Timesheet ("no Timesheet" for orphaned rows)."""
		rows = (
			frappe.qb.from_(self.TD)
			.left_join(self.TS)
			.on(self.TD.parent == self.TS.name)
			.select(self.TS.docstatus, Count("*"))
			.where(criterion)
			.groupby(self.TS.docstatus)
			.run()
		)
		self.counts[step] = {DOCSTATUS.get(d if d is None else cint(d), str(d)): cint(n) for d, n in rows}

	def _timesheets(self, docstatus):
		return frappe.qb.from_(self.TS).select(self.TS.name).where(self.TS.docstatus == docstatus)

	def _replace_activity_type(self, field):
		"""The three old Activity Types, case-insensitive, or a disabled one."""
		disabled = frappe.qb.from_(self.AT).select(self.AT.name).where(self.AT.disabled == 1)
		return Lower(field).isin(LEGACY_NAMES) | field.isin(disabled)

	def _unusable_on_draft_row(self, field):
		"""Also an empty or no longer existing Activity Type: ERPNext refuses both when the draft is
		submitted ("Activity Type is mandatory", "Could not find Activity Type")."""
		existing = frappe.qb.from_(self.AT).select(self.AT.name)
		return self._replace_activity_type(field) | _empty(field) | field.notin(existing)

	# --- steps ---

	def record_working_mode(self):
		TR = self.TR
		if not self.mapping:
			self.skipped[RECORD_MODE] = "no Working Modes yet"
			return
		criterion = Lower(TR.activity_type).isin(list(self.mapping))
		if not self.record_has_mode:
			# Schema not migrated yet: every record's mode is still empty. Count, write nothing.
			self._count_records(RECORD_MODE, criterion)
			self.skipped[RECORD_MODE] = "column working_mode missing (counted only)"
			return
		criterion &= _empty(TR.working_mode)
		self._count_records(RECORD_MODE, criterion)
		frappe.qb.update(TR).set(TR.working_mode, self._mode_case(TR.activity_type)).where(criterion).run()

	def row_working_mode(self):
		TD = self.TD
		if not self.mapping:
			self.skipped[ROW_MODE] = "no Working Modes yet"
			return
		criterion = (TD.parenttype == "Timesheet") & Lower(TD.activity_type).isin(list(self.mapping))
		if not self.row_has_mode:
			self._count_rows(ROW_MODE, criterion)
			self.skipped[ROW_MODE] = f"column {WORKING_MODE_FIELD} missing (counted only)"
			return
		mode = getattr(TD, WORKING_MODE_FIELD)
		criterion &= _empty(mode)
		self._count_rows(ROW_MODE, criterion)
		frappe.qb.update(TD).set(mode, self._mode_case(TD.activity_type)).where(criterion).run()

	def row_working_mode_from_record(self):
		"""Rows still without a mode take the mode of the record that created their Timesheet.

		Only Timesheets linked from records that agree on one mode (normally exactly one record).
		"""
		TR, TD = self.TR, self.TD
		if not (self.record_has_mode and self.row_has_mode):
			self.skipped[ROW_MODE_FROM_RECORD] = "schema not migrated yet"
			return
		mode = getattr(TD, WORKING_MODE_FIELD)
		pairs = (
			frappe.qb.from_(TR)
			.select(TR.timesheet, Max(TR.working_mode))
			.where(TR.timesheet.isnotnull() & (TR.timesheet != "") & TR.working_mode.isnotnull() & (TR.working_mode != ""))
			.groupby(TR.timesheet)
			.having(Count(TR.working_mode).distinct() == 1)
			.run()
		)
		by_mode = {}
		for timesheet, working_mode in pairs:
			by_mode.setdefault(working_mode, []).append(timesheet)
		base = (TD.parenttype == "Timesheet") & _empty(mode)
		counts = {}
		for working_mode, timesheets in by_mode.items():
			for start in range(0, len(timesheets), CHUNK):
				criterion = base & TD.parent.isin(timesheets[start : start + CHUNK])
				self._count_rows(ROW_MODE_FROM_RECORD, criterion)
				for status, n in self.counts[ROW_MODE_FROM_RECORD].items():
					counts[status] = counts.get(status, 0) + n
				frappe.qb.update(TD).set(mode, working_mode).where(criterion).run()
		self.counts[ROW_MODE_FROM_RECORD] = counts

	def record_activity_type(self):
		TR = self.TR
		criterion = self._replace_activity_type(TR.activity_type)
		self._count_records(RECORD_ACTIVITY, criterion)
		frappe.qb.update(TR).set(TR.activity_type, self.fallback).where(criterion).run()

	def row_activity_type(self):
		TD = self.TD
		criterion = (
			(TD.parenttype == "Timesheet")
			& TD.parent.isin(self._timesheets(0))
			& self._unusable_on_draft_row(TD.activity_type)
		)
		self._count_rows(ROW_ACTIVITY, criterion)
		frappe.qb.update(TD).set(TD.activity_type, self.fallback).where(criterion).run()

	def disable_legacy_activity_types(self):
		AT = self.AT
		self.disabled = (
			frappe.qb.from_(AT).select(AT.name).where(Lower(AT.name).isin(LEGACY_NAMES) & (AT.disabled == 0)).run(pluck=True)
		)
		if not self.disabled:
			return
		frappe.qb.update(AT).set(AT.disabled, 1).where(AT.name.isin(self.disabled)).run()
		for name in self.disabled:
			frappe.clear_document_cache("Activity Type", name)


def _fallback():
	"""The enabled Fallback Activity Type, set to "Execution" first if none is set; else None with a reason."""
	if not frappe.get_meta(SETTINGS).has_field(FALLBACK_ACTIVITY_TYPE_FIELD):
		# Only a dry run on new code before the migrate gets here: the setting doesn't exist yet. The
		# patch set_fallback_activity_type will enable (or create) "Execution" and set it, so count with
		# that; the dry run's savepoint undoes the enabling.
		return _fallback_before_migrate()
	ensure_fallback_activity_type()
	fallback = get_fallback_activity_type()
	if not fallback:
		return None, "the Fallback Activity Type in Phamos Settings is missing or disabled"
	if fallback.lower() in LEGACY_NAMES:
		return None, f"the Fallback Activity Type {fallback} is one of the old working-mode types"
	return fallback, None


def _fallback_before_migrate():
	name = DEFAULT_FALLBACK_ACTIVITY_TYPE
	if frappe.db.exists("Activity Type", name):
		frappe.db.set_value("Activity Type", name, "disabled", 0, update_modified=False)
	else:
		frappe.get_doc({"doctype": "Activity Type", "activity_type": name}).insert(ignore_permissions=True)
	return name, None


def migrate():
	"""The patch: run the five steps, print what changed. Without a usable fallback only the Working
	Modes are filled; Activity Types stay as they are, and so do the three old ones (enabled)."""
	from phamos.patches.v1_0 import create_working_modes
	from phamos.setup import timesheet_working_mode

	# after_migrate creates the field, but post-model-sync patches run before after_migrate.
	if not frappe.db.has_column("Timesheet Detail", WORKING_MODE_FIELD):
		timesheet_working_mode.after_migrate()
	create_working_modes.execute()  # skips modes that exist

	fallback, problem = _fallback()
	migration = _Migration(fallback).run()
	print(_format_counts(migration, fallback, problem))
	return migration


# --- dry run ---


class _CommitDuringDryRun(Exception):
	pass


def _refuse_commit(*args, **kwargs):
	raise _CommitDuringDryRun("A commit was attempted during the dry run; nothing was committed.")


def dry_run(timesheets=None, verbose=True):
	"""Report what the patch would change, and which draft Timesheets would still fail to submit.

	Runs the patch's steps inside a savepoint and always rolls back to it; commits are refused while
	it runs. Nothing is created that needs a schema change (the Working Mode custom field is only
	counted if it is missing). ``timesheets`` limits the draft check to these names (for tests).

	    bench --site <site> execute phamos.setup.timesheet_migration.dry_run
	"""
	db = frappe.db
	real_commit = db.commit
	db.savepoint(DRY_RUN_SAVEPOINT)
	db.commit = _refuse_commit
	try:
		if frappe.db.table_exists("Working Mode"):
			from phamos.patches.v1_0 import create_working_modes

			create_working_modes.execute()  # as the patch does; plain inserts, rolled back
		fallback, problem = _fallback()
		migration = _Migration(fallback).run()
		failing, changed_amounts, checked = _check_drafts(timesheets)
		report = {
			"fallback_activity_type": fallback,
			"fallback_problem": problem,
			"changes": {
				f"{table}: {label}": migration.counts[(table, label)] for table, label in STEPS
			},
			"skipped": {f"{table}: {label}": why for (table, label), why in migration.skipped.items()},
			"activity_types_to_disable": getattr(migration, "disabled", []),
			"draft_timesheets_checked": checked,
			"draft_timesheets_failing": failing,
			"draft_timesheets_with_changed_amounts": changed_amounts,
			"draft_records_without_working_mode": _draft_records_without_mode(migration),
		}
	finally:
		db.commit = real_commit
		db.rollback(save_point=DRY_RUN_SAVEPOINT)
		frappe.clear_messages()
	if verbose:
		print(format_report(report))
	return report


def _check_drafts(names=None):
	"""Each draft Timesheet as submit would check it, in its own savepoint, rolled back."""
	filters = {"docstatus": 0}
	if names is not None:
		filters["name"] = ["in", names or [""]]
	drafts = frappe.get_all("Timesheet", filters=filters, fields=["name", "employee"], order_by="name")
	failing, changed = [], []
	for row in drafts:
		frappe.db.savepoint(DRAFT_SAVEPOINT)
		try:
			doc = frappe.get_doc("Timesheet", row.name)
			before = _amounts(doc)
			doc._action = "submit"
			doc.docstatus = 1
			doc.flags.ignore_permissions = True
			doc._doc_before_save = frappe.get_doc("Timesheet", row.name)  # as save() has it, without the row lock
			doc._validate_links()
			for method in ("before_validate", "validate", "before_submit"):
				_run_controller_and_hooks(doc, method)
			doc._validate()
			doc.validate_mandatory_fields()  # ERPNext checks these in on_submit
			after = _amounts(doc)
			if before != after:
				changed.append({"timesheet": row.name, "employee": row.employee, "before": before, "after": after})
		except _CommitDuringDryRun:
			raise
		except Exception as e:
			failing.append({"timesheet": row.name, "employee": row.employee, "error": _error_text(e, row.name)})
		finally:
			frappe.db.rollback(save_point=DRAFT_SAVEPOINT)
			frappe.clear_messages()
	return failing, changed, len(drafts)


def _run_controller_and_hooks(doc, method):
	"""What ``doc.run_method(method)`` runs, minus Notifications, Webhooks and Server Scripts.

	The controller and every app's doc_events for Timesheet only read (hrms checks the Employee is
	active; ERPNext checks SLAs, accounting periods and deletion jobs). Notifications, Webhooks and
	Server Scripts can send mail or call out, which a savepoint rollback cannot undo, so the dry run
	leaves them out; a Server Script that validates Timesheets is therefore not checked.
	"""

	def fn(self, *args, **kwargs):
		controller_method = getattr(self, method, None)
		if callable(controller_method):
			return controller_method(*args, **kwargs)

	fn.__name__ = method
	Document.hook(fn)(doc)


def _amounts(doc):
	return {
		"costing": flt(sum(flt(d.costing_amount) for d in doc.time_logs), 2),
		"billing": flt(sum(flt(d.billing_amount) for d in doc.time_logs), 2),
	}


def _error_text(e, name):
	text = " ".join((strip_html(str(e)).strip() or e.__class__.__name__).split())
	if isinstance(e, frappe.MandatoryError):
		# Frappe's text is "[Timesheet, <name>]: field1, field2"
		text = "Missing mandatory fields: " + text.split("]:", 1)[-1].strip()
	return text.replace(name, "this Timesheet")  # so equal errors group together


def _draft_records_without_mode(migration):
	"""Draft Timesheet Records that still need a Working Mode before they can be submitted."""
	if not migration.record_has_mode:
		return None
	TR = migration.TR
	return cint(
		frappe.qb.from_(TR).select(Count("*")).where((TR.docstatus == 0) & _empty(TR.working_mode)).run()[0][0]
	)


# --- output ---


def _format_counts(migration, fallback, problem):
	lines = ["Timesheet migration (#2410)"]
	lines.append(f"  Fallback Activity Type: {fallback or '-'}")
	if problem:
		lines.append(f"  Activity Types NOT changed: {problem}.")
	for table, label in STEPS:
		counts = migration.counts[(table, label)]
		lines.append(f"  {table}: {label}: {_counts_text(counts)}")
		why = migration.skipped.get((table, label))
		if why:
			lines.append(f"    skipped: {why}")
	if fallback:
		lines.append(f"  Disabled Activity Types: {', '.join(getattr(migration, 'disabled', [])) or 'none'}")
	return "\n".join(lines)


def _counts_text(counts):
	if not counts:
		return "0"
	parts = [f"{counts[s]} {s}" for s in DOCSTATUS.values() if counts.get(s)]
	return ", ".join(parts) + f" (total {sum(counts.values())})"


def format_report(report):
	lines = ["Timesheet migration (#2410) — DRY RUN, nothing was changed", ""]
	lines.append(f"Fallback Activity Type: {report['fallback_activity_type'] or '-'}")
	if report["fallback_problem"]:
		lines.append(f"  Activity Types would NOT be changed: {report['fallback_problem']}.")
	lines.append("")
	lines.append("Would change (per docstatus of the record / of the row's Timesheet):")
	for label, counts in report["changes"].items():
		lines.append(f"  {label}: {_counts_text(counts)}")
		why = report["skipped"].get(label)
		if why:
			lines.append(f"    skipped: {why}")
	lines.append(f"Would disable: {', '.join(report['activity_types_to_disable']) or 'none'}")
	if report["draft_records_without_working_mode"] is not None:
		lines.append(
			f"Draft Timesheet Records still without a Working Mode (asked at submit): {report['draft_records_without_working_mode']}"
		)
	lines.append("")
	failing = report["draft_timesheets_failing"]
	lines.append(
		f"Draft Timesheets checked as for submit: {report['draft_timesheets_checked']}, still failing: {len(failing)}"
	)
	by_error = {}
	for row in failing:
		by_error.setdefault(row["error"], []).append(row["timesheet"])
	for error, names in sorted(by_error.items(), key=lambda item: -len(item[1])):
		shown = ", ".join(names[:LISTED]) + (f" and {len(names) - LISTED} more" if len(names) > LISTED else "")
		lines.append(f"  {len(names)} × {error}")
		lines.append(f"      {shown}")
	changed = report["draft_timesheets_with_changed_amounts"]
	lines.append(f"Draft Timesheets whose costing or billing amount would change on submit: {len(changed)}")
	for row in changed:
		lines.append(
			f"  {row['timesheet']} ({row['employee'] or 'no employee'}): costing {row['before']['costing']} → "
			f"{row['after']['costing']}, billing {row['before']['billing']} → {row['after']['billing']}"
		)
	return "\n".join(lines)
