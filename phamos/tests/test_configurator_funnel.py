"""The configurator's funnel report (phamos/phamos#2544).

bench --site <site> run-tests --app phamos --module phamos.tests.test_configurator_funnel
"""

import frappe
from frappe.desk.query_report import run
from phamos.tests.compat import FrappeTestCase
from frappe.utils import add_days, nowdate

from phamos.api.sales_configurator import get_configurator_funnel
from phamos.configurator import steps
from phamos.tests.test_configurator_web import CUSTOMER, SALES, _user

REPORT = "Configurator Funnel"
SENT = "Sent to phamos"


class TestConfiguratorFunnel(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.settings = frappe.db.get_single_value("Configurator Settings", "step_log_enabled")
		self.guests = frappe.db.get_single_value("Configurator Settings", "guests_enabled")
		frappe.db.savepoint("configurator_funnel")
		frappe.db.delete(steps.DOCTYPE)
		self._set(step_log_enabled=1, guests_enabled=1)
		self.count = 0
		self.addCleanup(self._restore)

	def _restore(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="configurator_funnel")
		self._set(step_log_enabled=self.settings, guests_enabled=self.guests)

	def _set(self, **values):
		frappe.db.set_single_value("Configurator Settings", values)

	def _session(self, *rows, language="de", user="Guest", day=None):
		"""One visit, logged as the page logs it; `rows` are (stage id, outcome, seconds)."""
		self.count += 1
		code = f"{self.count:032x}"
		frappe.set_user(user)
		for stage, outcome, seconds in rows:
			steps.log_step(code, stage, outcome, seconds, language)
		frappe.set_user("Administrator")
		if day:
			frappe.db.set_value(steps.DOCTYPE, {"session_code": code}, "day", day, update_modified=False)

	def _report(self, user="Administrator", **filters):
		frappe.set_user(user)
		try:
			out = run(REPORT, filters={"from_date": nowdate(), "to_date": nowdate(), **filters})
		finally:
			frappe.set_user("Administrator")
		return out

	def _table(self, **filters):
		return {r["stage"]: (r["started"], r["finished"], r.get("median_time")) for r in self._report(**filters)["result"]}

	def test_counts_fall_as_the_visits_did(self):
		self._session(("A", "Continued", 10), ("B", "Continued", 60), ("C", "Left the Page", 500))
		self._session(("A", "Continued", 20), ("B", "Left the Page", 5))
		self._session(("A", "Continued", 60), ("B", "Continued", 100), ("C", "Continued", 30), ("D", "Continued", 40),
			("E", "Continued", 50), ("F", "Continued", 70), ("H", "Sent", 80))
		self._session(("A", "Left the Page", 3))
		table = self._table()
		self.assertEqual(list(table), [*steps.STAGES.values(), SENT], "every stage, in the order of the page")
		self.assertEqual(table["Start"], (4, 3, 20), "the median leaves out who did not finish")
		self.assertEqual(table["Modules"], (3, 2, 80))
		self.assertEqual(table["Add-ons and apps"], (2, 1, 30))
		self.assertEqual(table["Hosting and support"], (1, 1, 40))
		times = {r["stage"]: (r.get("fastest_time"), r["median_time"], r.get("slowest_time"))
			for r in self._report()["result"] if r["stage"] != SENT}
		self.assertEqual(times["Start"], (10, 20, 60), "without the visitor who left after 3 seconds")
		self.assertEqual(times["Modules"], (60, 80, 100))
		self.assertEqual(times["Summary"], (80, 80, 80))
		self.assertEqual(table["Summary"], (1, 1, 80))
		self.assertEqual(table[SENT], (None, 1, None))

	def test_going_back_counts_a_session_once(self):
		self._session(("A", "Continued", 10), ("B", "Continued", 60), ("C", "Went Back", 5), ("B", "Continued", 20),
			("C", "Left the Page", 1))
		table = self._table()
		self.assertEqual(table["Modules"], (1, 1, 80), "both visits added up")
		self.assertEqual(table["Add-ons and apps"], (1, 0, None))
		row = next(r for r in self._report()["result"] if r["stage"] == "Add-ons and apps")
		self.assertEqual((row["fastest_time"], row["slowest_time"]), (None, None), "nobody finished it")

	def test_a_stage_without_its_own_row_was_still_opened(self):
		"""A phone that closes the page in the background leaves no row for the last stage."""
		self._session(("A", "Continued", 10), ("B", "Continued", 60))
		table = self._table()
		self.assertEqual(table["Add-ons and apps"], (1, 0, None))
		self.assertEqual(table["Hosting and support"], (0, 0, None))

	def test_sent_counts_sessions_not_clicks(self):
		self._session(("H", "Sent", 30), ("B", "Continued", 5), ("H", "Sent", 10))
		self._session(("H", "Left the Page", 30))
		table = self._table()
		self.assertEqual(table["Summary"], (2, 1, 40))
		self.assertEqual(table[SENT], (None, 1, None))

	def test_filters(self):
		self._session(("A", "Continued", 10))
		self._session(("A", "Continued", 20), language="en")
		self._session(("A", "Continued", 30), user=_user(SALES, ["Sales User"]))
		self._session(("A", "Continued", 40), day=add_days(nowdate(), -10))
		started = lambda **filters: self._table(**filters)["Start"][0]
		self.assertEqual(started(), 2, "staff runs are left out")
		self.assertEqual(started(include_staff=1), 3)
		self.assertEqual(started(language="en"), 1)
		self.assertEqual(started(from_date=add_days(nowdate(), -10)), 3)
		self.assertEqual(started(from_date=add_days(nowdate(), -10), to_date=add_days(nowdate(), -1)), 1)
		self.assertRaises(frappe.ValidationError, self._report, from_date=nowdate(), to_date=add_days(nowdate(), -1))

	def test_no_visits_and_log_off(self):
		table = self._table()
		self.assertEqual(table["Start"], (0, 0, None))
		self.assertEqual(table[SENT], (None, 0, None))
		self.assertNotIn("switched off", self._report()["message"])
		self._set(step_log_enabled=0)
		self.assertIn("switched off", self._report()["message"])

	def test_only_sales_opens_it(self):
		self.assertTrue(self._report(user=_user(SALES, ["Sales User"]))["result"])
		self.assertRaises(frappe.PermissionError, self._report, user=_user(CUSTOMER, ["Customer"]))

	def _cockpit(self, user="Administrator", **filters):
		frappe.set_user(user)
		try:
			return get_configurator_funnel(**filters)
		finally:
			frappe.set_user("Administrator")

	def test_the_sales_cockpit_shows_the_figures_of_the_report(self):
		self._session(("A", "Continued", 10), ("B", "Left the Page", 5))
		self._session(("A", "Continued", 20), ("B", "Left the Page", 5), language="en")
		self._session(("A", "Continued", 30), ("B", "Continued", 60), ("H", "Sent", 80), day=add_days(nowdate(), -29))
		self._session(("A", "Left the Page", 1), user=_user(SALES, ["Sales User"]))
		for filters in ({}, {"language": "en"}, {"include_staff": 1}):
			out = self._cockpit(user=_user(SALES, ["Sales User"]), days=30, **filters)
			*stages, sent = self._report(from_date=add_days(nowdate(), -29), **filters)["result"]
			self.assertEqual(out["stages"], stages, filters)
			self.assertEqual(out["sent"], sent["finished"], filters)
		out = self._cockpit(days="30")
		self.assertEqual((out["sessions"], out["sent"]), (3, 1))
		self.assertEqual(out["biggest_loss"], {"stage": "Modules", "lost": 2, "started": 3})
		self.assertEqual(self._cockpit(days=7)["sessions"], 2)

	def test_the_sales_cockpit_compares_with_the_ranges_before(self):
		day = lambda back: add_days(nowdate(), -back)
		for back in (0, 6):
			self._session(("A", "Continued", 10), ("B", "Left the Page", 5), day=day(back))
		for back in (7, 8, 9, 13):
			self._session(("A", "Continued", 10), ("B", "Left the Page", 5), day=day(back))
		self._session(("A", "Left the Page", 10), day=day(13))
		self._session(("H", "Sent", 10), day=day(20))
		out = self._cockpit(days=7)
		self.assertEqual((out["sessions"], [r["sessions"] for r in out["earlier"]]), (2, [5, 1]), "no gap, no overlap")
		self.assertEqual([r["sent"] for r in out["earlier"]], [0, 1])
		self.assertEqual((str(out["earlier"][0]["from_date"]), str(out["earlier"][0]["to_date"])), (day(13), day(7)))
		self.assertEqual((out["compared"]["sessions"]["delta"], out["compared"]["sessions"]["tone"]), (-3, "below"))
		self.assertEqual(out["biggest_loss"], {"stage": "Modules", "lost": 2, "started": 2})
		self.assertEqual(out["biggest_loss_before"], {"stage": "Modules", "lost": 4, "started": 4})

	def test_a_range_the_log_does_not_cover_is_not_compared(self):
		self._session(("A", "Continued", 10))
		self._session(("A", "Continued", 10), day=add_days(nowdate(), -12), language="en")
		out = self._cockpit(days=7)
		self.assertEqual((out["earlier"], out["compared"]["sessions"]["delta"]), ([], None))
		self._session(("A", "Continued", 10), day=add_days(nowdate(), -13), language="en")
		out = self._cockpit(days=7, language="de")
		self.assertEqual([r["sessions"] for r in out["earlier"]], [0], "covered, only nobody came in this language")
		self.assertIsNone(out["biggest_loss_before"]["lost"] or None)

	def test_the_sales_cockpit_without_visits(self):
		out = self._cockpit()
		self.assertEqual((out["sessions"], out["sent"], out["biggest_loss"]), (0, 0, None))
		self.assertTrue(out["step_log_enabled"])

	def test_the_sales_cockpit_refuses_others_and_unknown_filters(self):
		self.assertRaises(frappe.PermissionError, self._cockpit, user=_user(CUSTOMER, ["Customer"]))
		self.assertRaises(frappe.PermissionError, self._cockpit, user="Guest")
		self.assertRaises(frappe.ValidationError, self._cockpit, days=5000)
		self.assertRaises(frappe.ValidationError, self._cockpit, language="fr")
