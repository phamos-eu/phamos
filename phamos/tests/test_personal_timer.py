# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Timesheet timer of the Personal Cockpit (#1572), with Employee-only users.

The Developer Action Panel functions underneath commit; commits are patched out so every
test rolls back.
"""

import unittest
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from phamos.api import personal_cockpit as pc
from phamos.api import personal_timer as timer
from phamos.phamos.page.dev_action_panel import dev_action_panel as dap_module
from phamos.phamos.doctype.stakeholder_meeting.test_stakeholder_meeting import make_implementation
from phamos.phamos.doctype.working_mode.test_working_mode import WORKING_MODE, ensure_working_mode
from phamos.setup.timesheet_activity_type import ensure_fallback_activity_type
from phamos.tests.test_personal_checkin import _ensure_employee, _ensure_user

USER = "tm-a@example.com"
OTHER = "tm-b@example.com"
NO_EMPLOYEE = "tm-c@example.com"
DAP = "phamos.phamos.page.dev_action_panel.dev_action_panel"


class TestPersonalTimer(FrappeTestCase):
	def setUp(self):
		for target in ("frappe.db.commit", "frappe.desk.form.assign_to.notify_assignment"):
			patcher = patch(target)
			patcher.start()
			self.addCleanup(patcher.stop)
		frappe.set_user("Administrator")
		for user in (USER, OTHER, NO_EMPLOYEE):
			_ensure_user(user)
		self.employee = _ensure_employee(USER)
		self.other_employee = _ensure_employee(OTHER)
		# The Employee's own default is no longer read (#2409): every record gets the fallback.
		frappe.db.set_value("Employee", self.employee, "activity_type", self._activity_type())
		self.fallback = ensure_fallback_activity_type()
		ensure_working_mode()
		# Billable (linked to an Implementation), so the Percent Billable picked on stop is kept (#1031).
		self.project = self._project("TM Timer project", implementation=make_implementation().name)
		self.other_project = self._project("TM Other project")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _activity_type(self):
		name = "TM Development"
		if not frappe.db.exists("Activity Type", name):
			frappe.get_doc({"doctype": "Activity Type", "activity_type": name}).insert(ignore_permissions=True)
		return name

	def _project(self, project_name, task_rule="Task is optional", implementation=None):
		return (
			frappe.get_doc(
				{
					"doctype": "Project",
					"project_name": project_name,
					"status": "Open",
					"task_in_timesheet_record": task_rule,
					"percent_billable": "75",
					"project_owner": "Administrator",
					"custom_implementation": implementation,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def _task(self, project, subject="TM task"):
		return frappe.get_doc({"doctype": "Task", "subject": subject, "project": project}).insert(ignore_permissions=True).name

	def _start(self, user=USER, **kwargs):
		frappe.set_user(user)
		args = {"project": self.project, "expected_seconds": 3600, "goal": "Write the report"}
		args.update(kwargs)
		return pc.start_timer(**args)

	def test_no_employee_means_no_timer(self):
		frappe.set_user(NO_EMPLOYEE)
		state = pc.get_timer_state()
		self.assertEqual((state["available"], state["can_start"]), (False, False))
		with self.assertRaises(frappe.ValidationError):
			pc.start_timer(self.project, 3600, "Goal")

	def test_start_creates_the_running_record_like_the_panels(self):
		task = self._task(self.project)
		state = self._start(task=task)
		session = state["session"]
		self.assertEqual((session["state"], session["kind"], session["task"]), ("running", "project", task))
		doc = frappe.get_doc("Timesheet Record", session["name"])
		self.assertEqual((doc.employee, doc.project, doc.goal, doc.expected_time), (self.employee, self.project, "Write the report", 3600))
		self.assertEqual(doc.activity_type, self.fallback)
		self.assertEqual(len(doc.item), 1)
		self.assertFalse(doc.item[0].to_time)
		self.assertFalse(state["can_start"])
		self.assertEqual(session["project_percent_billable"], "75")

	def _gitlab_issue(self, number, parent=None):
		"""Straight into the table: the sync's hooks have no part in this."""
		doc = frappe.get_doc({"doctype": "GitLab Issue", "issue_id": str(number), "title": f"TM issue {number}", "parent_issue": parent})
		doc.name = f"tm-{number}"
		doc.db_insert()
		return doc.name

	def test_start_books_the_gitlab_issue_and_its_parent(self):
		"""As the Developer Action Panel stores them (#2492); the issue needs no linked Project."""
		parent = self._gitlab_issue(1)
		child = self._gitlab_issue(2, parent=parent)
		task = self._task(self.project)
		session = self._start(gitlab_issue=child, task=task)["session"]
		self.assertEqual((session["gitlab_issue"], session["gitlab_issue_title"], session["kind"]), (child, "TM issue 2", "issue"))
		doc = frappe.get_doc("Timesheet Record", session["name"])
		self.assertEqual((doc.gitlab_issue, doc.gitlab_parent_issue, doc.project, doc.task), (child, parent, self.project, task))

		pc.stop_timer(session["name"], "Done", working_mode=WORKING_MODE)
		self.assertEqual(frappe.db.get_value("Timesheet Record", doc.name, ["docstatus", "gitlab_issue"]), (1, child))
		session = self._start(gitlab_issue=parent)["session"]
		self.assertEqual(frappe.db.get_value("Timesheet Record", session["name"], "gitlab_parent_issue"), parent)

	def test_an_unknown_gitlab_issue_starts_nothing(self):
		with self.assertRaises(frappe.ValidationError):
			self._start(gitlab_issue="tm-gone")
		self.assertTrue(pc.get_timer_state()["can_start"])

	# the ToDo it was started from (#2495)

	def _todo(self, description="Write the report", user=USER, **more):
		return frappe.get_doc({"doctype": "ToDo", "allocated_to": user, "description": description, **more}).insert(ignore_permissions=True).name

	def _minutes(self, todo):
		return frappe.db.get_value("ToDo", todo, "cockpit_actual_minutes")

	def test_the_timer_knows_the_todo_it_was_started_from(self):
		todo = self._todo()
		session = self._start(todo=todo)["session"]
		self.assertEqual((session["todo"], session["todo_open"]), (todo, True))
		# Stored, so it is still there for another browser.
		self.assertEqual(pc.get_timer_state()["session"]["todo"], todo)
		pc.stop_timer(session["name"], "Done", working_mode=WORKING_MODE)
		self.assertEqual(frappe.db.get_value("Timesheet Record", session["name"], "todo"), todo)
		self.assertEqual(frappe.db.get_value("ToDo", todo, "status"), "Open")
		self.assertIsNone(self._start()["session"]["todo"])

	def test_only_my_own_open_todo_can_be_linked(self):
		for todo, error in (
			(self._todo(user=OTHER), frappe.PermissionError),
			(self._todo(status="Closed"), frappe.ValidationError),
			("tm-no-todo", frappe.DoesNotExistError),
		):
			with self.subTest(error=error.__name__), self.assertRaises(error):
				self._start(todo=todo)
		self.assertTrue(pc.get_timer_state()["can_start"])

	def test_a_timer_on_a_gitlab_issue_counts_for_my_todo_of_it(self):
		issue = self._gitlab_issue(3)
		about = {"reference_type": "GitLab Issue", "reference_name": issue}
		self._todo(user=OTHER, **about)
		self._todo(status="Closed", **about)
		self.assertIsNone(self._start(gitlab_issue=issue)["session"]["todo"])
		pc.stop_timer(pc.get_timer_state()["session"]["name"], "Done", working_mode=WORKING_MODE)
		mine = self._todo(**about)
		self.assertEqual(self._start(gitlab_issue=issue)["session"]["todo"], mine)

	def test_stop_ticks_the_todo_off_only_when_asked(self):
		todo = self._todo()
		pc.stop_timer(self._start(todo=todo)["session"]["name"], "Half of it", working_mode=WORKING_MODE)
		self.assertEqual(frappe.db.get_value("ToDo", todo, "status"), "Open")
		name = self._start(todo=todo)["session"]["name"]
		with self.assertRaises(frappe.ValidationError):
			pc.stop_timer(name, " ", working_mode=WORKING_MODE, close_todo=1)
		self.assertEqual(frappe.db.get_value("ToDo", todo, "status"), "Open")
		pc.stop_timer(name, "All of it", working_mode=WORKING_MODE, close_todo=1)
		self.assertEqual(frappe.db.get_value("ToDo", todo, "status"), "Closed")

	def test_a_todo_that_went_to_somebody_else_is_not_ticked_off(self):
		todo = self._todo()
		name = self._start(todo=todo)["session"]["name"]
		frappe.db.set_value("ToDo", todo, "allocated_to", OTHER)
		self.assertFalse(pc.get_timer_state()["session"]["todo_open"])
		pc.stop_timer(name, "Done", working_mode=WORKING_MODE, close_todo=1)
		self.assertEqual(frappe.db.get_value("ToDo", todo, "status"), "Open")

	def test_time_before_and_after_a_break_counts_for_the_todo(self):
		todo, task = self._todo(), self._task(self.project)
		doc, outcome, _times = self._stop_after_one_break(track_break=False, todo=todo, task=task)
		extra = outcome["extra_timesheets"][0]
		self.assertEqual(frappe.db.get_value("Timesheet Record", extra, ["todo", "task"]), (todo, task))
		self.assertEqual(self._minutes(todo), 60 + 40)
		# Cancelling a record takes its time off again.
		frappe.set_user("Administrator")
		frappe.get_doc("Timesheet Record", extra).cancel()
		self.assertEqual(self._minutes(todo), 60)

	def test_minutes_of_focus_mode_are_not_counted_twice(self):
		"""Focus from 10 minutes before the timer until its 30th minute: 40 there, 60 on the timer."""
		todo = self._todo()
		end = now_datetime().replace(microsecond=0)
		start = add_to_date(end, minutes=-60)
		frappe.get_doc(
			{
				"doctype": "Focus Session",
				"user": USER,
				"status": "Ended",
				"started_at": add_to_date(start, minutes=-10),
				"ended_at": add_to_date(start, minutes=30),
				"planned_minutes": 40,
				"items": [{"todo": todo, "summary": "x", "actual_minutes": 40}],
			}
		).insert(ignore_permissions=True)
		frappe.db.set_value("ToDo", todo, "cockpit_actual_minutes", 40)
		name = self._start(todo=todo)["session"]["name"]
		for doctype, key in (("Timesheet Record", name), ("Timesheet Record Item", {"parent": name})):
			frappe.db.set_value(doctype, key, "from_time", start)
		pc.stop_timer(name, "Done", working_mode=WORKING_MODE, manual_end_time=str(end))
		self.assertEqual(self._minutes(todo), 70)

	def test_seconds_today_are_my_own_and_of_today(self):
		todo, other = self._todo(), self._todo("Something else")
		noon = f"{frappe.utils.today()} 12:00:00"

		def record(minutes, start=noon, employee=self.employee, docstatus=1, on=todo):
			doc = frappe.new_doc("Timesheet Record")
			doc.update({"employee": employee, "project": self.project, "goal": "x", "from_time": start, "actual_time": minutes * 60, "todo": on})
			doc.name = frappe.generate_hash(length=10)
			doc.docstatus = docstatus
			doc.db_insert()

		record(50)
		record(30, docstatus=0)  # stopped, waits for the time-limit decision
		record(5, docstatus=2)
		record(7, start=add_to_date(noon, days=-1))
		record(9, employee=self.other_employee)
		record(11, on=other)
		frappe.set_user(USER)
		self.assertEqual(timer.seconds_today([todo]), {todo: 80 * 60})
		self.assertEqual(timer.seconds_today([]), {})
		frappe.set_user(NO_EMPLOYEE)
		self.assertEqual(timer.seconds_today([todo]), {})

	def test_a_todo_with_time_on_it_can_be_deleted(self):
		todo = self._todo()
		name = self._start(todo=todo)["session"]["name"]
		pc.stop_timer(name, "Done", working_mode=WORKING_MODE)
		frappe.set_user("Administrator")
		frappe.delete_doc("ToDo", todo)
		self.assertEqual(frappe.db.get_value("Timesheet Record", name, ["docstatus", "todo"]), (1, None))

	def test_a_timer_whose_todo_is_gone_can_be_stopped(self):
		"""Frappe deletes the ToDos of a deleted record without hooks."""
		todo = self._todo()
		name = self._start(todo=todo)["session"]["name"]
		frappe.db.delete("ToDo", {"name": todo})
		self.assertFalse(pc.get_timer_state()["session"]["todo_open"])
		pc.stop_timer(name, "Done", working_mode=WORKING_MODE, close_todo=1)
		self.assertEqual(frappe.db.get_value("Timesheet Record", name, "docstatus"), 1)

	def test_task_rules(self):
		mandatory = self._project("TM Mandatory", task_rule="Task is mandatory")
		with self.assertRaises(frappe.ValidationError):
			self._start(project=mandatory)
		with self.assertRaises(frappe.ValidationError):
			self._start(task=self._task(self.other_project))
		hidden = self._project("TM Hidden", task_rule="Task is hidden")
		state = self._start(project=hidden, task=self._task(hidden))
		self.assertIsNone(state["session"]["task"])

	def test_validation_of_goal_and_expected_time(self):
		with self.assertRaises(frappe.ValidationError):
			self._start(goal="  ")
		with self.assertRaises(frappe.ValidationError):
			self._start(expected_seconds=600)

	def test_a_running_timer_blocks_a_second_start(self):
		self._start()
		with self.assertRaises(frappe.ValidationError):
			self._start(project=self.other_project)

	def _pause(self, name, goal="Coffee with the team", minutes=15):
		return pc.pause_timer(name, break_goal=goal, break_expected_seconds=minutes * 60)

	def test_pause_asks_for_goal_and_estimate(self):
		name = self._start()["session"]["name"]
		with self.assertRaises(frappe.ValidationError):
			pc.pause_timer(name)
		with self.assertRaises(frappe.ValidationError):
			pc.pause_timer(name, break_goal="Coffee", break_expected_seconds=10)
		paused = self._pause(name)["session"]
		self.assertEqual((paused["state"], paused["break_goal"], paused["break_expected"]), ("paused", "Coffee with the team", 900))
		self.assertTrue(paused["break_from"])

	def test_resume_without_tracking_drops_the_break(self):
		name = self._start()["session"]["name"]
		self._pause(name)
		running = pc.resume_timer(name)["session"]
		self.assertEqual((running["state"], running["break_goal"]), ("running", None))
		self.assertIsNone(timer._break_plan(name))
		self.assertEqual(len(frappe.get_doc("Timesheet Record", name).item), 3)
		self.assertFalse(frappe.db.exists("Timesheet Record", {"employee": self.employee, "docstatus": 1}))

	def test_resume_can_track_the_break(self):
		name = self._start()["session"]["name"]
		self._pause(name, goal="Customer call", minutes=20)
		with self.assertRaises(frappe.ValidationError):
			pc.resume_timer(name, track_break=1, break_project=self.other_project)  # result missing
		with self.assertRaisesRegex(frappe.ValidationError, "Working Mode"):
			pc.resume_timer(name, track_break=1, break_project=self.other_project, break_result="Agreed on the scope")
		pc.resume_timer(
			name,
			track_break=1,
			break_project=self.other_project,
			break_result="Agreed on the scope",
			break_activity_type="TM Development", break_working_mode=WORKING_MODE,
		)
		breaks = frappe.get_all(
			"Timesheet Record",
			filters={"employee": self.employee, "project": self.other_project, "docstatus": 1},
			fields=["goal", "result", "percent_billable", "expected_time"],
		)
		self.assertEqual(
			[(b.goal, b.result, b.percent_billable, b.expected_time) for b in breaks],
			[("Customer call", "Agreed on the scope", 0, 1200)],
		)
		self.assertIsNone(timer._break_plan(name))

	def test_stop_submits_and_creates_the_erpnext_timesheet(self):
		name = self._start()["session"]["name"]
		start = frappe.db.get_value("Timesheet Record", name, "from_time")
		frappe.db.set_value("Timesheet Record Item", {"parent": name}, "from_time", add_to_date(start, minutes=-30))
		frappe.db.set_value("Timesheet Record", name, "from_time", add_to_date(start, minutes=-30))
		result = pc.stop_timer(name, "Report written", percent_billable="50", activity_type="TM Development", working_mode=WORKING_MODE)
		self.assertEqual(result["outcome"]["session_state"], "submitted")
		self.assertIsNone(result["state"]["session"])
		doc = frappe.get_doc("Timesheet Record", name)
		self.assertEqual((doc.docstatus, doc.result, doc.percent_billable), (1, "Report written", 50))
		self.assertEqual(doc.working_mode, WORKING_MODE)
		self.assertTrue(doc.timesheet)
		self.assertEqual(
			frappe.get_all("Timesheet Detail", filters={"parent": doc.timesheet}, pluck="custom_working_mode"), [WORKING_MODE]
		)
		self.assertEqual(frappe.db.get_value("Timesheet", doc.timesheet, "employee"), self.employee)

	def test_stop_stores_value_add_next_to_percent_billable(self):
		name = self._start()["session"]["name"]
		pc.stop_timer(name, "Report written", percent_billable="50", value_add="25", activity_type="TM Development", working_mode=WORKING_MODE)
		values = frappe.db.get_value("Timesheet Record", name, ["percent_billable", "value_add"])
		self.assertEqual(tuple(values), (50, 25))

	def test_stop_takes_a_typed_value_add_between_the_steps(self):
		name = self._start()["session"]["name"]
		pc.stop_timer(name, "Done", percent_billable="35", value_add="33", activity_type="TM Development", working_mode=WORKING_MODE)
		values = frappe.db.get_value("Timesheet Record", name, ["percent_billable", "value_add"])
		self.assertEqual(tuple(values), (35, 33))

	def test_stop_rejects_a_value_add_outside_0_to_100(self):
		name = self._start()["session"]["name"]
		for value in ("101", "12.5", "-1"):
			with self.subTest(value=value), self.assertRaises(frappe.ValidationError):
				pc.stop_timer(name, "Done", value_add=value, activity_type="TM Development", working_mode=WORKING_MODE)

	def test_a_tracked_break_stores_its_value_add(self):
		name = self._start()["session"]["name"]
		self._pause(name, goal="Customer call", minutes=20)
		pc.resume_timer(
			name,
			track_break=1,
			break_project=self.other_project,
			break_result="Agreed on the scope",
			break_activity_type="TM Development", break_working_mode=WORKING_MODE,
			break_percent_billable="75",
			break_value_add="50",
		)
		values = frappe.db.get_value(
			"Timesheet Record", {"employee": self.employee, "project": self.other_project, "docstatus": 1}, ["percent_billable", "value_add"]
		)
		self.assertEqual(tuple(values), (75, 50))

	def test_stop_ignores_the_activity_type_sent_and_books_the_fallback(self):
		# Tabs opened before #2409 still send an activity type; the record keeps the fallback.
		name = self._start()["session"]["name"]
		pc.stop_timer(name, "Done", activity_type="TM Development", working_mode=WORKING_MODE)
		doc = frappe.get_doc("Timesheet Record", name)
		self.assertEqual((doc.docstatus, doc.activity_type), (1, self.fallback))
		self.assertEqual(
			frappe.get_all("Timesheet Detail", filters={"parent": doc.timesheet}, pluck="activity_type"), [self.fallback]
		)

	def test_stop_without_an_activity_type_submits(self):
		name = self._start()["session"]["name"]
		pc.stop_timer(name, "Done", working_mode=WORKING_MODE)
		self.assertEqual(
			tuple(frappe.db.get_value("Timesheet Record", name, ["docstatus", "activity_type"])), (1, self.fallback)
		)

	def test_a_tracked_break_gets_the_fallback_activity_type(self):
		name = self._start()["session"]["name"]
		self._pause(name, goal="Customer call", minutes=20)
		pc.resume_timer(
			name,
			track_break=1,
			break_project=self.other_project,
			break_result="Agreed on the scope",
			break_activity_type="TM Development",
			break_working_mode=WORKING_MODE,
		)
		self.assertEqual(
			frappe.db.get_value(
				"Timesheet Record", {"employee": self.employee, "project": self.other_project, "docstatus": 1}, "activity_type"
			),
			self.fallback,
		)

	def test_stop_needs_result_and_working_mode(self):
		name = self._start()["session"]["name"]
		with self.assertRaises(frappe.ValidationError):
			pc.stop_timer(name, " ", working_mode=WORKING_MODE)
		with self.assertRaisesRegex(frappe.ValidationError, "Working Mode"):
			pc.stop_timer(name, "Done", activity_type="TM Development")
		with self.assertRaises(frappe.ValidationError):
			pc.stop_timer(name, "Done", percent_billable="150", activity_type="TM Development", working_mode=WORKING_MODE)
		with self.assertRaises(frappe.ValidationError):
			pc.stop_timer(name, "Done", activity_type="TM Development", working_mode=WORKING_MODE, manual_end_time=str(now_datetime() - timedelta(days=1)))

	def _stop_after_one_break(self, track_break, **start_with):
		"""Work 60 min, break 20 min, work 40 min, Stop; returns the record and the four times."""
		start = now_datetime().replace(microsecond=0) - timedelta(hours=3)
		pause, resume, stop = (add_to_date(start, minutes=m) for m in (60, 80, 120))
		frappe.db.set_single_value("Projects Settings", {"ignore_user_time_overlap": 0, "ignore_employee_time_overlap": 0})
		clock = {"now": start}
		with patch(f"{DAP}.now_datetime", side_effect=lambda: clock["now"]):
			name = self._start(**start_with)["session"]["name"]
			clock["now"] = pause
			self._pause(name)
			clock["now"] = resume
			if track_break:
				pc.resume_timer(name, track_break=1, break_project=self.other_project, break_result="Call held", break_activity_type="TM Development", break_working_mode=WORKING_MODE)
			else:
				pc.resume_timer(name)
			clock["now"] = stop
			outcome = pc.stop_timer(name, "Report written", activity_type="TM Development", working_mode=WORKING_MODE)["outcome"]
		self.assertEqual(outcome["session_state"], "submitted")
		return frappe.get_doc("Timesheet Record", name), outcome, (start, pause, resume, stop)

	def _timesheet_span(self, record):
		row = frappe.get_doc("Timesheet", frappe.db.get_value("Timesheet Record", record, "timesheet")).time_logs[0]
		return (row.from_time, row.to_time)

	def test_stop_after_a_tracked_break_books_each_part_once(self):
		# #1636: the main record ran until Stop and overlapped the break's Timesheet.
		doc, outcome, (start, pause, resume, stop) = self._stop_after_one_break(track_break=True)
		self.assertEqual((doc.docstatus, doc.from_time, doc.to_time, doc.actual_time), (1, start, pause, 3600))
		self.assertEqual(self._timesheet_span(doc.name), (start, pause))
		break_record = frappe.db.get_value("Timesheet Record", {"employee": self.employee, "project": self.other_project, "docstatus": 1})
		self.assertEqual(self._timesheet_span(break_record), (pause, resume))
		self.assertEqual([self._timesheet_span(r) for r in outcome["extra_timesheets"]], [(resume, stop)])

	def test_stop_after_an_untracked_break_books_both_work_parts(self):
		# #1636: the record for the work after the break overlapped the main record.
		doc, outcome, (start, pause, resume, stop) = self._stop_after_one_break(track_break=False)
		self.assertEqual((doc.from_time, doc.to_time), (start, pause))
		self.assertEqual(self._timesheet_span(doc.name), (start, pause))
		self.assertEqual([self._timesheet_span(r) for r in outcome["extra_timesheets"]], [(resume, stop)])
		# The record for the work after the break keeps the Working Mode, also on its Timesheet row (#2408).
		extra = outcome["extra_timesheets"][0]
		self.assertEqual(frappe.db.get_value("Timesheet Record", extra, "working_mode"), WORKING_MODE)
		timesheet = frappe.db.get_value("Timesheet Record", extra, "timesheet")
		self.assertEqual(frappe.db.get_value("Timesheet Detail", {"parent": timesheet}, "custom_working_mode"), WORKING_MODE)

	def test_someone_elses_record_cannot_be_touched(self):
		name = self._start(user=OTHER)["session"]["name"]
		frappe.set_user(USER)
		for call in (
			lambda: self._pause(name),
			lambda: pc.resume_timer(name),
			lambda: pc.stop_timer(name, "Hijacked", activity_type="TM Development", working_mode=WORKING_MODE),
			lambda: pc.continue_timer_with_available_hours(name),
			lambda: pc.notify_timer_account_manager(name),
			lambda: pc.discard_timer_draft(name),
		):
			with self.assertRaises(frappe.PermissionError):
				call()
		self.assertEqual(len(frappe.get_doc("Timesheet Record", name).item), 1)

	def test_empty_drafts_block_and_can_be_discarded(self):
		draft = frappe.get_doc(
			{
				"doctype": "Timesheet Record",
				"employee": self.employee,
				"project": self.project,
				"goal": "Old draft",
				"expected_time": 3600,
				"from_time": now_datetime(),
			}
		).insert(ignore_permissions=True)
		frappe.set_user(USER)
		state = pc.get_timer_state()
		self.assertFalse(state["can_start"])
		self.assertEqual([d["name"] for d in state["blocking_drafts"]], [draft.name])
		self.assertTrue(pc.discard_timer_draft(draft.name)["can_start"])
		self.assertFalse(frappe.db.exists("Timesheet Record", draft.name))

	def test_drafts_with_time_are_not_discarded(self):
		name = self._start()["session"]["name"]
		with self.assertRaises(frappe.ValidationError):
			pc.discard_timer_draft(name)

	@unittest.skipUnless(
		hasattr(dap_module, "compute_time_limit_status"),
		"booking limits per Implementation are not on this branch (version-15)",
	)
	def test_time_limit_exceeded_waits_for_a_decision(self):
		name = self._start()["session"]["name"]
		exceeds = {"exceeds": True, "remaining_hours": 0.5, "requested_hours": 1.0, "limit_hours": 10}
		with patch(f"{DAP}.compute_time_limit_status", return_value=dict(exceeds)), patch.object(
			timer, "compute_time_limit_status", return_value=dict(exceeds)
		):
			result = pc.stop_timer(name, "Report written", activity_type="TM Development", working_mode=WORKING_MODE)
			self.assertTrue(result["outcome"]["exceeds"])
			session = result["state"]["session"]
			self.assertEqual(session["state"], "limit_exceeded")
			self.assertEqual(session["limit"]["remaining_hours"], 0.5)
		with patch.object(timer, "submit_at_available_hours") as submit:
			pc.continue_timer_with_available_hours(name)
		submit.assert_called_once_with(name)

	def test_closed_but_not_submitted_is_shown_as_stopped(self):
		# version-15 (#1767): a record closed in Desk but not submitted is no time-limit case.
		name = self._start()["session"]["name"]
		for row in frappe.get_all("Timesheet Record Item", filters={"parent": name}, pluck="name"):
			frappe.db.set_value("Timesheet Record Item", row, "to_time", now_datetime())
		frappe.db.set_value("Timesheet Record", name, "result", "Closed in Desk")
		state = pc.get_timer_state()
		self.assertEqual((state["session"]["name"], state["session"]["state"]), (name, "stopped"))
		self.assertIsNone(state["session"]["limit"])
		self.assertFalse(state["can_start"])

	def test_options_list_my_and_recent_projects(self):
		frappe.get_doc(
			{"doctype": "ToDo", "allocated_to": USER, "reference_type": "Project", "reference_name": self.other_project, "description": "Assigned"}
		).insert(ignore_permissions=True)
		name = self._start()["session"]["name"]
		pc.stop_timer(name, "Done", activity_type="TM Development", working_mode=WORKING_MODE)
		options = pc.get_timer_options()
		self.assertIn(self.other_project, [p.name for p in options["my_projects"]])
		self.assertEqual([p.name for p in options["recent_projects"]], [self.project])
		# No dialog asks for an activity type any more (#2409).
		self.assertNotIn("activity_types", options)
		self.assertNotIn("default_activity_type", options)
		self.assertNotIn("default_activity_type", pc.get_timer_state())
		self.assertIn(WORKING_MODE, [mode.name for mode in options["working_modes"]])
		self.assertIn(self.project, [p.name for p in pc.search_timer_projects("TM Timer")])
		info = pc.get_timer_project_info(self.project)
		self.assertEqual((info["task_rule"], info["percent_billable"]), ("Task is optional", "75"))

	def test_changes_are_published_to_the_employees_user(self):
		with patch("frappe.publish_realtime") as publish:
			self._start()
		users = {c.kwargs.get("user") for c in publish.call_args_list if c.args[0] == "cockpit_timer_changed"}
		self.assertEqual(users, {USER})

	# the reminder to start a timer (#2494)

	def _checked_in(self, since):
		patcher = patch.object(timer.personal_checkin, "checked_in_since", return_value=since)
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_idle_since_the_check_in_or_the_end_of_my_last_timer(self):
		checked_in = add_to_date(now_datetime(), hours=-2)
		self._checked_in(checked_in)
		# A colleague's timer that ended meanwhile is not mine.
		other = self._start(user=OTHER)["session"]["name"]
		pc.stop_timer(other, "Done", working_mode=WORKING_MODE)
		frappe.set_user(USER)
		self.assertEqual(pc.get_timer_state()["idle_since"], checked_in)

		state = self._start()
		self.assertIsNone(state["idle_since"])
		name = state["session"]["name"]
		self.assertIsNone(self._pause(name)["idle_since"])
		state = pc.stop_timer(name, "Done", working_mode=WORKING_MODE)["state"]
		ended = max(row.to_time for row in frappe.get_doc("Timesheet Record", name).item)
		self.assertGreater(ended, checked_in)
		self.assertEqual(state["idle_since"], ended)

	def test_no_idle_time_without_a_check_in_or_while_a_draft_blocks(self):
		self._checked_in(None)
		frappe.set_user(USER)
		self.assertIsNone(pc.get_timer_state()["idle_since"])
		self._checked_in(add_to_date(now_datetime(), hours=-2))
		self.assertIsNotNone(pc.get_timer_state()["idle_since"])
		with patch.object(timer, "_blocking_drafts", return_value=[{"name": "TR-DRAFT"}]):
			self.assertIsNone(pc.get_timer_state()["idle_since"])
