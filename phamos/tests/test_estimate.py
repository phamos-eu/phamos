# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Estimates and the range on the form (phamos/phamos#2570): the switch, the rounds, and who may see what.

bench --site <site> run-tests --app phamos --module phamos.tests.test_estimate
"""

import frappe
import frappe.client
from phamos.tests.compat import FrappeTestCase
from frappe.utils import add_days, now_datetime

from phamos.configurator import estimates
from phamos.configurator.ranges import PROJECT_MANAGEMENT
from phamos.tests.test_configurator_ranges import ESTIMATORS, close, configuration, estimate, estimator, module

ADA, BOB, CAT, DAN = ESTIMATORS
ADMIN = "configurator-estimate-sm@example.com"
SALES = "configurator-estimate-sales@example.com"
COLLEAGUE = "configurator-estimate-employee@example.com"


class TestEstimate(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("estimate")
		frappe.db.delete("Estimate Line")
		frappe.db.delete("Estimate")
		frappe.db.set_single_value("Configurator Settings", {"estimates_enabled": 1, "company": None})
		for user in ESTIMATORS:
			estimator(user)
		estimator(ADMIN, ("System Manager", "Employee"))
		estimator(SALES, ("Sales User",))
		estimator(COLLEAGUE, ("Employee",))
		self.stock = module("Stock")
		self.doc = configuration([self.stock])

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.local.form_dict = frappe._dict()
		frappe.db.rollback(save_point="estimate")

	def range_for(self, user, doc=None):
		frappe.set_user(user)
		try:
			return estimates.get_range((doc or self.doc).name)
		finally:
			frappe.set_user("Administrator")

	def own(self, user):
		return frappe.get_doc("Estimate", {"user": user})

	# --- the switch ----------------------------------------------------------------------------------------

	def test_nothing_happens_while_it_is_off(self):
		frappe.db.set_single_value("Configurator Settings", "estimates_enabled", 0)
		self.assertEqual(self.range_for(ADA), {"enabled": False})
		with self.assertRaises(frappe.ValidationError):
			estimate(ADA, self.doc, **{self.stock: (1, 2)})
		frappe.set_user(ADA)
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Estimate Round", "configuration": self.doc.name}).insert()
		with self.assertRaises(frappe.ValidationError):
			estimates.get_lines(self.doc.name)
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.count("Estimate Round", {"configuration": self.doc.name}), 0)

	def test_no_estimate_into_an_open_round_once_it_is_switched_off(self):
		estimate(ADA, self.doc, **{self.stock: (1, 2)})
		frappe.db.set_single_value("Configurator Settings", "estimates_enabled", 0)
		with self.assertRaises(frappe.ValidationError):
			estimate(BOB, self.doc, **{self.stock: (1, 2)})

	# --- rounds ---------------------------------------------------------------------------------------------

	def test_the_first_estimate_opens_a_round_the_next_ones_join_it(self):
		estimate(ADA, self.doc, **{self.stock: (1, 2)})
		estimate(BOB, self.doc, **{self.stock: (1, 2)})
		[row] = frappe.get_all("Estimate Round", filters={"configuration": self.doc.name},
			fields=["name", "kind", "status", "closes_on"])
		self.assertEqual((row.kind, row.status), ("New Project", "Open"))
		self.assertGreaterEqual(row.closes_on, add_days(now_datetime(), 1))
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Estimate Round", "configuration": self.doc.name}).insert()

	def test_a_closed_round_takes_no_estimate(self):
		estimate(ADA, self.doc, **{self.stock: (1, 2)})
		first = frappe.db.get_value("Estimate Round", {"configuration": self.doc.name})
		close(self.doc)
		frappe.set_user(BOB)
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Estimate", "round": first,
				"lines": [{"line_type": "Module", "module": self.stock, "hours_from": 1, "hours_to": 2}]}).insert()
		estimates.save_estimate(self.doc.name, [{"line_type": "Module", "module": self.stock, "hours_from": 1,
			"hours_to": 2}])
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Estimate Round", first, "status"), "Closed")
		self.assertEqual(frappe.db.count("Estimate Round", {"configuration": self.doc.name}), 2)

	def test_who_may_open_a_round(self):
		for user in (SALES, COLLEAGUE, "Guest"):
			with self.assertRaises(frappe.PermissionError, msg=user):
				estimate(user, self.doc, **{self.stock: (1, 2)})
		self.assertEqual(frappe.db.count("Estimate Round", {"configuration": self.doc.name}), 0)

	def test_deleting_the_configuration_keeps_the_estimates(self):
		estimate(ADA, self.doc, **{self.stock: (1, 2)})
		round_ = self.own(ADA).round
		frappe.delete_doc("Implementation Configuration", self.doc.name)
		self.assertEqual(frappe.db.get_value("Estimate Round", round_, ["configuration", "status"]), (None, "Closed"))
		self.assertEqual(self.own(ADA).lines[0].module, self.stock)

	# --- what is saved --------------------------------------------------------------------------------------

	def test_only_the_hours_come_from_the_client(self):
		estimate(ADA, self.doc, **{self.stock: (1, 2)})
		frappe.set_user(BOB)
		doc = frappe.get_doc({"doctype": "Estimate", "round": estimates.open_round(self.doc.name).name, "user": ADA,
			"owner": ADA, "creation": "2099-01-01 00:00:00",
			"all_modules": 1, "lines": [
				{"line_type": "Module", "module": self.stock, "target_level": 1, "size_class": "over 50", "hours_from": 3,
					"hours_to": 5},
				{"line_type": "Training", "option": "all_users", "hours_from": 1, "hours_to": 1}]}).insert()
		self.assertEqual((doc.user, doc.owner, doc.all_modules), (BOB, BOB, 1))
		self.assertLess(frappe.utils.get_datetime(doc.creation), add_days(now_datetime(), 1))
		self.assertEqual([(row.line_type, row.target_level, row.size_class, row.hours_from, row.hours_to)
			for row in doc.lines], [("Module", 4, "11 to 50", 3, 5)])

	def test_once_per_person_and_round_and_never_changed(self):
		estimate(ADA, self.doc, **{self.stock: (1, 2)})
		with self.assertRaises(frappe.ValidationError):
			estimate(ADA, self.doc, **{self.stock: (3, 4)})
		doc = self.own(ADA)
		doc.lines[0].hours_to = 50
		for user, error in ((ADA, frappe.PermissionError), ("Administrator", frappe.ValidationError)):
			frappe.set_user(user)
			with self.assertRaises(error):
				doc.save()
			if user == ADA:
				with self.assertRaises(frappe.PermissionError):
					frappe.delete_doc("Estimate", doc.name)

	def test_hours_that_can_t_be(self):
		line = {"line_type": "Module", "module": self.stock}
		for low, high in ((5, 4), (-1, 4), ("nan", "nan"), (1, "inf"), (1, 1_000_000), (None, 4), (4, ""), (None, None), (0, 0)):
			frappe.set_user(ADA)
			frappe.db.savepoint("hours")
			with self.assertRaises(frappe.ValidationError, msg=(low, high)):
				estimates.save_estimate(self.doc.name, [{**line, "hours_from": low, "hours_to": high}])
			frappe.db.rollback(save_point="hours")
		for lines in ("nonsense", "5", [1], {}, "[]"):
			with self.assertRaises(Exception, msg=lines):
				estimates.save_estimate(self.doc.name, lines)
		estimates.save_estimate(self.doc.name, frappe.as_json([{**line, "hours_from": "0", "hours_to": "2.5"}]))
		self.assertEqual(self.own(ADA).lines[0].hours_to, 2.5)
		self.assertEqual(self.own(ADA).all_modules, 1)

	# --- who sees what --------------------------------------------------------------------------------------

	def test_nobody_reads_the_estimate_of_someone_else(self):
		for user in (ADA, BOB):
			estimate(user, self.doc, **{self.stock: (1, 2)})
		doc = self.own(ADA)
		for user in (BOB, CAT, ADMIN, SALES, COLLEAGUE):
			frappe.set_user(user)
			with self.subTest(user=user):
				self.assertFalse(frappe.has_permission("Estimate", "read", doc=doc.name))
				with self.assertRaises(frappe.PermissionError):
					frappe.client.get("Estimate", doc.name)
				with self.assertRaises(frappe.PermissionError):
					frappe.client.get("Estimate Line", doc.lines[0].name)
				own = {self.own(user).name} if user == BOB else set()
				if user == SALES:  # no Employee role
					with self.assertRaises(frappe.PermissionError):
						frappe.client.get_list("Estimate")
					with self.assertRaises(frappe.PermissionError):
						frappe.client.get_list("Estimate Line", parent="Estimate")
				else:
					self.assertEqual({row.name for row in frappe.client.get_list("Estimate")}, own)
					self.assertEqual({row.estimate for row in frappe.client.get_list("Estimate Line",
						fields=["parent as estimate", "hours_from"], parent="Estimate")}, own)
					self.assertEqual(frappe.client.get_count("Estimate", filters={"user": ADA}), 0)
				with self.assertRaises(frappe.PermissionError):
					frappe.has_permission("Estimate", "report", throw=True)

	def test_everyone_reads_their_own(self):
		for user in (ADA, BOB):
			estimate(user, self.doc, **{self.stock: (1, 2)})
		name = self.own(ADA).name
		frappe.set_user(ADA)
		self.assertEqual(frappe.client.get("Estimate", name)["user"], ADA)
		self.assertEqual([row.name for row in frappe.get_list("Estimate")], [name])
		self.assertEqual({row.parent for row in frappe.client.get_list("Estimate Line", fields=["parent"],
			parent="Estimate")}, {name})

	def test_the_range_needs_read_permission_on_the_configuration(self):
		for user in (COLLEAGUE, "Guest"):
			for function in (estimates.get_range, estimates.get_lines):
				frappe.set_user(user)
				with self.assertRaises(frappe.PermissionError, msg=user):
					function(self.doc.name)

	def test_an_open_round_hides_the_range_until_the_own_estimate(self):
		for user in (ADA, BOB, CAT):
			estimate(user, self.doc, **{self.stock: (10, 20)})
		self.assertEqual(self.range_for(ADA)["lines"][0]["hours_from"], 10)
		for user in (DAN, SALES, "Administrator"):
			hidden = self.range_for(user)
			self.assertTrue(hidden["hidden"], user)
			self.assertNotIn("lines", hidden)
			self.assertNotIn("total", hidden)
			self.assertEqual(set(hidden), {"enabled", "can_estimate", "open_until", "hidden"})
		close(self.doc)
		self.assertEqual(self.range_for(SALES)["lines"][0]["hours_to"], 20)
		self.assertNotIn("hidden", self.range_for(DAN))

	def test_the_form_gets_ranges_counts_and_words_but_no_person(self):
		needs = module("Selling", (self.stock, "High"))
		doc = configuration([needs], users=0, migration="")
		for user in (ADA, BOB, CAT):
			estimate(user, doc, **{needs: (10, 30), PROJECT_MANAGEMENT: (1, 3)})
		result = self.range_for(ADA, doc)
		first, management, data = result["lines"]
		self.assertEqual((first["source"], first["hours_from"], first["hours_to"]), ("Estimated, 3 people", 10, 30))
		self.assertEqual(first["notes"], [f"Usually needs {self.stock}, not chosen", "Number of users not known",
			"Wide range"])
		self.assertEqual((management["hours_from"], management["hours_to"]), (1, 3))
		self.assertEqual((data["source"], data["detail"]), ("No estimate yet", "Not answered"))
		self.assertEqual(result["total"], {"hours_from": 11, "hours_to": 33, "lowest": 11, "highest": 33,
			"average": 22, "average_low_high": 22, "average_from": 11, "average_to": 33})
		self.assertTrue(result["unclear"] and result["incomplete"])
		self.assertFalse(result["can_estimate"])
		for user in ESTIMATORS:
			self.assertNotIn(user, frappe.as_json(result))

	def test_the_button_is_for_those_who_may_open_a_round(self):
		self.assertTrue(self.range_for(ADA)["can_estimate"])
		self.assertFalse(self.range_for(SALES)["can_estimate"])
		self.assertFalse(self.range_for(ADMIN)["can_estimate"])
