# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The quiz on past projects (phamos/phamos#2571): which project comes, who is asked, and what the page tells.

bench --site <site> run-tests --app phamos --module phamos.tests.test_estimate_rounds
"""

import json

import frappe
from frappe.utils import add_days, getdate, now_datetime, nowdate

from phamos.api import personal_estimates
from phamos.configurator import estimate_rounds, staff
from phamos.configurator.ranges import MODULE
from phamos.tests.compat import FrappeTestCase
from phamos.tests.test_configurator_ranges import ESTIMATORS, PREFIX, configuration, estimator, module

ADA, BOB, CAT, _DAN = ESTIMATORS
COLLEAGUE = "configurator-estimate-employee@example.com"
WEBSITE = "configurator-estimate-nobody@example.com"
START, LIVE = "2026-01-10", "2026-03-20"
SETTINGS = "Configurator Settings"


class TestEstimateRounds(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("estimate_rounds")
		for doctype in ("Estimate Line", "Estimate", "Estimate Round", "Notification Log"):
			frappe.db.delete(doctype)
		frappe.db.set_value("Implementation Configuration", {"implementation": ["is", "set"]}, "implementation", None)
		frappe.db.set_value("Employee", {"status": "Active"}, "status", "Inactive")
		self.switch(1, 1)
		for user in (ADA, BOB):
			estimator(user)
			self.employee(user)
		estimator(COLLEAGUE, ("Employee",))
		self.employee(COLLEAGUE)
		self.stock, self.hr = module("Stock"), module("HR")
		self.doc = self.past_project()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="estimate_rounds")

	# --- what the tests need ------------------------------------------------------------------------------------

	def switch(self, rounds, enabled=1, names=0, days=14):
		frappe.db.set_single_value(SETTINGS, {"estimates_enabled": enabled, "estimate_rounds_enabled": rounds,
			"show_estimator_names": names, "estimate_round_days": days, "estimate_rounds_ran_out": 0, "company": None})

	def employee(self, user, status="Active"):
		name = f"_T-{user}"
		frappe.db.delete("Employee", {"user_id": user})
		frappe.get_doc({"doctype": "Employee", "name": name, "employee_name": name, "first_name": name, "user_id": user,
			"status": status}).db_insert()
		return name

	def past_project(self, live=(LIVE, LIVE), start=START, hours=30):
		"""A configuration of an Implementation with two modules, and booked hours of somebody else."""
		name = PREFIX + frappe.generate_hash(length=6)
		frappe.get_doc({"doctype": "Implementation", "name": name}).db_insert()
		frappe.get_doc({"doctype": "Project", "name": name, "project_name": name, "custom_implementation": name}).db_insert()
		doc = configuration([self.stock, self.hr], implementation=name, start_date=start, integrations=["SecretShop"])
		doc.company_name = "Secret Customer"
		for row, day in zip(doc.modules, live, strict=True):
			row.went_live_on, row.comments = day, "secret comment"
		doc.save(ignore_permissions=True)
		if hours:
			self.book(doc, hours, "2026-02-01 09:00:00")
		return doc

	def book(self, doc, hours, when, employee=None, docstatus=1):
		frappe.get_doc({"doctype": "Timesheet Record", "name": frappe.generate_hash(length=10), "project": doc.implementation,
			"from_time": when, "actual_time": hours * 3600, "employee": employee, "docstatus": docstatus}).db_insert()

	def rounds(self, **filters):
		return frappe.get_all("Estimate Round", filters=filters, fields=["name", "configuration", "status", "closes_on"],
			order_by="creation asc")

	def told(self, text):
		return sorted(frappe.get_all("Notification Log", filters={"subject": text}, pluck="for_user"))

	def page(self, user):
		return self.as_user(user, personal_estimates.get_page)

	def as_user(self, user, method, *args, **kwargs):
		frappe.set_user(user)
		try:
			return method(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")

	def answer(self, user, low=10, high=20, skip=(), **kwargs):
		"""The same hours for every line, as the page saves it."""
		round_ = self.page(user)["round"]
		lines = [{"line_type": line["line_type"], "module": line["module"], "hours_from": low, "hours_to": high}
			for line in round_["lines"] if line["line_type"] not in skip]
		return self.as_user(user, personal_estimates.save, round_["round"], lines, **kwargs)

	# --- the daily job --------------------------------------------------------------------------------------------

	def test_one_round_at_a_time_then_the_next_project(self):
		second = self.past_project()
		estimate_rounds.daily()
		estimate_rounds.daily()
		[round_] = self.rounds()
		self.assertEqual((round_.configuration, round_.status), (self.doc.name, "Open"))
		self.assertEqual(getdate(round_.closes_on), getdate(add_days(nowdate(), 14)))
		frappe.db.set_value("Estimate Round", round_.name, "closes_on", add_days(now_datetime(), -1))
		estimate_rounds.daily()
		self.assertEqual([(row.configuration, row.status) for row in self.rounds()],
			[(self.doc.name, "Closed"), (second.name, "Open")])

	def test_the_days_are_a_setting(self):
		self.switch(1, days=5)
		estimate_rounds.daily()
		self.assertEqual(getdate(self.rounds()[0].closes_on), getdate(add_days(nowdate(), 5)))

	def test_nothing_while_a_switch_is_off(self):
		for rounds, enabled in ((0, 1), (1, 0)):
			self.switch(rounds, enabled=enabled)
			estimate_rounds.daily()
			self.assertEqual(self.rounds(), [])
		self.assertEqual(frappe.db.count("Notification Log"), 0)

	def test_every_active_employee_is_told(self):
		gone = estimator(CAT)
		self.employee(gone, status="Left")
		estimate_rounds.daily()
		self.assertEqual(self.told(estimate_rounds.OPENED), sorted([ADA, BOB, COLLEAGUE]))
		for row in frappe.get_all("Notification Log", fields=["subject", "document_name", "link"]):
			self.assertNotIn("Secret", frappe.as_json(row))

	def test_one_reminder_for_those_who_can_still_estimate(self):
		estimate_rounds.daily()
		self.answer(ADA)
		self.book(self.doc, 1, "2026-02-02 09:00:00", employee=f"_T-{BOB}")
		[round_] = self.rounds()
		frappe.db.set_value("Estimate Round", round_.name, "opened_on", add_days(now_datetime(), -10))
		for days, expected in ((4, []), (2, [COLLEAGUE]), (1, [COLLEAGUE])):
			frappe.db.set_value("Estimate Round", round_.name, "closes_on", add_days(now_datetime(), days))
			estimate_rounds.daily()
			self.assertEqual(self.told(estimate_rounds.REMINDER), expected, days)

	def test_the_team_hears_once_that_no_project_is_left(self):
		frappe.db.delete("Implementation Configuration", {"name": self.doc.name})
		estimate_rounds.daily()
		estimate_rounds.daily()
		told = self.told(estimate_rounds.NONE_LEFT)
		self.assertEqual([told.count(user) for user in (ADA, BOB, COLLEAGUE)], [1, 1, 0])
		self.past_project()
		estimate_rounds.daily()
		self.assertEqual(len(self.rounds()), 1)

	# --- which project --------------------------------------------------------------------------------------------

	def test_a_project_that_cannot_be_compared_is_not_picked(self):
		frappe.db.delete("Implementation Configuration", {"name": self.doc.name})
		self.past_project(live=(LIVE, None))
		self.past_project(start=None)
		self.past_project(hours=0)
		self.assertIsNone(estimate_rounds.next_project())
		good = self.past_project()
		self.assertEqual(estimate_rounds.next_project(), good.name)

	def test_real_hours_run_from_the_start_to_the_last_go_live(self):
		doc = self.past_project(live=("2026-02-15", LIVE), hours=0)
		for hours, when, docstatus in ((1, "2026-01-09 23:00:00", 1), (2, "2026-01-10 00:00:00", 1),
				(4, "2026-03-20 23:00:00", 1), (8, "2026-03-21 00:00:00", 1), (16, "2026-02-01 09:00:00", 0),
				(32, "2026-02-01 09:00:00", 2)):
			self.book(doc, hours, when, docstatus=docstatus)
		self.assertEqual(estimate_rounds.real_hours(doc), 6)

	# --- the page ----------------------------------------------------------------------------------------------------

	def test_an_employee_estimates_and_sees_the_real_hours(self):
		estimate_rounds.daily()
		page = self.page(COLLEAGUE)
		lines = len(page["round"]["lines"])
		self.assertEqual([line["title"] for line in page["round"]["lines"] if line["line_type"] == MODULE], [self.stock, self.hr])
		result = self.answer(COLLEAGUE, 1, 9)
		self.assertEqual((result["hours_from"], result["hours_to"], result["real_hours"], result["complete"]),
			(lines, 9 * lines, 30, True))
		page = self.page(COLLEAGUE)
		self.assertIsNone(page["round"])
		self.assertEqual(page["results"], [result])

	def test_a_total_with_a_skipped_line_is_not_compared(self):
		estimate_rounds.daily()
		self.assertFalse(self.answer(ADA, skip=("Integrations",))["complete"])

	def test_the_page_does_not_tell_which_project_it_is(self):
		estimate_rounds.daily()
		text = frappe.as_json(self.page(ADA))
		self.answer(ADA)
		text += frappe.as_json(self.page(ADA))
		for secret in ("Secret", "secret", self.doc.name, self.doc.implementation):
			self.assertNotIn(secret, text)

	def test_who_worked_on_the_project_cannot_estimate_it(self):
		estimate_rounds.daily()
		lines = self.page(BOB)["round"]["lines"]
		self.book(self.doc, 1, "2026-02-02 09:00:00", employee=f"_T-{ADA}", docstatus=0)
		round_ = self.page(ADA)["round"]
		self.assertTrue(round_["worked_on_it"])
		self.assertNotIn("lines", round_)
		with self.assertRaises(frappe.ValidationError):
			self.as_user(ADA, personal_estimates.save, round_["round"], [{**lines[0], "hours_from": 1, "hours_to": 2}])
		self.assertFalse(self.page(BOB)["round"]["worked_on_it"])

	def test_everyone_gets_only_their_own_results(self):
		estimate_rounds.daily()
		self.answer(ADA)
		self.assertEqual(len(self.page(ADA)["results"]), 1)
		self.assertEqual(self.page(BOB)["results"], [])
		self.assertNotIn("real_hours", frappe.as_json(self.page(BOB)))

	def test_only_employees(self):
		estimate_rounds.daily()
		[round_] = self.rounds()
		estimator(WEBSITE, ("Sales User",))
		self.assertEqual(self.page(WEBSITE), {"enabled": True, "has_employee": False})
		with self.assertRaises(frappe.PermissionError):
			self.as_user(WEBSITE, personal_estimates.save, round_.name, [])

	def test_the_name_is_stored_only_when_it_was_told(self):
		self.switch(1, names=1)
		estimate_rounds.daily()
		self.assertTrue(self.page(ADA)["names_shown"])
		self.answer(ADA, told_name_is_shown=1)
		self.answer(BOB)
		self.assertEqual([frappe.db.get_value("Estimate", {"user": user}, "name_shown") for user in (ADA, BOB)], [1, 0])

	# --- the day a module went live -------------------------------------------------------------------------------

	def test_not_in_the_future(self):
		self.doc.modules[0].went_live_on = add_days(nowdate(), 1)
		with self.assertRaises(frappe.ValidationError):
			self.doc.save(ignore_permissions=True)
		self.doc.reload()
		self.doc.modules[0].went_live_on = nowdate()
		self.doc.save(ignore_permissions=True)

	def staff_save(self, rows, doctype="Implementation", name=None):
		payload = json.dumps({"schema": 1, "answers": {"modules": rows, "start_date": START, "answers": {"schema": 1}}})
		staff.save_for_record(doctype, name or self.doc.implementation, payload)

	def dates(self):
		return [str(day) if day else None for day in frappe.get_all("Configuration Module", filters={"parent": self.doc.name},
			order_by="idx asc", pluck="went_live_on")]

	def test_staff_set_and_clear_the_dates(self):
		rows = [{"module": self.stock, "target_level": 4}, {"module": self.hr, "target_level": 4}]
		self.staff_save(rows)  # a page that doesn't know the field
		self.assertEqual(self.dates(), [LIVE, LIVE])
		self.staff_save([{**rows[0], "went_live_on": "2026-02-02"}, {**rows[1], "went_live_on": ""}])
		self.assertEqual(self.dates(), ["2026-02-02", None])
		# only the description of an Implementation can set them
		values = [{"module": self.stock}]
		staff._set_went_live(values, {"modules": [{"module": self.stock, "went_live_on": "2026-02-09"}]}, self.doc.name, "Lead")
		self.assertEqual(str(values[0]["went_live_on"]), "2026-02-02")
		answers = staff.get_for_record("Implementation", self.doc.implementation)["answers"]
		self.assertEqual([row["went_live_on"] for row in answers["modules"]], ["2026-02-02", ""])
