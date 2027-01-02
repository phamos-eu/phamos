# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Size classes (phamos/phamos#2569) and ranges from estimates (phamos/phamos#2570) of a configuration.

bench --site <site> run-tests --app phamos --module phamos.tests.test_configurator_ranges
"""

import json

import frappe
from phamos.tests.compat import FrappeTestCase
from frappe.utils import add_to_date, now_datetime

from phamos.configurator import estimates
from phamos.configurator.ranges import (
	DATA,
	FIGURES,
	INTEGRATIONS,
	MODULE,
	PROJECT_MANAGEMENT,
	TRAINING,
	calculate,
	lines_of,
	size_class,
)

PREFIX = "_Test Cfg Range "
ESTIMATORS = [f"configurator-estimator-{number}@example.com" for number in range(1, 5)]


def estimator(email, roles=("phamos Implementation", "Employee")):
	"""A user who may estimate. HRMS takes the Employee role from users without an Employee record, so the roles are
	added as rows."""
	if not frappe.db.exists("User", email):
		frappe.get_doc({"doctype": "User", "email": email, "first_name": email.split("@")[0],
			"send_welcome_email": 0}).insert(ignore_permissions=True)
	for role in set(roles) - set(frappe.get_roles(email)):
		frappe.get_doc({"doctype": "Has Role", "parent": email, "parenttype": "User", "parentfield": "roles",
			"role": role}).db_insert()
	frappe.clear_cache(user=email)
	return email


def module(name, *needs):
	"""An Implementation Module; ``needs``: (module, strength)."""
	name = PREFIX + name
	frappe.get_doc({"doctype": "Implementation Module", "name": name, "module_name": name,
		"offered_in_configurator": 1}).db_insert()
	for idx, (needed, strength) in enumerate(needs, 1):
		frappe.get_doc({"doctype": "Implementation Module Dependency", "name": frappe.generate_hash(length=10),
			"parent": name, "parenttype": "Implementation Module", "parentfield": "depends_on", "idx": idx,
			"module": needed, "strength": strength, "reason_en": "x", "reason_de": "x"}).db_insert()
	return name


def configuration(modules, users=20, migration="none", training="none", integrations=(), **values):
	return frappe.get_doc({"doctype": "Implementation Configuration", "origin": "Staff", "number_of_users": users,
		"company_name": PREFIX + "GmbH", "modules": [{"module": m, "target_level": 4} for m in modules],
		"answers": json.dumps({"schema": 1, "migration": migration, "training": training,
			"integrations": list(integrations)}), **values}).insert(ignore_permissions=True)


def estimate(user, doc, **hours):
	"""Save ``user``'s estimate. ``hours``: {line type or module: (from, to)}, with "_" for spaces in line types."""
	frappe.set_user(user)
	try:
		estimates.save_estimate(doc.name, [{"line_type": line.line_type, "module": line.module,
			"hours_from": hours[key][0], "hours_to": hours[key][1]} for line in lines_of(doc)
			if (key := line.module or line.line_type) in hours])
	finally:
		frappe.set_user("Administrator")


def close(doc):
	frappe.db.set_value("Estimate Round", {"configuration": doc.name}, "closes_on", add_to_date(now_datetime(), hours=-1))


def line(doc, line_type, module=None):
	return next(row for row in calculate(lines_of(doc)).lines if (row.line_type, row.module) == (line_type, module))


class TestSizeClass(FrappeTestCase):
	def test_borders(self):
		for number, expected in ((1, "up to 10"), (10, "up to 10"), (11, "11 to 50"), (50, "11 to 50"), (51, "over 50"),
				(100_000, "over 50")):
			self.assertEqual(size_class(number), expected, number)

	def test_no_class_without_a_number(self):
		for number in (None, "", 0, -3):
			self.assertIsNone(size_class(number), number)


class TestRanges(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("configurator_ranges")
		frappe.db.delete("Estimate Line")
		frappe.db.delete("Estimate")
		frappe.db.set_single_value("Configurator Settings", "estimates_enabled", 1)
		for user in ESTIMATORS:
			estimator(user)
		self.stock = module("Stock")
		self.selling = module("Selling", (self.stock, "High"))
		self.hr = module("HR", (self.stock, "Low"))

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="configurator_ranges")

	def range_of(self, doc, line_type, module=None):
		row = line(doc, line_type, module)
		return (row.hours_from, row.hours_to, row.people)

	def extremes(self, doc, line_type, module=None):
		row = line(doc, line_type, module)
		return (row.lowest, row.highest)

	def average(self, doc, line_type, module=None):
		row = line(doc, line_type, module)
		return (round(row.average_from, 1), round(row.average_to, 1))

	def estimate_all(self, doc, *hours):
		"""One estimate per entry: the first person gives the first one, and so on."""
		for user, given in zip(ESTIMATORS, hours, strict=False):
			estimate(user, doc, **given)

	def test_lines_of_a_configuration(self):
		doc = configuration([self.stock, self.selling], migration="master_data", training="key_users",
			integrations=["DATEV", "Shopify"])
		self.assertEqual([(row.line_type, row.module, row.option, row.quantity, row.size_class) for row in lines_of(doc)], [
			(MODULE, self.stock, None, None, "11 to 50"), (MODULE, self.selling, None, None, "11 to 50"),
			(PROJECT_MANAGEMENT, None, None, None, None), (DATA, None, "master_data", None, "11 to 50"),
			(INTEGRATIONS, None, None, 2, None), (TRAINING, None, "key_users", None, "11 to 50")])
		# nothing to take over, nobody to train: no lines; not answered, or an old free text: still a line
		self.assertEqual([row.line_type for row in lines_of(configuration([self.stock]))], [MODULE, PROJECT_MANAGEMENT])
		unanswered = lines_of(configuration([], migration="", training="Ask Erika"))
		self.assertEqual([(row.line_type, row.option) for row in unanswered], [(DATA, None), (TRAINING, None)])

	def test_three_people_give_the_medians_two_give_nothing(self):
		doc = configuration([self.stock])
		estimate(ESTIMATORS[0], doc, **{self.stock: (10, 20)})
		estimate(ESTIMATORS[1], doc, **{self.stock: (12, 90)})
		self.assertEqual(self.range_of(doc, MODULE, self.stock), (None, None, 0))
		self.assertTrue(calculate(lines_of(doc)).incomplete)
		estimate(ESTIMATORS[2], doc, **{self.stock: (40, 50)})
		self.assertEqual(self.range_of(doc, MODULE, self.stock), (12, 50, 3))
		# around the medians: the lowest "from" and the highest "to" of anyone
		self.assertEqual(self.extremes(doc, MODULE, self.stock), (10, 90))
		self.assertEqual(self.average(doc, MODULE, self.stock), (20.7, 53.3))
		self.assertEqual(line(doc, MODULE, self.stock).average, 37)
		# another level or size is another thing to estimate
		self.assertIsNone(line(configuration([self.stock], users=5), MODULE, self.stock).hours_from)
		other = configuration([self.stock])
		other.modules[0].target_level = 6
		self.assertIsNone(line(other, MODULE, self.stock).hours_from)

	def test_a_second_estimate_replaces_the_first(self):
		doc = configuration([self.stock])
		self.estimate_all(doc, *[{self.stock: (10, 20)}] * 3)
		again = configuration([self.stock])
		estimate(ESTIMATORS[0], again, **{self.stock: (30, 40)})
		self.assertEqual(self.range_of(doc, MODULE, self.stock), (10, 20, 3))
		estimate(ESTIMATORS[1], again, **{self.stock: (30, 40)})
		self.assertEqual(self.range_of(doc, MODULE, self.stock), (30, 40, 3))

	def test_what_is_not_known_widens_the_line(self):
		small, large = (configuration([self.stock], users=users, migration=migration, training="all_users")
			for users, migration in ((5, "master_data"), (200, "history")))
		self.estimate_all(small, *[{self.stock: (10, 20), DATA: (4, 8), TRAINING: (2, 3)}] * 3)
		self.estimate_all(large, *[{self.stock: (50, 80), DATA: (30, 60)}] * 3)
		no_size = configuration([self.stock], users=0, migration="master_data", training="all_users")
		self.assertEqual(self.range_of(no_size, MODULE, self.stock), (10, 80, 3))
		self.assertEqual(self.range_of(no_size, DATA), (4, 8, 3))
		self.assertEqual(line(no_size, DATA).unknown, ["size"])
		# no answer may also mean nothing to do: from 0 to the most of any answer
		no_answer = configuration([self.stock], users=5, migration="")
		self.assertEqual(self.range_of(no_answer, DATA), (0, 8, 3))
		nothing_known = configuration([self.stock], users=0, migration="")
		self.assertEqual(self.range_of(nothing_known, DATA), (0, 60, 3))
		self.assertEqual(self.extremes(nothing_known, DATA), (0, 60))
		self.assertEqual(self.average(nothing_known, DATA), (0, 60))
		self.assertEqual(line(nothing_known, DATA).unknown, ["size", "answer"])

	def test_a_group_of_two_never_shows_even_when_the_size_is_not_known(self):
		for users, people in ((5, ESTIMATORS[:2]), (200, ESTIMATORS[2:])):
			doc = configuration([self.stock], users=users)
			for user in people:
				estimate(user, doc, **{self.stock: (1, 999)})
		self.assertEqual(self.range_of(configuration([self.stock], users=0), MODULE, self.stock), (None, None, 0))
		self.assertEqual(self.extremes(configuration([self.stock], users=0), MODULE, self.stock), (None, None))

	def test_integrations_are_hours_per_integration(self):
		self.estimate_all(configuration([self.stock], integrations=["A", "B"]),
			*[{INTEGRATIONS: hours} for hours in ((10, 40), (20, 40), (20, 80))])
		doc = configuration([self.hr], users=500, integrations=["X", "Y", "Z"])
		self.assertEqual(self.range_of(doc, INTEGRATIONS), (30, 60, 3))
		self.assertEqual(self.extremes(doc, INTEGRATIONS), (15, 120))
		self.assertEqual(self.average(doc, INTEGRATIONS), (25, 80))

	def test_the_other_figures_of_project_management_and_the_total(self):
		doc = configuration([self.stock])
		self.estimate_all(doc, *[{self.stock: (10, 20), PROJECT_MANAGEMENT: hours} for hours in ((1, 2), (2, 4), (3, 10))])
		self.assertEqual([round(hours, 6) for hours in self.extremes(doc, PROJECT_MANAGEMENT)], [1, 10])
		self.assertEqual(self.average(doc, PROJECT_MANAGEMENT), (2, 5.3))
		result = calculate(lines_of(doc))
		self.assertEqual([round(result[figure], 1) for figure in FIGURES], [12, 24, 11, 30, 18.7, 20.5, 12, 25.3])

	def test_project_management_is_a_share_of_the_modules(self):
		doc = configuration([self.stock, self.selling])
		hours = {self.stock: (10, 20), self.selling: (30, 60), PROJECT_MANAGEMENT: (4, 16)}
		self.estimate_all(doc, hours, hours)
		# a skipped module keeps an estimate out of the share
		estimate(ESTIMATORS[2], doc, **{self.stock: (10, 20), PROJECT_MANAGEMENT: (100, 200)})
		self.assertEqual(line(doc, PROJECT_MANAGEMENT).people, 0)
		self.assertTrue(line(doc, PROJECT_MANAGEMENT).waits, "the second module has two estimates only")
		estimate(ESTIMATORS[3], doc, **hours)
		row = line(doc, PROJECT_MANAGEMENT)
		self.assertEqual((round(row.hours_from, 6), round(row.hours_to, 6), row.people), (4, 16, 3))
		# the same share for other modules: 10 % of 10, 20 % of 20
		row = line(configuration([self.stock]), PROJECT_MANAGEMENT)
		self.assertEqual((round(row.hours_from, 6), round(row.hours_to, 6)), (1, 4))

	def test_project_management_never_turns_around(self):
		# 20 % of the lower hours, but only 10 % of the higher ones
		self.estimate_all(configuration([self.stock]), *[{self.stock: (50, 100), PROJECT_MANAGEMENT: (10, 10)}] * 3)
		narrow = configuration([self.hr])
		self.estimate_all(narrow, *[{self.hr: (90, 100)}] * 3)
		row = line(narrow, PROJECT_MANAGEMENT)
		self.assertIsNotNone(row.hours_from)
		self.assertLessEqual(row.hours_from, row.hours_to)
		self.assertLessEqual(row.lowest, row.hours_from)
		self.assertGreaterEqual(row.highest, row.hours_to)
		self.assertLessEqual(row.average_from, row.average_to)

	def test_a_missing_module_is_a_flag_and_adds_no_hours(self):
		doc = configuration([self.selling])
		self.estimate_all(doc, *[{self.selling: (10, 20), PROJECT_MANAGEMENT: (1, 2)}] * 3)
		result = calculate(lines_of(doc))
		self.assertEqual([dep.module for dep in result.lines[0].missing], [self.stock])
		self.assertTrue(result.unclear)
		self.assertEqual((result.hours_from, result.hours_to, result.incomplete), (11, 22, False))
		self.assertFalse(calculate(lines_of(configuration([self.selling, self.stock]))).unclear)
		weak = calculate(lines_of(configuration([self.hr])))
		self.assertEqual((len(weak.lines[0].missing), weak.unclear), (1, False))

	def test_wide_range(self):
		doc = configuration([self.stock, self.hr])
		self.estimate_all(doc, *[{self.stock: (10, 20), self.hr: (10, 21)}] * 3)
		self.assertFalse(line(doc, MODULE, self.stock).wide)
		self.assertTrue(line(doc, MODULE, self.hr).wide)
