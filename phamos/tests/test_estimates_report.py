# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The report "Estimates by Module" (phamos/phamos#2588): figures, filters, and who may see what.

bench --site <site> run-tests --app phamos --module phamos.tests.test_estimates_report
"""

import frappe
from frappe.desk.query_report import run

from phamos.configurator.ranges import (
	DATA,
	FIGURES,
	INTEGRATIONS,
	MODULE,
	PROJECT_MANAGEMENT,
	TRAINING,
	calculate,
	lines_of,
)
from phamos.tests.compat import FrappeTestCase
from phamos.tests.test_configurator_ranges import ESTIMATORS, close, configuration, estimate, estimator, module

REPORT = "Estimates by Module"
COLLEAGUE = "configurator-report-employee@example.com"
SALES = "configurator-report-sales@example.com"


class TestEstimatesReport(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("estimates_report")
		for doctype in ("Estimate Line", "Estimate", "Estimate Round"):
			frappe.db.delete(doctype)
		frappe.db.set_single_value("Configurator Settings", {"estimates_enabled": 1, "company": None})
		for user in ESTIMATORS:
			estimator(user)
		estimator(COLLEAGUE, ("Employee",))
		estimator(SALES, ("Sales User",))
		self.stock = module("Stock")
		self.hr = module("HR")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="estimates_report")

	def report(self, user=COLLEAGUE, **filters):
		frappe.set_user(user)
		try:
			return run(REPORT, filters=filters, ignore_prepared_report=True)
		finally:
			frappe.set_user("Administrator")

	def rows(self, user=COLLEAGUE, **filters):
		return self.report(user, **filters)["result"]

	def row(self, part, **filters):
		[row] = [row for row in self.rows(**filters) if row["part"] == part]
		return row

	def estimated(self, doc, *hours, closed=True):
		for user, given in zip(ESTIMATORS, hours, strict=False):
			estimate(user, doc, **given)
		if closed:
			close(doc)
		return doc

	def test_the_same_figures_as_on_the_configuration(self):
		doc = self.estimated(
			configuration([self.stock], migration="master_data", training="key_users", integrations=["A", "B"]),
			*[{self.stock: stock, PROJECT_MANAGEMENT: (2, 6), DATA: (4, 9), INTEGRATIONS: (10, 30), TRAINING: (1, 5)}
				for stock in ((10, 20), (20, 50), (30, 200))])
		on_form = {(line.line_type, line.module): line for line in calculate(lines_of(doc)).lines}
		for part, key in ((self.stock, (MODULE, self.stock)), (DATA, (DATA, None)), (TRAINING, (TRAINING, None))):
			row = self.row(part)
			self.assertEqual([row[figure] for figure in FIGURES], [round(on_form[key][figure], 1) for figure in FIGURES], part)
			self.assertEqual((row["people"], row["size"], row["unit"]), (3, "11 to 50", "Hours"))
			self.assertEqual(row["latest"], frappe.utils.getdate())
		self.assertEqual((self.row(self.stock)["hours_from"], self.row(self.stock)["hours_to"]), (20, 50))
		self.assertEqual((self.row(self.stock)["target_level"], self.row(DATA)["answer"]), (4, "Master data"))
		# per integration, and as a share of the modules: 20, 10 and 6.7 % of the lower hours
		row = self.row(INTEGRATIONS)
		self.assertEqual((row["hours_from"], row["hours_to"], row["unit"]), (5, 15, "Hours per integration"))
		# the chart has one scale: no percent and no hours per integration on it
		self.assertEqual({row["part"] for row in self.rows() if row["people"] and not row["in_hours"]},
			{INTEGRATIONS, PROJECT_MANAGEMENT})
		row = self.row(PROJECT_MANAGEMENT)
		self.assertEqual((row["lowest"], row["hours_from"], row["hours_to"], row["highest"]), (6.7, 10, 12, 30))
		self.assertEqual((row["unit"], row["people"]), ("% of the module hours", 3))

	def test_the_columns_of_the_excel_estimation_tool(self):
		# one row of the tool, "Filled by" three people: MIN, MAX, average of the people's middles, (MIN + MAX) / 2
		given = ((10, 20), (20, 50), (30, 200))
		self.estimated(configuration([self.stock]), *[{self.stock: hours} for hours in given])
		result = self.report()
		labels = {column["fieldname"]: column["label"] for column in result["columns"]}
		row = {labels[key]: value for key, value in self.row(self.stock).items() if key in FIGURES}
		middles = [(low + high) / 2 for low, high in given]
		self.assertEqual(row, {"Optimistic": 20, "Average Optimistic": 20, "Lowest Optimistic": 10, "Conservative": 50,
			"Average Conservative": 90, "Highest Conservative": 200, "Overall Average": sum(middles) / 3, "Average Low/High": 105})
		self.assertEqual(list(row), ["Optimistic", "Average Optimistic", "Lowest Optimistic", "Conservative",
			"Average Conservative", "Highest Conservative", "Overall Average", "Average Low/High"])
		self.assertEqual([labels[key] for key in labels if key in FIGURES], list(row))

	def test_fewer_than_three_people_show_their_number_only(self):
		self.estimated(configuration([self.stock]), *[{self.stock: (10, 20), PROJECT_MANAGEMENT: (1, 2)}] * 2)
		for part in (self.stock, PROJECT_MANAGEMENT):
			row = self.row(part)
			self.assertEqual(row["people"], 2)
			self.assertEqual({row[figure] for figure in FIGURES} | {row["latest"]}, {None})
		# and a module nobody estimated is listed too, so the gap shows
		self.assertEqual(self.row(self.hr)["people"], 0)
		self.assertNotIn("hours_from", self.row(self.hr))

	def test_every_size_and_answer_has_a_row_of_its_own(self):
		for users in (5, 0):
			self.estimated(configuration([self.stock], users=users, migration=""), *[{self.stock: (1, 2), DATA: (1, 2)}] * 3)
		self.assertEqual([row["size"] for row in self.rows(part=self.stock)], ["up to 10", "Not known"])
		self.assertEqual({row["answer"] for row in self.rows(part=DATA)}, {"Not answered"})

	def test_filters(self):
		self.estimated(configuration([self.stock], users=5), *[{self.stock: (1, 2)}] * 3)
		past = self.estimated(configuration([self.hr], users=100), *[{self.hr: (1, 2), PROJECT_MANAGEMENT: (1, 1)}] * 3)
		frappe.db.set_value("Estimate Round", {"configuration": past.name}, "kind", "Past Project")

		def parts(**filters):
			return [row["part"] for row in self.rows(**filters) if row["people"]]

		self.assertEqual(parts(), [self.hr, self.stock, PROJECT_MANAGEMENT])
		self.assertEqual(parts(part="stock"), [self.stock])
		self.assertEqual(parts(size_class="over 50"), [self.hr])
		self.assertEqual(parts(target_level=4), [self.hr, self.stock])
		self.assertEqual(parts(target_level=7), [])
		self.assertEqual(parts(kind="Past Project"), [self.hr, PROJECT_MANAGEMENT])
		self.assertEqual(parts(kind="New Project"), [self.stock])

	def test_open_rounds_count_only_for_who_has_estimated(self):
		self.estimated(configuration([self.stock]), *[{self.stock: (1, 2), PROJECT_MANAGEMENT: (1, 1)}] * 3, closed=False)
		result = self.report()
		self.assertEqual([row["people"] for row in result["result"] if row["part"] in (self.stock, PROJECT_MANAGEMENT)], [0])
		self.assertIn("haven't estimated in yet: 1", result["message"])
		result = self.report(ESTIMATORS[0])
		self.assertEqual([row["people"] for row in result["result"] if row["part"] == self.stock], [3])
		self.assertNotIn("haven't estimated", result["message"])

	def test_who_may_open_it(self):
		self.estimated(configuration([self.stock]), *[{self.stock: (1, 2)}] * 3)
		# a colleague limited to some records (User Permission) sees the same: nothing in here links to a record
		frappe.get_doc({"doctype": "User Permission", "user": COLLEAGUE, "allow": "Implementation Module",
			"for_value": self.hr, "apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
		self.assertEqual(self.row(self.stock)["people"], 3)
		for user in (SALES, "Guest"):
			with self.assertRaises(frappe.PermissionError, msg=user):
				self.report(user)

	def test_no_names(self):
		self.estimated(configuration([self.stock]), *[{self.stock: (1, 2)}] * 3)
		text = frappe.as_json(self.report())
		for user in ESTIMATORS:
			self.assertNotIn(user, text)
			self.assertNotIn(user.split("@")[0], text)

	def test_empty_while_switched_off(self):
		self.estimated(configuration([self.stock]), *[{self.stock: (1, 2)}] * 3)
		frappe.db.set_single_value("Configurator Settings", "estimates_enabled", 0)
		result = self.report()
		self.assertEqual(result["result"], [])
		self.assertIn("switched off", result["message"])
