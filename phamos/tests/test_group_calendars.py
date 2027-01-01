# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Calendars of teams and departments (#2482): `phamos.api.group_calendars` with `calendar_access` and
`people_calendars`, against the fake SOGo."""

import json
from unittest.mock import patch

import frappe

from phamos.api import calendar_access as access
from phamos.api import group_calendars as groups
from phamos.api import ophice, ophice_fog, ophice_spaces, shared_calendar
from phamos.api import people_calendars as people
from phamos.mailcow_integration.caldav import sharing, slot_cache
from phamos.setup.general_management import GENERAL_MANAGEMENT_ROLE, ensure_role
from phamos.tests.calendar_case import (
	ANNA,
	BEN,
	BUSY,
	CARLA,
	DILAN,
	IN_FULL,
	PEOPLE,
	CalendarCase,
	_connect,
)
from phamos.tests.fake_sogo import EVERYONE


TEAM_BOX, SALES_BOX = "cal-access-team@example.com", "cal-access-sales@example.com"
TEAM, OTHER_TEAM, SALES = "Cal Access Team", "Cal Access Other Team", "Cal Access Sales"
JOBS = "phamos.api.calendar_access."


def _account(address):
	if not frappe.db.exists("Email Account", address):
		account = frappe.get_doc(
			{"doctype": "Email Account", "email_account_name": address, "email_id": address}
		)
		account.name = address
		account.db_insert()  # without asking a mail server
	return address


class TestGroupCalendars(CalendarCase):
	"""Ben leads the team, Anna is a member. Carla is in neither, Dilan has no calendar. The team's
	mailbox has a DAV password, that of the department too, but nobody is in it."""

	def setUp(self):
		super().setUp()
		frappe.db.delete("Team Assignment")
		for doctype, field in groups.MAILBOX_FIELD.items():
			frappe.db.set_value(doctype, {field: ["is", "set"]}, field, None)
		frappe.db.delete("Has Role", {"role": GENERAL_MANAGEMENT_ROLE})
		frappe.db.delete("Ophice Space", {"space_type": "Department"})
		ensure_role()
		self.jobs, self.enqueue = [], frappe.enqueue
		for patcher in (
			patch.object(frappe, "enqueue", self._enqueue),
			patch.object(frappe, "publish_realtime"),
			patch.object(ophice_fog, "known_people", lambda: None),
		):
			patcher.start()
			self.addCleanup(patcher.stop)
		for box in (TEAM_BOX, SALES_BOX):
			self.sogo.add_user(box, f"pw-{box}")
			_connect(box)
			self.addCleanup(slot_cache.invalidate, box)
			slot_cache.invalidate(box)
		self.team = self._make_team(TEAM, TEAM_BOX, lead=BEN, members=[ANNA])
		company = (frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name"))
		self.sales = frappe.get_doc(
			{
				"doctype": "Department",
				"department_name": SALES,
				"company": company,
				"custom_department_mailbox": _account(SALES_BOX),
			}
		).insert(ignore_permissions=True)
		self._work()

	def _enqueue(self, method, **kwargs):
		if str(method).startswith(JOBS):
			self.jobs.append((method, kwargs))
		elif kwargs.get("now"):  # Frappe clears the ToDos of a deleted record this way
			self.enqueue(method, **kwargs)

	def _work(self):
		"""What the queue does after the commit. Returns the calendars that were looked at."""
		done = []
		while self.jobs:
			method, kwargs = self.jobs.pop(0)
			args = {
				key: value
				for key, value in kwargs.items()
				if key in ("calendar", "people", "access", "purpose")
			}
			frappe.get_attr(method)(**args)
			done.append(kwargs.get("calendar"))
		return done

	def _employee(self, user):
		return frappe.db.get_value("Employee", {"user_id": user}, "name")

	def _make_team(self, name, mailbox, lead=None, co_lead=None, members=()):
		return frappe.get_doc(
			{
				"doctype": "Team",
				"name": name,
				"team_name": name,
				"team_mailbox": _account(mailbox) if mailbox else None,
				"team_lead": self._employee(lead),
				"co_team_lead": self._employee(co_lead),
				"team_members": [{"employee": self._employee(user)} for user in members],
			}
		).insert(ignore_permissions=True, set_name=name)

	def _set_members(self, team, *users):
		team.reload()
		team.set("team_members", [{"employee": self._employee(user)} for user in users])
		team.save(ignore_permissions=True)

	def _move(self, user, department):
		"""Like saving the Employee: these made-up ones have too few fields for a real save."""
		employee = frappe.get_doc("Employee", self._employee(user))
		employee.load_doc_before_save()
		employee.department = department
		employee.db_update()
		groups.on_employee_update(employee)

	def _roles(self, *people, box=TEAM_BOX):
		"""Their rights in SOGo; "None" is an entry that says: nothing."""
		roles = [self.sogo.roles(box, person) for person in people]
		return [[] if found == ["None"] else found for found in roles]

	def _space(self, *owners, link=None):
		return frappe._dict(space_type="Department", link_name=link or self.sales.name, owners=list(owners))

	def _panel(self, user):
		with self._as(user):
			return access.my_access()

	# --- members ------------------------------------------------------------------------------

	def test_members_see_the_calendar_without_asking(self):
		self.assertEqual(self._roles(ANNA, BEN, CARLA), [IN_FULL, IN_FULL, []])
		self._appointment(TEAM_BOX, "planning", "Planning")
		self._appointment(TEAM_BOX, "salary", "Salaries", "CLASS:PRIVATE")
		self.sogo.logins.clear()
		self.assertEqual(self._titles(ANNA, TEAM_BOX), ["Busy", "Planning"])
		self.assertEqual({login for _method, _owner, login in self.sogo.logins}, {ANNA})
		self.assertEqual(self.sogo.mails, [])

	def test_joining_and_leaving_changes_the_share(self):
		self._set_members(self.team, CARLA)
		self.assertEqual(self._work(), [TEAM_BOX])
		self.assertEqual(self._roles(ANNA, BEN, CARLA), [[], IN_FULL, IN_FULL])
		with self.assertRaises(access.CalDAVError):
			self._titles(ANNA, TEAM_BOX)
		self._set_members(self.team, ANNA)
		self._work()
		self.assertEqual(self._roles(ANNA, CARLA), [IN_FULL, []])

	def test_a_member_limited_by_hand_in_sogo_stays_limited(self):
		by_hand = ["PublicDAndTViewer"]
		self.sogo.share(TEAM_BOX, ANNA, *by_hand)
		self.sogo.share(TEAM_BOX, CARLA, "None")
		self._set_members(self.team, ANNA, CARLA)
		access.update_member_shares()
		self._work()
		self.assertEqual(self._roles(ANNA, BEN, CARLA), [by_hand, IN_FULL, []])

	def test_a_team_assignment_counts_from_its_first_to_its_last_day(self):
		def assign(user, start, end=None):
			frappe.get_doc(
				{
					"doctype": "Team Assignment",
					"employee": self._employee(user),
					"team": TEAM,
					"role": "Member",
					"from_date": start,
					"until_date": end,
				}
			).db_insert()

		today = frappe.utils.getdate()
		assign(CARLA, frappe.utils.add_days(today, -9))
		assign(ANNA, frappe.utils.add_days(today, -9), frappe.utils.add_days(today, -1))
		assign(DILAN, frappe.utils.add_days(today, 1))
		_connect(DILAN)
		access.update_member_shares()
		self._work()
		self.assertEqual(self._roles(ANNA, BEN, CARLA, DILAN), [[], [], IN_FULL, []])

	def test_a_department_works_the_same_way(self):
		self._move(ANNA, self.sales.name)
		self.assertIn(SALES_BOX, self._work())
		self.assertEqual(self._roles(ANNA, CARLA, box=SALES_BOX), [IN_FULL, []])
		self._move(ANNA, None)
		self._work()
		self.assertEqual(self._roles(ANNA, box=SALES_BOX), [[]])

	def test_somebody_who_leaves_the_company_loses_it(self):
		employee = frappe.get_doc("Employee", self._employee(ANNA))
		employee.load_doc_before_save()
		employee.status = "Left"
		employee.db_update()
		groups.on_employee_update(employee)
		self._work()
		self.assertEqual(self._roles(ANNA, BEN), [[], IN_FULL])

	def test_one_mailbox_of_two_teams_is_kept_until_the_last_reason_is_gone(self):
		other = self._make_team(OTHER_TEAM, TEAM_BOX, lead=CARLA, members=[ANNA])
		self._work()
		self.assertEqual(self._roles(ANNA, BEN, CARLA), [IN_FULL] * 3)
		self._set_members(self.team)
		self._work()
		self.assertEqual(self._roles(ANNA), [IN_FULL])
		self._set_members(other)
		self._work()
		self.assertEqual(self._roles(ANNA, BEN, CARLA), [[], IN_FULL, IN_FULL])

	def test_another_mailbox_moves_the_shares(self):
		new_box = "cal-access-new@example.com"
		self.sogo.add_user(new_box, f"pw-{new_box}")
		_connect(new_box)
		self.team.reload()
		self.team.team_mailbox = _account(new_box)
		self.team.save(ignore_permissions=True)
		self._work()
		self.assertEqual(self._roles(ANNA, BEN), [[], []])
		self.assertEqual(self._roles(ANNA, BEN, box=new_box), [IN_FULL, IN_FULL])

	def test_a_deleted_team_shares_nothing_any_more(self):
		groups.on_record_trash(self.team)
		frappe.db.delete("Team", {"name": TEAM})
		self._work()
		self.assertEqual(self._roles(ANNA, BEN), [[], []])

	def test_the_daily_job_finds_what_was_missed(self):
		frappe.db.set_value("Team", TEAM, "team_mailbox", None)
		access.update_member_shares()
		self._work()
		self.assertEqual(self._roles(ANNA, BEN), [[], []])

	def test_who_connects_a_calendar_later_gets_the_share_then(self):
		self._set_members(self.team, ANNA, DILAN)
		self._work()
		self.assertEqual(self._roles(DILAN), [[]])
		_connect(DILAN)
		self.assertEqual(self._work(), [TEAM_BOX])
		self.assertEqual(self._roles(DILAN), [IN_FULL])

	def test_shares_made_in_sogo_stay(self):
		self.sogo.share(TEAM_BOX, CARLA, "PublicModifier")
		self.sogo.share(TEAM_BOX, ANNA, "PublicViewer", "ObjectCreator")  # ours, changed since
		self._set_members(self.team, CARLA)
		self._work()
		self.assertEqual(self._roles(CARLA, ANNA), [["PublicModifier"], ["PublicViewer", "ObjectCreator"]])
		self._set_members(self.team)
		self._work()
		self.assertEqual(self._roles(CARLA, ANNA), [["PublicModifier"], ["PublicViewer", "ObjectCreator"]])

	def test_what_everybody_sees_needs_no_share(self):
		self.sogo.share(TEAM_BOX, EVERYONE, *IN_FULL)
		self._set_members(self.team, ANNA, CARLA)
		self._work()
		self.assertNotIn(CARLA, self.sogo.shares[TEAM_BOX])

	def test_what_was_approved_before_joining_is_kept_after_leaving(self):
		request = self._ask(CARLA, TEAM_BOX)
		self._decide(request, "busy", BEN)
		self._set_members(self.team, CARLA)
		self._work()
		self.assertEqual(self._roles(CARLA), [IN_FULL])
		self._set_members(self.team)
		self._work()
		self.assertEqual(self._roles(CARLA), [BUSY])

	def test_joining_answers_an_open_request(self):
		request = self._ask(CARLA, TEAM_BOX)
		self._set_members(self.team, CARLA)
		self._work()
		self.assertFalse(frappe.db.exists(access.REQUEST, request))
		self.assertFalse(frappe.db.exists("ToDo", {"reference_name": request}))

	def test_mailcow_down_never_stops_a_save(self):
		self.sogo.down = True
		self._set_members(self.team, CARLA)
		with patch.object(frappe, "log_error") as log:
			self._work()
		self.assertIn(TEAM_BOX, log.call_args.kwargs["message"])
		self.sogo.down = False
		access.update_member_shares()
		self._work()
		self.assertEqual(self._roles(ANNA, CARLA), [[], IN_FULL])

	def test_an_answer_that_never_came_is_settled(self):
		self._set_members(self.team, ANNA, CARLA)
		real = sharing.set_roles

		def done_without_an_answer(*args):
			real(*args)
			raise access.SharingUnclear("no answer")

		with (
			patch.object(sharing, "set_roles", done_without_an_answer),
			patch.object(access, "SETTLE_AFTER", 0),
			patch.object(frappe, "log_error"),
		):
			self._work()
		self.assertEqual(access._notes(TEAM_BOX)[CARLA].set_for, "Membership")
		self._set_members(self.team, ANNA)
		self._work()
		self.assertEqual(self._roles(CARLA), [[]])

	def test_saving_without_a_change_asks_nobody(self):
		self.team.reload()
		self.team.save(ignore_permissions=True)
		self.sales.reload()
		self.sales.save(ignore_permissions=True)
		self.assertEqual(self.jobs, [])

	def test_with_the_switch_off_no_share_is_set(self):
		self._switch(0)
		self.sogo.requests.clear()
		self._set_members(self.team, CARLA)
		_connect(DILAN)
		self.assertEqual(self.jobs, [])
		access.update_member_shares()
		self.assertEqual(self.jobs, [])
		access.update_member_shares_of(TEAM_BOX)  # one that waited in the queue
		self.assertEqual(self.sogo.requests, [])

	def test_turning_the_switch_on_starts_the_job(self):
		self._switch(0)
		frappe.clear_document_cache("Mailcow Settings")
		settings = frappe.get_doc("Mailcow Settings")
		settings.show_colleagues_calendars = 1
		settings.flags.ignore_mandatory = True
		settings.save(ignore_permissions=True)
		self.assertEqual([method for method, _kwargs in self.jobs], [f"{JOBS}update_member_shares"])

	# --- a person's mailbox -------------------------------------------------------------------

	def test_a_persons_mailbox_never_becomes_a_teams(self):
		other = self._make_team(OTHER_TEAM, CARLA, lead=BEN, members=[ANNA])
		self._work()
		self.assertNotIn(CARLA, groups.mailboxes())
		self.assertEqual(self.sogo.shares.get(CARLA, {}), {})
		request = self._ask(ANNA, CARLA)
		self.assertRaises(frappe.PermissionError, self._decide, request, "details", BEN)
		self.assertEqual(self._decide(request, "details", CARLA)["status"], "Approved")
		groups.on_record_trash(other)
		self._work()
		self.assertEqual(self.sogo.roles(CARLA, ANNA), IN_FULL)

	def test_only_managers_pick_the_mailbox_of_a_department(self):
		self.sales.reload()
		self.sales.custom_department_mailbox = TEAM_BOX
		with self._as(ANNA):
			self.assertRaises(frappe.PermissionError, self.sales.save, ignore_permissions=True)
			self.sales.reload()
			self.sales.save(ignore_permissions=True)  # anything else is as before
		frappe.get_doc("User", CARLA).add_roles(GENERAL_MANAGEMENT_ROLE)
		with self._as(CARLA):
			self.sales.reload()
			self.sales.custom_department_mailbox = TEAM_BOX
			self.sales.save(ignore_permissions=True)

	# --- asking and deciding ------------------------------------------------------------------

	def test_somebody_else_asks_and_the_lead_decides(self):
		self.team.reload()
		self.team.co_team_lead = self._employee(DILAN)
		self.team.save(ignore_permissions=True)
		self._work()
		request = self._ask(CARLA, TEAM_BOX, show_mine=1)
		todos = frappe.get_all("ToDo", {"reference_name": request}, ["allocated_to", "description"])
		self.assertEqual({todo.allocated_to for todo in todos}, {BEN, DILAN})
		self.assertIn(f"Carla Access asks to see the calendar of {TEAM}.", todos[0].description)
		self.assertEqual(self.sogo.shares.get(CARLA, {}), {}, "a team has nobody to show mine to")

		(row,) = self._panel(BEN)["requests"]
		self.assertEqual((row["person"], row["calendar_name"]), (CARLA, TEAM))
		with self._as(BEN):
			self.assertEqual(shared_calendar._sharing(BEN), {"requests": 1})
		answer = self._decide(request, "details", BEN)
		self.assertEqual((answer["share"]["person"], answer["share"]["set_by"]), (CARLA, "request"))
		self.assertEqual(self._roles(CARLA), [IN_FULL])
		subjects = frappe.get_all(
			"Notification Log", {"for_user": CARLA, "document_name": request}, pluck="subject"
		)
		self.assertEqual(subjects, [f"Ben Access now shares the calendar of {TEAM} with you."])
		self.assertEqual(frappe.db.count("ToDo", {"reference_name": request, "status": "Open"}), 0)

	def test_a_member_does_not_decide_and_does_not_see_the_request(self):
		request = self._ask(CARLA, TEAM_BOX)
		frappe.get_doc("User", ANNA).add_roles("System Manager")
		self.assertRaises(frappe.PermissionError, self._decide, request, "details", ANNA)
		self.assertEqual(self._panel(ANNA)["requests"], [])
		doc = frappe.get_doc(access.REQUEST, request)
		for user, expected in ((ANNA, False), (BEN, True), (CARLA, True)):
			with self._as(user):
				self.assertEqual(bool(frappe.has_permission(access.REQUEST, "read", doc)), expected)
				self.assertEqual(frappe.get_list(access.REQUEST, pluck="name"), [request] if expected else [])

	def test_the_lead_takes_back_what_was_approved(self):
		self._decide(self._ask(CARLA, TEAM_BOX), "details", BEN)
		(group,) = self._panel(BEN)["groups"]
		self.assertEqual((group["full_name"], [row["person"] for row in group["shares"]]), (TEAM, [CARLA]))
		self.assertEqual(self._panel(ANNA)["groups"], [])
		for user in (ANNA, CARLA):
			with self._as(user):
				self.assertRaises(frappe.PermissionError, access.withdraw, CARLA, TEAM_BOX)
		with self._as(BEN):
			self.assertRaises(frappe.ValidationError, access.withdraw, ANNA, TEAM_BOX)  # a member
			self.assertEqual(access.withdraw(CARLA, TEAM_BOX), {"share": None})
		self.assertEqual(self._roles(ANNA, CARLA), [IN_FULL, []])

	def test_a_department_is_decided_by_the_owners_of_its_space_else_by_general_management(self):
		group = groups.mailboxes()[SALES_BOX]
		self.assertEqual(groups.deciders(group), set())
		self.assertRaises(frappe.ValidationError, self._ask, ANNA, SALES_BOX)  # nobody would answer
		frappe.get_doc("User", CARLA).add_roles(GENERAL_MANAGEMENT_ROLE)
		self.assertEqual(groups.deciders(group), {CARLA})
		for spaces, expected in (
			([self._space(BEN)], {BEN}),
			([self._space()], {CARLA}),
			([self._space(BEN, link="Another")], {CARLA}),
		):
			with patch.object(ophice_spaces, "spaces", return_value=spaces):
				self.assertEqual(groups.deciders(group), expected)

	def test_who_decides_sees_it_without_waiting_for_themselves(self):
		with patch.object(ophice_spaces, "spaces", return_value=[self._space(CARLA)]), self._as(CARLA):
			self.assertEqual(access.ask(SALES_BOX), {"requested": False, "share": None})
		self.assertEqual(self._roles(CARLA, box=SALES_BOX), [IN_FULL])
		request = frappe.get_doc(access.REQUEST, {"calendar": SALES_BOX})
		self.assertEqual((request.status, request.decided_by), ("Approved", CARLA))

	def test_a_mailbox_without_a_password_says_so(self):
		frappe.db.delete(access.CONNECTION, {"user": TEAM_BOX})
		with self.assertRaisesRegex(
			frappe.ValidationError, f"The mailbox of {TEAM} has no working DAV password"
		):
			self._ask(CARLA, TEAM_BOX)
		with self._as(CARLA):
			(row,) = people.get_calendars(json.dumps([TEAM_BOX]), "2026-12-07", "2026-12-13")["people"]
		self.assertEqual((row["full_name"], row["reason"]), (TEAM, "no_calendar"))

	# --- pages --------------------------------------------------------------------------------

	def test_my_own_team_is_suggested_first_and_other_teams_last(self):
		with self._as(ANNA):
			rows = [row for row in people.get_colleagues() if row.calendar in (*PEOPLE, TEAM_BOX, SALES_BOX)]
		self.assertEqual([row.calendar for row in rows], [TEAM_BOX, BEN, CARLA, DILAN, SALES_BOX])
		self.assertEqual([row.kind for row in rows], ["Team", "", "", "", "Department"])

	def test_a_team_is_read_like_a_person_but_can_not_be_invited(self):
		self._appointment(TEAM_BOX, "planning", "Planning")
		with self._as(ANNA):
			people.get_calendars(json.dumps([TEAM_BOX]), "2026-12-07", "2026-12-13")
			people.load_calendars([TEAM_BOX], "2026-12-07", "2026-12-13")
			(row,) = people.get_calendars(json.dumps([TEAM_BOX]), "2026-12-07", "2026-12-13")["people"]
			self.assertRaises(frappe.ValidationError, shared_calendar._colleagues_among, [TEAM_BOX])
		self.assertEqual([entry["title"] for entry in row["entries"]], ["Planning"])
		self.assertEqual((row["level"], row["colleague"]), ("details", False))

	def test_members_in_the_ophice_are_those_i_have_met(self):
		def names(user):
			with self._as(user):
				answer = people.get_members(TEAM_BOX)
			return [row["calendar"] for row in answer["people"]], answer["more"], answer["hidden"]

		self.assertEqual(names(CARLA), ([ANNA, BEN], False, False))
		self.assertEqual(names(ANNA), ([BEN], False, False))
		with patch.object(ophice_fog, "known_people", lambda: {CARLA, BEN}):
			self.assertEqual(names(CARLA), ([BEN], False, True))
		with patch.object(people, "MAX_PEOPLE", 2):
			self.assertEqual(names(CARLA), ([ANNA], True, False))
		with self._as(CARLA):
			self.assertRaises(frappe.ValidationError, people.get_members, BEN)
		self._switch(0)
		self.assertRaises(frappe.PermissionError, names, CARLA)

	def test_the_ophice_knows_which_records_have_a_calendar(self):
		with self._as(CARLA):
			found = ophice.get_space()["group_calendars"]
		self.assertEqual(found[f"Team:{TEAM}"], {"calendar": TEAM_BOX, "full_name": TEAM})
		self.assertIn(f"Department:{self.sales.name}", found)
		frappe.db.set_value("Department", self.sales.name, "disabled", 1)
		self._switch(0)
		with self._as(CARLA):
			self.assertEqual(ophice.get_space()["group_calendars"], {})
		self.assertNotIn(SALES_BOX, groups.mailboxes())
