# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Team mates (#1978): status per person, live updates to the team, the team chat's members."""

from datetime import datetime
from unittest.mock import patch

import frappe

from phamos.api import team_cockpit
from phamos.cockpits import team_chat, team_status, teams
from phamos.tests.compat import assign_holiday_list
from phamos.tests.test_team_assignment import TEAM_A, TEAM_B, TeamAssignmentTestCase

NOW = datetime(2026, 3, 4, 11, 0)  # a Wednesday


class TeamMatesTestCase(TeamAssignmentTestCase):
	def setUp(self):
		super().setUp()
		self.assign(self.anna, TEAM_A, "2026-01-01", role="Lead")
		self.assign(self.ben, TEAM_A, "2026-01-01")
		self.assign(self.cara, TEAM_B, "2026-01-01")
		self.anna_user = frappe.db.get_value("Employee", self.anna, "user_id")
		self.ben_user = frappe.db.get_value("Employee", self.ben, "user_id")
		self.cara_user = frappe.db.get_value("Employee", self.cara, "user_id")
		for employee in (self.anna, self.ben, self.cara):
			assign_holiday_list("Employee", employee, None)

	def checkin(self, employee, log_type, time):
		doc = frappe.get_doc({"doctype": "Employee Checkin", "employee": employee, "log_type": log_type, "time": time})
		doc.flags.ignore_validate = True
		doc.db_insert()


def _project():
	existing = frappe.get_all("Project", limit=1, pluck="name")
	if existing:
		return existing[0]
	return frappe.get_doc(
		{"doctype": "Project", "project_name": "Team Mates Test", "project_owner": "Administrator"}
	).insert(ignore_permissions=True).name


class TestPresence(TeamMatesTestCase):
	def test_checked_in_since_and_not_checked_in(self):
		self.checkin(self.anna, "IN", "2026-03-04 08:12:00")
		self.assertEqual(team_status._presence(self.anna, NOW), {"presence": "checked_in", "since": "08:12"})
		# checked out again
		self.checkin(self.anna, "OUT", "2026-03-04 10:30:00")
		self.assertEqual(team_status._presence(self.anna, NOW), {"presence": "not_checked_in"})
		# an IN left over from yesterday does not count
		self.checkin(self.ben, "IN", "2026-03-03 08:00:00")
		self.assertEqual(team_status._presence(self.ben, NOW), {"presence": "not_checked_in"})

	def test_approved_leave_wins_and_shows_no_leave_type(self):
		self.checkin(self.anna, "IN", "2026-03-04 08:12:00")
		leave = frappe.get_doc(
			{
				"doctype": "Leave Application",
				"employee": self.anna,
				"leave_type": frappe.get_all("Leave Type", limit=1, pluck="name")[0],
				"from_date": "2026-03-02",
				"to_date": "2026-03-06",
				"status": "Approved",
				"docstatus": 1,
				"company": frappe.db.get_value("Employee", self.anna, "company"),
			}
		)
		leave.db_insert()
		self.assertEqual(team_status._presence(self.anna, NOW), {"presence": "absent"})

	def test_holiday_and_day_off(self):
		name = "_Test Team Mates Holidays"
		if frappe.db.exists("Holiday List", name):
			frappe.delete_doc("Holiday List", name, force=True)
		frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": name,
				"from_date": "2026-01-01",
				"to_date": "2026-12-31",
				"holidays": [
					{"holiday_date": "2026-03-04", "description": "Test holiday", "weekly_off": 0},
					{"holiday_date": "2026-03-07", "description": "Saturday", "weekly_off": 1},
				],
			}
		).insert(ignore_permissions=True)
		assign_holiday_list("Employee", self.anna, name)
		self.assertEqual(team_status._presence(self.anna, NOW), {"presence": "holiday"})
		self.assertEqual(team_status._presence(self.anna, datetime(2026, 3, 7, 11, 0)), {"presence": "day_off"})
		# working on the weekend: checked in wins
		self.checkin(self.anna, "IN", "2026-03-07 09:05:00")
		self.assertEqual(team_status._presence(self.anna, datetime(2026, 3, 7, 11, 0)), {"presence": "checked_in", "since": "09:05"})


class TestTimerAndFocus(TeamMatesTestCase):
	def timer(self, employee, rows, created=NOW):
		record = frappe.get_doc(
			{
				"doctype": "Timesheet Record",
				"employee": employee,
				"project": _project(),
				"from_time": created,
				"item": [{"from_time": f, "to_time": t} for f, t in rows],
			}
		)
		record.flags.ignore_validate = True
		record.flags.ignore_links = True
		record.insert(ignore_permissions=True, ignore_mandatory=True)
		frappe.db.set_value("Timesheet Record", record.name, "creation", created, update_modified=False)
		return record

	def test_running_paused_and_stopped(self):
		self.timer(self.anna, [("2026-03-04 09:00:00", None)])
		timer = team_status._timer(self.anna, NOW)
		self.assertEqual(timer["state"], "running")
		self.assertTrue(timer["project"])
		self.assertNotIn("elapsed_seconds", timer)
		# a break: the work row is closed, an open break row follows
		self.timer(self.ben, [("2026-03-04 09:00:00", "2026-03-04 10:00:00"), ("2026-03-04 10:00:00", None)])
		self.assertEqual(team_status._timer(self.ben, NOW)["state"], "paused")

	def test_an_old_draft_is_no_timer(self):
		self.timer(self.anna, [("2026-02-01 09:00:00", None)], created=datetime(2026, 2, 1, 9, 0))
		self.assertIsNone(team_status._timer(self.anna, NOW))

	def test_focus_until_its_limit(self):
		doc = frappe.get_doc(
			{
				"doctype": "Focus Session",
				"user": self.anna_user,
				"status": "Active",
				"started_at": "2026-03-04 10:30:00",
				"planned_minutes": 25,
				"planned_end": "2026-03-04 10:55:00",
			}
		)
		doc.db_insert()
		self.assertTrue(team_status._in_focus(self.anna_user, NOW))
		self.assertFalse(team_status._in_focus(self.anna_user, datetime(2026, 3, 4, 13, 0)))


class TestLiveUpdates(TeamMatesTestCase):
	def test_the_new_row_goes_to_the_team_only(self):
		sent = []
		with patch.object(team_status.frappe, "publish_realtime", side_effect=lambda event, message, user=None, **kw: sent.append((event, message, user))), patch.object(
			teams, "member_teams", return_value=[TEAM_A]
		):
			team_status.publish_member_status(self.ben)
		recipients = {user for _e, _m, user in sent}
		self.assertEqual(recipients, {self.anna_user, self.ben_user})
		self.assertTrue(all(event == team_status.EVENT and message["row"]["employee"] == self.ben for event, message, _u in sent))

	def test_the_page_lists_the_team_today(self):
		rows = team_status.team_mates(TEAM_A, NOW)
		self.assertEqual({r["employee"] for r in rows}, {self.anna, self.ben})


class TestTeamChat(TeamMatesTestCase):
	def test_members_follow_the_team_and_leavers_are_removed(self):
		channel = frappe._dict(name="chan", workspace="ws")
		admin = "Administrator"
		with patch.object(team_chat.issue_chat, "is_raven_installed", return_value=True), patch.object(
			team_chat.issue_chat, "is_enabled", return_value=True
		), patch.object(team_chat.issue_chat, "find_channel", return_value=channel), patch.object(
			team_chat.issue_chat, "_ensure_members"
		) as ensure, patch.object(
			team_chat.issue_chat, "channel_member_users", return_value=[self.anna_user, self.cara_user, admin]
		), patch.object(team_chat.issue_chat, "_remove_members") as remove:
			team_chat.sync_team_channel(TEAM_A)
		self.assertEqual(set(ensure.call_args.args[1]), {self.anna_user, self.ben_user})
		# cara is in another team: removed; Administrator sees every team: stays
		self.assertEqual(remove.call_args.args[1], [self.cara_user])

	def test_no_chat_yet_means_nothing_to_do(self):
		with patch.object(team_chat.issue_chat, "is_raven_installed", return_value=True), patch.object(
			team_chat.issue_chat, "is_enabled", return_value=True
		), patch.object(team_chat.issue_chat, "find_channel", return_value=None), patch.object(
			team_chat.issue_chat, "_ensure_members"
		) as ensure:
			team_chat.sync_team_channel(TEAM_A)
		ensure.assert_not_called()

	def test_someone_outside_the_team_cannot_open_its_chat(self):
		frappe.set_user(self.cara_user)
		self.addCleanup(frappe.set_user, "Administrator")
		with self.assertRaises(frappe.PermissionError):
			team_cockpit._team_doc(TEAM_A)
		self.assertEqual(team_cockpit._team_doc(TEAM_B).name, TEAM_B)


class TestReviewFindings(TeamMatesTestCase):
	def test_rows_are_built_once_after_the_commit(self):
		frappe.local.team_status_pending = None
		from unittest.mock import MagicMock

		after_commit = MagicMock()
		with patch.object(team_status, "publish_member_status") as publish, patch.object(
			team_status.frappe.db, "after_commit", after_commit
		):
			team_status.publish_quietly(self.ben)
			team_status.publish_quietly(self.ben)
			publish.assert_not_called()
			after_commit.add.assert_called_once()
			team_status._flush_pending()
		publish.assert_called_once_with(self.ben)

	def test_a_newer_draft_without_rows_is_skipped(self):
		running = TestTimerAndFocus.timer(self, self.anna, [("2026-03-04 09:00:00", None)])
		empty = frappe.get_doc({"doctype": "Timesheet Record", "employee": self.anna, "from_time": NOW})
		empty.flags.ignore_validate = True
		empty.flags.ignore_links = True
		empty.insert(ignore_permissions=True, ignore_mandatory=True)
		frappe.db.set_value("Timesheet Record", empty.name, "creation", NOW, update_modified=False)
		frappe.db.set_value("Timesheet Record", running.name, "creation", "2026-03-04 09:00:00", update_modified=False)
		self.assertEqual(team_status._timer(self.anna, NOW)["state"], "running")

	def test_a_team_without_assignments_uses_its_own_members(self):
		doc = frappe.get_doc("Team", TEAM_A)
		frappe.db.delete("Team Assignment", {"team": TEAM_A})
		doc.reload()
		self.assertEqual({r["employee"] for r in team_status.team_mates(TEAM_A, NOW)}, {self.anna, self.ben})

	def test_without_hrms_everyone_is_not_checked_in(self):
		with patch.object(team_status.frappe.db, "table_exists", return_value=False):
			self.assertEqual(team_status._presence(self.anna, NOW), {"presence": "not_checked_in"})

	def test_outsiders_cannot_be_added_to_a_team_chat(self):
		values = {
			("Raven Channel", "chan"): ("Team", TEAM_A),
			("Raven User", "ru-cara"): (self.cara_user, "User"),
			("Raven User", "ru-ben"): (self.ben_user, "User"),
			("Raven User", "bot"): ("bot@example.com", "Bot"),
		}
		real = frappe.db.get_value

		def get_value(*args, **kwargs):
			doctype = args[0] if args else kwargs.get("doctype")
			key = (doctype, args[1] if len(args) > 1 else kwargs.get("filters"))
			return values.get(key) if isinstance(key[1], str) and key in values else real(*args, **kwargs)

		with patch.object(team_chat.frappe.db, "get_value", side_effect=get_value):
			with self.assertRaises(frappe.PermissionError):
				team_chat.check_channel_member(frappe._dict(channel_id="chan", user_id="ru-cara"))
			team_chat.check_channel_member(frappe._dict(channel_id="chan", user_id="ru-ben"))
			team_chat.check_channel_member(frappe._dict(channel_id="chan", user_id="bot"))

	def test_an_archived_team_chat_comes_back(self):
		channel = frappe._dict(name="chan", workspace="ws", is_archived=1)
		with patch.object(team_chat.issue_chat, "is_raven_installed", return_value=True), patch.object(
			team_chat.issue_chat, "is_enabled", return_value=True
		), patch.object(team_chat.issue_chat, "find_channel", return_value=channel), patch.object(
			team_chat.issue_chat, "_set_archived"
		) as archived, patch.object(team_chat.issue_chat, "_ensure_members"), patch.object(
			team_chat.issue_chat, "channel_member_users", return_value=[]
		), patch.object(team_chat.issue_chat, "_remove_members"):
			team_chat.sync_team_channel(TEAM_A)
		archived.assert_called_once_with("chan", False)
