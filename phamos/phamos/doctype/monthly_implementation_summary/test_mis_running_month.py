# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt
"""MIS of the running month: created on the 1st (empty), filled as timesheets are saved."""

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import frappe
from frappe.model.document import Document
from phamos.tests.compat import FrappeTestCase

from phamos.phamos.doctype.monthly_implementation_summary import (
	create_monthly_implementation_summaries as cmis,
)
from phamos.phamos.doctype.monthly_implementation_summary import (
	monthly_implementation_summary as mis,
)

CMIS = "phamos.phamos.doctype.monthly_implementation_summary.create_monthly_implementation_summaries"
MIS = "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary"


def _empty_timesheet_query():
	q = MagicMock()
	for m in ("from_", "inner_join", "on", "select", "distinct", "where"):
		getattr(q, m).return_value = q
	q.run.return_value = []
	return q


class TestMisCreationSchedule(FrappeTestCase):
	def _run_on(self, day):
		with patch(f"{CMIS}.today", return_value=day), patch(
			f"{CMIS}._run_mis_creation_for_period"
		) as run:
			cmis.create_monthly_implementation_summaries()
		return run.call_args_list

	def test_first_of_month_creates_last_month_then_running_month_empty(self):
		calls = self._run_on("2026-12-01")
		self.assertEqual(len(calls), 2)
		self.assertEqual(calls[0].args, ("2026", "November"))
		self.assertFalse(calls[0].kwargs.get("allow_empty", False))
		self.assertEqual(calls[1].args, ("2026", "December"))
		self.assertTrue(calls[1].kwargs.get("allow_empty"))

	def test_first_of_january_falls_back_to_december_of_last_year(self):
		calls = self._run_on("2027-01-01")
		self.assertEqual(calls[0].args, ("2026", "December"))
		self.assertEqual(calls[1].args, ("2027", "January"))

	def test_mid_month_only_makes_sure_the_running_month_exists(self):
		calls = self._run_on("2026-12-15")
		self.assertEqual(len(calls), 1)
		self.assertEqual(calls[0].args, ("2026", "December"))
		self.assertTrue(calls[0].kwargs.get("allow_empty"))

	def test_manual_run_allows_empty_only_for_running_or_future_month(self):
		with patch(f"{CMIS}.today", return_value="2026-12-10"):
			self.assertTrue(cmis._period_is_current_or_future("2026", "December"))
			self.assertTrue(cmis._period_is_current_or_future("2027", "January"))
			self.assertFalse(cmis._period_is_current_or_future("2026", "November"))


class TestMisCreationEligibility(FrappeTestCase):
	def _audit(self, projects, allow_empty):
		with patch(f"{CMIS}.frappe.get_all", return_value=projects), patch.object(
			frappe, "qb", _empty_timesheet_query()
		):
			return cmis._implementation_timesheet_audit("IMP-X", "2026", "December", allow_empty=allow_empty)

	def test_running_month_is_created_without_timesheets(self):
		ok, audit = self._audit(["PROJ-1"], allow_empty=True)
		self.assertTrue(ok)
		self.assertEqual(audit["reason"], "running_month_created_empty")

	def test_past_month_still_needs_timesheets(self):
		ok, audit = self._audit(["PROJ-1"], allow_empty=False)
		self.assertFalse(ok)
		self.assertEqual(audit["reason"], "no_timesheets_non_cancelled_in_period_on_implementation_projects")

	def test_implementation_without_projects_gets_no_mis_even_when_empty_allowed(self):
		ok, audit = self._audit([], allow_empty=True)
		self.assertFalse(ok)
		self.assertEqual(audit["reason"], "no_projects_linked_to_implementation")


def _log(project="PROJ-1", hours=2, billing_hours=2, is_billable=1):
	return frappe._dict(project=project, hours=hours, billing_hours=billing_hours, is_billable=is_billable)


def _ts(**kw):
	d = frappe._dict(
		start_date="2026-12-01", total_hours=2, total_billable_hours=2,
		custom_rating="", note="", employee="EMP-1",
		time_logs=[_log()],
	)
	d.update(kw)
	return d


class TestTimesheetSaveRefreshesMis(FrappeTestCase):
	def _save(self, before, after):
		doc = MagicMock()
		doc.get_doc_before_save.return_value = before
		doc.get.side_effect = lambda k, default=None: after.get(k, default)
		with patch(f"{MIS}.refresh_mis_hours_on_timesheet_change") as refresh:
			mis.refresh_mis_on_timesheet_save(doc)
		if refresh.called:
			self.assertTrue(refresh.call_args.kwargs.get("running_month_only"))
		return refresh.called

	def test_new_draft_timesheet_refreshes_its_mis(self):
		self.assertTrue(self._save(None, _ts()))

	def test_changed_hours_refresh_the_mis(self):
		self.assertTrue(self._save(_ts(), _ts(time_logs=[_log(hours=3, billing_hours=3)])))

	def test_moved_to_another_project_refreshes_the_mis(self):
		self.assertTrue(self._save(_ts(), _ts(time_logs=[_log("PROJ-2")])))

	def test_hours_moved_between_projects_refresh_the_mis(self):
		# same totals and same projects, but the MIS rows are per project (#2275)
		before = _ts(time_logs=[_log("PROJ-1", 3, 3), _log("PROJ-2", 1, 1)])
		after = _ts(time_logs=[_log("PROJ-1", 1, 1), _log("PROJ-2", 3, 3)])
		self.assertTrue(self._save(before, after))

	def test_billable_flag_change_refreshes_the_mis(self):
		self.assertTrue(self._save(_ts(), _ts(time_logs=[_log(is_billable=0)])))

	def test_save_without_visible_change_does_not_touch_the_mis(self):
		self.assertFalse(self._save(_ts(), _ts()))

	def test_draft_save_only_refreshes_running_month_draft_mis(self):
		doc = MagicMock()
		doc.flags.get.return_value = None
		drafts = [
			# made on 1 Dec for December → running month
			frappe._dict(name="MIS-NEW", creation="2026-12-01 03:00:00", year="2026", month="December"),
			# made on 1 Dec for November → old way, left alone
			frappe._dict(name="MIS-OLD", creation="2026-12-01 03:00:00", year="2026", month="November"),
		]
		with patch(f"{MIS}._mis_names_for_timesheet", return_value=["MIS-NEW", "MIS-OLD", "MIS-OPEN"]), patch(
			f"{MIS}.frappe.get_all", return_value=drafts
		) as get_all, patch(f"{MIS}.frappe.enqueue") as enqueue, patch(
			f"{MIS}.refresh_mis_timesheet_hours"
		) as refresh:
			mis.refresh_mis_hours_on_timesheet_change(doc, running_month_only=True)
		self.assertEqual(get_all.call_args.kwargs["filters"]["docstatus"], 0)
		self.assertEqual([c.kwargs["mis_name"] for c in enqueue.call_args_list], ["MIS-NEW"])
		refresh.assert_not_called()

	def test_refresh_is_queued_after_commit_not_run_in_the_timesheet_transaction(self):
		doc = MagicMock()
		doc.flags.get.return_value = None
		with patch(f"{MIS}._mis_names_for_timesheet", return_value=["MIS-A"]), patch(
			f"{MIS}.frappe.enqueue"
		) as enqueue, patch(f"{MIS}.refresh_mis_timesheet_hours") as refresh:
			mis.refresh_mis_hours_on_timesheet_change(doc)
		refresh.assert_not_called()
		kw = enqueue.call_args.kwargs
		self.assertTrue(enqueue.call_args.args[0].endswith(".refresh_mis_timesheet_hours_job"))
		self.assertTrue(kw["enqueue_after_commit"])
		self.assertEqual(kw["mis_name"], "MIS-A")

	def test_caller_that_refreshes_itself_is_not_queued_again(self):
		doc = MagicMock()
		doc.flags.get.return_value = "MIS-A"
		with patch(f"{MIS}._mis_names_for_timesheet", return_value=["MIS-A"]), patch(
			f"{MIS}.frappe.enqueue"
		) as enqueue:
			mis.refresh_mis_hours_on_timesheet_change(doc)
		enqueue.assert_not_called()

	def test_job_retries_when_two_refreshes_collide(self):
		with patch(f"{MIS}.frappe.db.exists", return_value=True), patch(
			f"{MIS}.refresh_mis_timesheet_hours",
			side_effect=[frappe.TimestampMismatchError("changed"), None],
		) as refresh, patch(f"{MIS}.frappe.db.commit") as commit, patch(f"{MIS}.frappe.db.rollback") as rb:
			mis.refresh_mis_timesheet_hours_job("MIS-A")
		self.assertEqual(refresh.call_count, 2)
		rb.assert_called_once()
		commit.assert_called_once()

	def test_job_skips_a_deleted_mis(self):
		with patch(f"{MIS}.frappe.db.exists", return_value=False), patch(
			f"{MIS}.refresh_mis_timesheet_hours"
		) as refresh:
			mis.refresh_mis_timesheet_hours_job("MIS-GONE")
		refresh.assert_not_called()

	def test_deleted_draft_timesheet_leaves_only_the_running_month_draft_mis(self):
		doc = MagicMock()
		doc.name = "TS-GONE"
		doc.flags.get.return_value = None
		drafts = [
			frappe._dict(name="MIS-NEW", creation="2026-12-01 03:00:00", year="2026", month="December"),
			frappe._dict(name="MIS-OLD", creation="2026-12-01 03:00:00", year="2026", month="November"),
		]
		with patch(f"{MIS}._mis_names_for_timesheet", return_value=["MIS-NEW", "MIS-OLD"]), patch(
			f"{MIS}.frappe.get_all", return_value=drafts
		), patch(f"{MIS}.refresh_mis_timesheet_hours") as refresh, patch(f"{MIS}.frappe.db.savepoint"):
			mis.refresh_mis_on_timesheet_trash(doc)
		refresh.assert_called_once_with("MIS-NEW", exclude_timesheet="TS-GONE")

	def test_refresh_leaves_out_the_excluded_timesheet(self):
		mis_doc = MagicMock()
		mis_doc.docstatus = 0
		mis_doc.is_closed.return_value = False
		mis_doc.flags = frappe._dict()
		with patch(f"{MIS}.frappe.get_doc", return_value=mis_doc):
			mis.refresh_mis_timesheet_hours("MIS-NEW", exclude_timesheet="TS-GONE")
		self.assertEqual(mis_doc.flags.exclude_timesheets, {"TS-GONE"})
		mis_doc.set_timesheets_table.assert_called_once()
		mis_doc.save.assert_called_once()
		self.assertTrue(mis_doc.flags.timesheet_refresh)

	def _refresh(self, rows, docstatus=0, billable_hours=0, manual=0):
		mis_doc = MagicMock()
		mis_doc.docstatus = docstatus
		mis_doc.is_closed.return_value = False
		mis_doc.flags = frappe._dict()
		mis_doc.billable_hours = billable_hours
		mis_doc.billable_hours_manual = manual
		mis_doc.total_hours = 99

		def set_rows():
			mis_doc.timesheets_table = [frappe._dict(total_hours=t, billable_hours=b) for t, b in rows]

		mis_doc.set_timesheets_table.side_effect = set_rows
		with patch(f"{MIS}.frappe.get_doc", return_value=mis_doc):
			mis.refresh_mis_timesheet_hours("MIS-NEW")
		return mis_doc

	def test_refresh_sums_the_timesheet_rows(self):
		mis_doc = self._refresh([(3, 2), (4, 1)], billable_hours=1)
		self.assertEqual((mis_doc.total_hours, mis_doc.billable_hours), (7, 3))
		self.assertTrue(mis_doc.flags.billable_from_timesheets)

	def test_last_timesheet_gone_sets_the_hours_to_zero(self):
		# validate keeps the old totals of an empty table, so the refresh must zero them
		mis_doc = self._refresh([], billable_hours=5)
		self.assertEqual((mis_doc.total_hours, mis_doc.billable_hours), (0, 0))

	def test_typed_billable_hours_stay_on_refresh(self):
		mis_doc = self._refresh([(3, 3), (4, 4)], billable_hours=5, manual=1)
		self.assertEqual((mis_doc.total_hours, mis_doc.billable_hours), (7, 5))
		self.assertFalse(mis_doc.flags.billable_from_timesheets)

	def test_typed_billable_hours_of_a_submitted_mis_stay_within_total_hours(self):
		mis_doc = self._refresh([(2, 2)], docstatus=1, billable_hours=5, manual=1)
		self.assertEqual((mis_doc.total_hours, mis_doc.billable_hours), (2, 2))

	def test_running_month_mis_is_told_apart_by_creation_date(self):
		self.assertTrue(mis._is_running_month_mis("2026-12-01 03:00:00", "2026", "December"))
		self.assertTrue(mis._is_running_month_mis("2026-11-20 10:00:00", "2026", "December"))
		self.assertFalse(mis._is_running_month_mis("2026-12-01 03:00:00", "2026", "November"))
		self.assertFalse(mis._is_running_month_mis("2027-01-03 09:00:00", "2026", "December"))
		self.assertFalse(mis._is_running_month_mis(None, "2026", "December"))

	def test_submit_and_cancel_still_refresh_open_mis(self):
		doc = MagicMock()
		doc.flags.get.return_value = None
		with patch(f"{MIS}._mis_names_for_timesheet", return_value=["MIS-DRAFT", "MIS-OPEN"]), patch(
			f"{MIS}.frappe.enqueue"
		) as enqueue:
			mis.refresh_mis_hours_on_timesheet_change(doc)
		self.assertEqual([c.kwargs["mis_name"] for c in enqueue.call_args_list], ["MIS-DRAFT", "MIS-OPEN"])

	def test_timesheet_hooks_are_wired(self):
		events = frappe.get_hooks("doc_events").get("Timesheet") or {}
		self.assertIn(f"{MIS}.refresh_mis_on_timesheet_save", events.get("on_update", []))
		self.assertIn(f"{MIS}.refresh_mis_hours_on_timesheet_change", events.get("on_submit", []))
		self.assertIn(f"{MIS}.refresh_mis_hours_on_timesheet_change", events.get("on_cancel", []))
		self.assertIn(f"{MIS}.refresh_mis_on_timesheet_trash", events.get("on_trash", []))

	def test_failed_refresh_on_delete_is_undone_and_logged(self):
		doc = MagicMock()
		doc.name = "TS-GONE"
		with patch(f"{MIS}._mis_names_for_timesheet", return_value=["MIS-A"]), patch(
			f"{MIS}._running_month_draft_mis", return_value=["MIS-A"]
		), patch(
			f"{MIS}.refresh_mis_timesheet_hours", side_effect=Exception("boom")
		), patch(f"{MIS}.frappe.log_error") as log, patch(f"{MIS}.frappe.db.rollback") as rb, patch(
			f"{MIS}.frappe.db.savepoint"
		):
			mis.refresh_mis_on_timesheet_trash(doc)
		rb.assert_called_once_with(save_point="mis_refresh")
		log.assert_called_once()


class TestApproveKeepsApprovals(FrappeTestCase):
	def test_failed_refresh_after_approve_keeps_the_approvals(self):
		mis_doc = MagicMock()
		mis_doc.name = "MIS-A"
		mis_doc.timesheets_table = [frappe._dict(timesheet="TS-1")]
		ts_doc = MagicMock()
		ts_doc.docstatus = 0
		ts_doc.flags = frappe._dict()
		with patch(f"{MIS}.frappe.get_doc", side_effect=lambda dt, name: mis_doc if dt != "Timesheet" else ts_doc), patch(
			f"{MIS}.frappe.db.exists", return_value=True
		), patch(f"{MIS}._timesheet_is_pending_for_approval", return_value=True), patch(
			f"{MIS}.refresh_mis_timesheet_hours", side_effect=Exception("boom")
		), patch(f"{MIS}.frappe.db.commit") as commit, patch(f"{MIS}.frappe.db.rollback") as rb, patch(
			f"{MIS}.frappe.log_error"
		) as log, patch(f"{MIS}.frappe.enqueue") as enqueue:
			result = mis.approve_timesheets_in_mis("MIS-A", ["TS-1"])
		ts_doc.submit.assert_called_once()
		self.assertEqual(result["approved"], 1)
		commit.assert_called_once()  # the approvals, before the refresh
		rb.assert_called_once()
		log.assert_called_once()
		self.assertEqual(enqueue.call_args.kwargs["mis_name"], "MIS-A")

	def test_enqueued_job_path_resolves_and_takes_mis_name(self):
		import inspect

		job = frappe.get_attr(f"{MIS}.refresh_mis_timesheet_hours_job")
		self.assertIn("mis_name", inspect.signature(job).parameters)


@contextmanager
def _commits_on_a_savepoint():
	"""Commit and rollback work on a savepoint, because a real commit would leave the test's records on the site."""
	db_rollback = frappe.db.rollback
	frappe.db.savepoint("last_commit")
	with patch.object(frappe.db, "commit", side_effect=lambda: frappe.db.savepoint("last_commit")), patch.object(
		frappe.db, "rollback", side_effect=lambda: db_rollback(save_point="last_commit")
	):
		yield


class TestFailedApprovalIsUndone(FrappeTestCase):
	"""A Timesheet that fails late in its submit already has docstatus 1 in the database. It must go back to
	Draft, or it is billed although the popup says "Failed"."""

	def setUp(self):
		activity_type = frappe.get_doc(
			{"doctype": "Activity Type", "activity_type": "_Test MIS Failed Approval"}
		).insert()
		self.bad, self.good = (self._make_timesheet(activity_type.name, hour) for hour in (9, 11))
		self.mis = frappe.get_doc({
			"doctype": "Monthly Implementation Summary", "name": "_T-MIS-FAILED-APPROVAL",
			"timesheets_table": [{"timesheet": name} for name in (self.bad, self.good)],
		})
		self.mis.db_insert()
		self.mis.set_parent_in_children()
		for row in self.mis.timesheets_table:
			row.db_insert()

	def tearDown(self):
		frappe.db.rollback()

	def _make_timesheet(self, activity_type, hour):
		return frappe.get_doc({
			"doctype": "Timesheet",
			"time_logs": [{
				"activity_type": activity_type, "hours": 1,
				"from_time": f"2031-03-03 {hour:02}:00:00", "to_time": f"2031-03-03 {hour + 1:02}:00:00",
			}],
		}).insert().name

	def _docstatus(self, name):
		return frappe.db.get_value("Timesheet", name, "docstatus")

	def _approve(self, *timesheets):
		"""The on_submit hook fails for self.bad."""
		seen_in_hook = {}

		def hook(doc, method=None):
			seen_in_hook[doc.name] = self._docstatus(doc.name)
			if doc.name == self.bad:
				raise frappe.ValidationError("boom")

		with _commits_on_a_savepoint(), patch(
			f"{MIS}.refresh_mis_hours_on_timesheet_change", side_effect=hook
		), patch(f"{MIS}.refresh_mis_timesheet_hours"):
			result = mis.approve_timesheets_in_mis(self.mis.name, list(timesheets))
		self.assertEqual(seen_in_hook[self.bad], 1)  # it did fail after the docstatus was written
		return result

	def _assert_only_the_good_one_is_submitted(self, result):
		self.assertEqual((result["approved"], result["failed"]), (1, 1))
		self.assertEqual(result["failed_details"], [{"timesheet": self.bad, "error": "boom"}])
		self.assertEqual(self._docstatus(self.bad), 0)
		self.assertEqual(self._docstatus(self.good), 1)

	def test_failed_timesheet_before_an_approved_one_stays_a_draft(self):
		self._assert_only_the_good_one_is_submitted(self._approve(self.bad, self.good))

	def test_failed_timesheet_after_an_approved_one_stays_a_draft(self):
		self._assert_only_the_good_one_is_submitted(self._approve(self.good, self.bad))

	def test_failed_timesheet_alone_stays_a_draft(self):
		result = self._approve(self.bad)
		self.assertEqual((result["approved"], result["failed"]), (0, 1))
		self.assertEqual(self._docstatus(self.bad), 0)


class TestFailedDeliveryNoteOrInvoiceIsUndone(FrappeTestCase):
	"""The same for the Delivery Notes and Sales Invoices that the two Create popups submit."""

	MIS_NAME = "_T-MIS-FAILED-SUBMIT"

	def setUp(self):
		frappe.get_doc({"doctype": "Monthly Implementation Summary", "name": self.MIS_NAME}).db_insert()

	def tearDown(self):
		frappe.db.rollback()

	def _submit(self, doctype, submit, names):
		"""Bare records through the real submit(), without the validations of ERPNext, which would need a whole
		company. on_submit fails for the names with BAD and shows a message for the others."""
		for name in names:
			frappe.get_doc(
				{"doctype": doctype, "name": name, "custom_monthly_implementation_summary": self.MIS_NAME}
			).db_insert()
		seen_in_on_submit = {}

		def run_method(doc, method, *args, **kwargs):
			if method == "on_submit":
				seen_in_on_submit[doc.name] = frappe.db.get_value(doctype, doc.name, "docstatus")
				if "BAD" in doc.name:
					frappe.msgprint("a warning")
					frappe.throw("Account is disabled:<br><strong>4185 - P</strong>")
				frappe.msgprint(f"note for {doc.name}")

		frappe.clear_messages()
		with _commits_on_a_savepoint(), patch.object(Document, "run_method", run_method), patch.object(
			Document, "_validate"
		), patch.object(Document, "_validate_links"):
			result = submit(self.MIS_NAME, names)
		self.assertEqual(seen_in_on_submit, dict.fromkeys(names, 1))  # all got past writing the docstatus
		return result

	def _check(self, doctype, submit, fieldname):
		for names in (["_T-1-BAD", "_T-1-GOOD"], ["_T-2-GOOD", "_T-2-BAD"], ["_T-3-BAD"]):
			with self.subTest(names=names):
				result = self._submit(doctype, submit, names)
				bad = [name for name in names if "BAD" in name]
				self.assertEqual(result["submitted"], len(names) - 1)
				self.assertEqual(result["failed"], 1)
				# plain text for the popup that names the document...
				self.assertEqual(
					result["failed_details"], [{fieldname: bad[0], "error": "Account is disabled: 4185 - P"}]
				)
				# ...and no second popup for it, only what the submitted ones had to say
				self.assertEqual(
					[m.message for m in frappe.local.message_log],
					[f"note for {name}" for name in names if name not in bad],
				)
				for name in names:
					self.assertEqual(
						frappe.db.get_value(doctype, name, "docstatus"), 0 if name in bad else 1, name
					)

	def test_failed_delivery_note_stays_a_draft(self):
		self._check("Delivery Note", mis.submit_delivery_notes_in_mis, "delivery_note")

	def test_failed_sales_invoice_stays_a_draft(self):
		self._check("Sales Invoice", mis.submit_sales_invoices_in_mis, "sales_invoice")

	def test_error_text_without_a_thrown_message(self):
		frappe.clear_messages()
		self.assertEqual(mis._take_error_text(frappe.PermissionError(), 0), "PermissionError")
		# missing mandatory fields: the messages are readable, the exception "[Project, PROJ-1]: project_owner" is not
		frappe.msgprint("Value missing for Project: Project Owner")
		error = frappe.MandatoryError("[Project, PROJ-1]: project_owner")
		self.assertEqual(mis._take_error_text(error, 0), "Value missing for Project: Project Owner")
		self.assertEqual(frappe.local.message_log, [])


class TestMisAssignmentNotResent(FrappeTestCase):
	def _on_update(self, open_todo_exists, month="December", timesheet_refresh=False):
		doc = frappe.get_doc({
			"doctype": "Monthly Implementation Summary", "implementation": "IMP-X",
			"year": "2026", "month": month,
		})
		doc.name = "MIS-TEST"
		doc.flags.timesheet_refresh = timesheet_refresh
		doc.creation = "2026-12-01 03:00:00"
		with patch(f"{MIS}.frappe.db.get_value", return_value="am@example.com"), patch(
			f"{MIS}.frappe.db.exists", return_value=open_todo_exists
		), patch(f"{MIS}.frappe.db.delete"), patch(f"{MIS}.add_assignment") as assign:
			doc.on_update()
		return assign.called

	def test_open_assignment_is_kept_on_refresh(self):
		self.assertFalse(self._on_update(open_todo_exists=True))

	def test_missing_assignment_is_created(self):
		self.assertTrue(self._on_update(open_todo_exists=False))

	def test_old_way_mis_keeps_reassigning_on_save(self):
		self.assertTrue(self._on_update(open_todo_exists=True, month="November"))

	def test_old_way_mis_is_not_reassigned_by_a_timesheet_refresh(self):
		# else every Timesheet submit in that month sends the account manager a new assignment
		self.assertFalse(self._on_update(open_todo_exists=True, month="November", timesheet_refresh=True))

	def test_assignment_closed_by_the_manager_is_not_reopened(self):
		doc = frappe.get_doc({
			"doctype": "Monthly Implementation Summary", "implementation": "IMP-X",
			"year": "2026", "month": "December",
		})
		doc.name = "MIS-TEST"
		doc.creation = "2026-12-01 03:00:00"
		with patch(f"{MIS}.frappe.db.get_value", return_value="am@example.com"), patch(
			f"{MIS}.frappe.db.exists", return_value=True
		) as exists, patch(f"{MIS}.frappe.db.delete"), patch(f"{MIS}.add_assignment"):
			doc.on_update()
		self.assertEqual(exists.call_args.args[1]["status"], ["!=", "Cancelled"])
