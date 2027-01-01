# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""My day in Ophice (#2488): priorities, GitLab issues in work, today's appointments.

No request goes to Mailcow: the reader is patched in every calendar test.
"""

from datetime import date, datetime
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase
from pytz import UTC

from phamos.api import ophice_today, personal_timer
from phamos.mailcow_integration.caldav import slot_cache
from phamos.tests.test_cockpits_day_plan import _ensure_user


USER = "ot-a@example.com"
OTHER = "ot-b@example.com"


class TestOphiceToday(FrappeTestCase):
	def setUp(self):
		mute = patch("frappe.desk.form.assign_to.notify_assignment")
		mute.start()
		self.addCleanup(mute.stop)
		frappe.set_user("Administrator")
		_ensure_user(USER)
		_ensure_user(OTHER)
		frappe.set_user(USER)
		# The cache outlives the rollback.
		frappe.cache.delete_value(f"ophice_calendar_down:{USER}")
		self.addCleanup(frappe.cache.delete_value, f"ophice_calendar_down:{USER}")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _gitlab(self, number, labels="Working", email=USER, **more):
		"""Straight into the table: the sync's hooks have no part in this."""
		doc = frappe.get_doc(
			{
				"doctype": "GitLab Issue",
				"issue_id": str(number),
				"title": f"Issue {number}",
				"state": "opened",
				"labels": labels,
				"assignee_email": email,
				"issue_url": f"https://git.example.com/{number}",
				**more,
			}
		)
		doc.name = f"ot-{number}"
		doc.db_insert()
		return doc.name

	def test_nobody_without_the_ophice_gets_anything(self):
		"""Not one of the functions answers a guest or a customer's login."""
		frappe.set_user("Administrator")
		customer = frappe.get_doc(
			{"doctype": "User", "email": "ot-web@example.com", "first_name": "OT", "user_type": "Website User", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
		calls = [
			(ophice_today.get_today,),
			(ophice_today.add_priority, "x"),
			(ophice_today.find_todos, "x"),
			(ophice_today.plan_today, "x"),
			(ophice_today.unplan_today, "x"),
			(ophice_today.set_done, "x"),
			(ophice_today.get_gitlab_in_work,),
			(ophice_today.plan_gitlab_issue, "x"),
			(ophice_today.get_appointments,),
		]
		for user in ("Guest", customer.name):
			frappe.set_user(user)
			for function, *args in calls:
				with self.subTest(user=user, function=function.__name__):
					self.assertRaisesRegex(frappe.PermissionError, "Ophice", function, *args)

	# priorities

	def test_add_tick_off_and_open_again(self):
		first = ophice_today.add_priority("Call <b>Ben</b>")["items"][0]
		self.assertEqual(first["summary"], "Call <b>Ben</b>")
		self.assertFalse(first["done"])
		self.assertTrue(ophice_today.set_done(first["todo"])["items"][0]["done"])
		self.assertEqual(frappe.db.get_value("ToDo", first["todo"], "status"), "Closed")
		self.assertFalse(ophice_today.set_done(first["todo"], 0)["items"][0]["done"])

	def test_my_other_open_todos_stay_in_reach(self):
		"""All of them, also without a date, and also once something is planned (PM, 2026-12-23)."""

		def todo(description, **more):
			return frappe.get_doc({"doctype": "ToDo", "description": description, "allocated_to": USER, **more}).insert().name

		plain = todo("Some day")
		due = todo("Due", date=frappe.utils.today())
		todo("Finished", status="Closed")
		frappe.set_user("Administrator")
		todo("Not mine", allocated_to=OTHER)
		frappe.set_user(USER)

		def others(day):
			return [(s["todo"], s["reason"]) for s in day["suggestions"]]

		self.assertEqual(others(ophice_today.get_today()), [(due, "due_today"), (plain, "")])
		day = ophice_today.plan_today(due)
		self.assertEqual([i["todo"] for i in day["items"]], [due])
		self.assertEqual(others(day), [(plain, "")])
		# And off again; the ToDo itself stays open.
		day = ophice_today.unplan_today(due)
		self.assertEqual(day["items"], [])
		self.assertEqual(others(day), [(due, "due_today"), (plain, "")])
		self.assertEqual(frappe.db.get_value("ToDo", due, "status"), "Open")

	def test_with_very_many_open_todos(self):
		"""The menu gets the first ones and the number; the search and "same text" know them all."""
		today = frappe.utils.today()
		dates = {"old": -400, "late": -2, "due": 0}
		rows = [(f"ot-many-{i}", f"<p>Number {i} &amp; more</p>", None) for i in range(6)]
		rows += [(f"ot-many-{key}", key, frappe.utils.add_days(today, days)) for key, days in dates.items()]
		for index, (name, description, date_) in enumerate(rows):
			doc = frappe.get_doc({"doctype": "ToDo", "allocated_to": USER, "status": "Open", "description": description, "date": date_})
			doc.name = name
			doc.creation = frappe.utils.add_to_date("2026-01-01", minutes=index)
			doc.db_insert()
		with patch.object(ophice_today, "SUGGESTIONS", 5):
			day = ophice_today.get_today()
			# Due before overdue, that newest first: hundreds of old ones must not hide what is due.
			self.assertEqual([s["todo"][8:] for s in day["suggestions"]], ["due", "late", "old", "5", "4"])
			self.assertEqual(day["others"], 9)
			self.assertEqual([s["todo"][8:] for s in ophice_today.find_todos("MORE number")], ["5", "4", "3", "2", "1"])
		self.assertEqual([s["summary"] for s in ophice_today.find_todos("& 0")], ["Number 0 & more"])
		self.assertEqual(ophice_today.find_todos(" "), [])
		day = ophice_today.add_priority("number 0 & More ")
		self.assertEqual([i["todo"] for i in day["items"]], ["ot-many-0"])
		self.assertEqual(day["others"], 8)
		self.assertEqual(len(ophice_today.add_priority("number 0 & more")["items"]), 1)
		frappe.set_user(OTHER)
		self.assertEqual(ophice_today.find_todos("number"), [])

	def test_another_persons_todo_is_refused(self):
		todo = ophice_today.add_priority("Mine")["items"][0]["todo"]
		frappe.set_user(OTHER)
		self.assertRaises(frappe.PermissionError, ophice_today.set_done, todo)
		self.assertRaises(frappe.PermissionError, ophice_today.plan_today, todo)
		self.assertEqual(ophice_today.get_today()["items"], [])

	def test_a_task_brings_its_project_for_the_timer(self):
		frappe.set_user("Administrator")
		project = frappe.get_all("Project", filters={"status": "Open"}, fields=["name", "project_name"], limit=1)
		if not project:
			self.skipTest("no open Project on this site")
		task = frappe.get_doc({"doctype": "Task", "subject": "OT", "project": project[0].name})
		task.name = "OT-TASK-1"
		task.db_insert()
		todo = frappe.get_doc(
			{"doctype": "ToDo", "description": "On a task", "allocated_to": USER, "reference_type": "Task", "reference_name": task.name}
		).insert()
		frappe.set_user(USER)
		item = ophice_today.plan_today(todo.name)["items"][0]
		self.assertEqual((item["task"], item["project"], item["project_name"]), (task.name, project[0].name, project[0].project_name))
		self.assertEqual(item["task_subject"], "OT")

	def test_my_time_today_comes_with_the_plan_only(self):
		"""Asked for the ToDos on today's plan, not for all of mine (#2495)."""
		planned = ophice_today.add_priority("Planned")["items"][0]["todo"]
		frappe.get_doc({"doctype": "ToDo", "description": "Some day", "allocated_to": USER}).insert()
		with patch.object(personal_timer, "seconds_today", return_value={planned: 4800}) as seconds:
			day = ophice_today.get_today()
		seconds.assert_called_once_with([planned])
		self.assertEqual([i["seconds_today"] for i in day["items"]], [4800])
		self.assertEqual(ophice_today.get_today()["items"][0]["seconds_today"], 0)

	# GitLab

	def test_only_my_open_issues_in_work_by_priority(self):
		self._gitlab(1, "Working, P:3")
		self._gitlab(2, "P:1, Working")
		self._gitlab(3, "Working")
		self._gitlab(4, "Working, P:2")
		self._gitlab(5, "Not Working Yet")
		self._gitlab(6, "Working", email=OTHER)
		self._gitlab(7, "Working", state="closed")
		self._gitlab(8, "Working", email=OTHER, gitlab_username="ot-a")
		self._gitlab(9, "Working", email=None, gitlab_username="ot-a")
		result = ophice_today.get_gitlab_in_work()
		self.assertEqual(result["total"], 5)
		self.assertEqual([(r["issue_id"], r["priority"]) for r in result["rows"][:3]], [("2", 1), ("4", 2), ("1", 3)])
		self.assertEqual({r["issue_id"] for r in result["rows"][3:]}, {"3", "9"})

	def test_planning_an_issue_twice_makes_one_todo(self):
		name = self._gitlab(1)
		ophice_today.plan_gitlab_issue(name)
		day = ophice_today.plan_gitlab_issue(name)
		self.assertEqual([i["summary"] for i in day["items"]], ["Issue 1 (#1)"])
		self.assertEqual(frappe.db.count("ToDo", {"reference_type": "GitLab Issue", "reference_name": name}), 1)
		self.assertTrue(ophice_today.get_gitlab_in_work()["rows"][0]["planned"])

	def test_an_issue_brings_itself_and_its_project_for_the_timer(self):
		"""In the dialog and as a ToDo (#2492), also when its GitLab Project has no Project."""
		frappe.set_user("Administrator")
		project = frappe.get_all("Project", filters={"status": "Open"}, fields=["name", "project_name"], limit=1)
		if not project:
			self.skipTest("no open Project on this site")
		project = project[0]
		for name, linked in (("ot-linked", project.name), ("ot-unlinked", None)):
			doc = frappe.get_doc({"doctype": "GitLab Project", "project_id": name, "title": name, "frappe_project": linked})
			doc.name = name
			doc.db_insert()
		frappe.set_user(USER)
		first = self._gitlab(1, "Working, P:1", gitlab_project="ot-linked")
		second = self._gitlab(2, "Working, P:2", gitlab_project="ot-unlinked")
		third = self._gitlab(3, "Working, P:3")
		wanted = {
			first: ("1", project.name, project.project_name),
			second: ("2", None, None),
			third: ("3", None, None),
		}
		booked_on = lambda rows: {r["gitlab_issue"]: (r["issue_id"], r["project"], r["project_name"]) for r in rows}
		self.assertEqual(booked_on(ophice_today.get_gitlab_in_work()["rows"]), wanted)
		for name in wanted:
			day = ophice_today.plan_gitlab_issue(name)
		self.assertEqual(booked_on(day["items"]), wanted)

	def test_a_todo_whose_gitlab_issue_is_gone_still_shows(self):
		name = self._gitlab(1)
		ophice_today.plan_gitlab_issue(name)
		frappe.db.delete("GitLab Issue", {"name": name})
		item = ophice_today.get_today()["items"][0]
		self.assertEqual((item["reference_type"], item["project"], item.get("gitlab_issue")), ("GitLab Issue", None, None))

	def test_another_persons_issue_cannot_be_planned(self):
		name = self._gitlab(1, email=OTHER)
		self.assertRaises(frappe.PermissionError, ophice_today.plan_gitlab_issue, name)

	# appointments

	def test_without_a_calendar_nothing_is_read(self):
		with patch.object(slot_cache, "get_slots") as read:
			self.assertEqual(ophice_today.get_appointments()["reason"], "not_connected")
		read.assert_not_called()

	def test_reads_my_own_mailbox_and_survives_an_error(self):
		real = frappe.db.exists
		connected = lambda dt, *a, **k: True if dt == "Mailcow DAV Password" else real(dt, *a, **k)
		with patch.object(frappe.db, "exists", side_effect=connected), patch.object(slot_cache, "get_slots", return_value=[]) as read:
			self.assertTrue(ophice_today.get_appointments()["available"])
			self.assertEqual(read.call_args.args[0], USER)
			read.side_effect = frappe.ValidationError("down")
			self.assertEqual(ophice_today.get_appointments()["reason"], "unreachable")
			# Not asked again at once: each try would keep a web worker waiting.
			read.reset_mock()
			self.assertEqual(ophice_today.get_appointments()["reason"], "unreachable")
			read.assert_not_called()

	def test_rest_of_day(self):
		at = lambda hour, day=14: f"2026-10-{day}T{hour:02d}:00:00+00:00"
		slot = lambda title, start, end, **more: {"subject": title, "start": start, "end": end, "all_day": False, **more}
		slots = [
			slot("over", at(7), at(8)),
			slot("later", at(14), at(15)),
			slot("cancelled", at(12), at(13), cancelled=True),
			slot("reminder", at(16), at(17), free=True),
			slot("running", at(9), at(11)),
			slot("tomorrow", at(22), at(23)),
			slot("trip", at(22, 13), at(22), all_day=True, start_date="2026-10-14", end_date="2026-10-14"),
			slot("yesterday", at(22, 12), at(22, 13), all_day=True, start_date="2026-10-13", end_date="2026-10-13"),
		]
		rows = ophice_today._rest_of_day(
			slots, date(2026, 10, 14), datetime(2026, 10, 14, 10, tzinfo=UTC), datetime(2026, 10, 14, 22, tzinfo=UTC)
		)
		self.assertEqual([r["title"] for r in rows], ["trip", "running", "later", "reminder"])
		self.assertEqual([r["title"] for r in rows if r["free"]], ["reminder"])
