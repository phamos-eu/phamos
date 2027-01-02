# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Who estimated what (phamos/phamos#2586): who may see names, and whose.

bench --site <site> run-tests --app phamos --module phamos.tests.test_estimators
"""

import frappe
import frappe.client

from phamos.configurator import estimates
from phamos.configurator.estimators import who_estimated
from phamos.configurator.ranges import INTEGRATIONS, MODULE, PROJECT_MANAGEMENT
from phamos.tests.compat import FrappeTestCase
from phamos.tests.test_configurator_ranges import ESTIMATORS, close, configuration, estimator, module

ADA, BOB, CAT, DAN = ESTIMATORS
ADMIN = "configurator-estimate-sm@example.com"
SALES = "configurator-estimate-sales@example.com"
COLLEAGUE = "configurator-estimate-employee@example.com"


class TestEstimators(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("estimators")
		for doctype in ("Estimate Line", "Estimate", "Estimate Round"):
			frappe.db.delete(doctype)
		self.switch(1)
		for user in ESTIMATORS:
			estimator(user)
		estimator(ADMIN, ("System Manager", "Employee"))
		estimator(SALES, ("Sales User",))
		estimator(COLLEAGUE, ("Employee",))
		self.stock = module("Stock")
		self.hr = module("HR")
		self.doc = configuration([self.stock])

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="estimators")

	def switch(self, names, enabled=1):
		frappe.db.set_single_value("Configurator Settings", {"estimates_enabled": enabled, "show_estimator_names": names,
			"company": None})

	def as_user(self, user, method, *args, **kwargs):
		frappe.set_user(user)
		try:
			return method(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")

	def estimate(self, user, low, high, doc=None, told=1, line_type=MODULE, line_module=None):
		"""One line, as the dialog saves it."""
		line = {"line_type": line_type, "module": (line_module or self.stock) if line_type == MODULE else None,
			"hours_from": low, "hours_to": high}
		self.as_user(user, estimates.save_estimate, (doc or self.doc).name, [line], told_name_is_shown=told)

	def seen_by(self, user, doc=None):
		return self.as_user(user, who_estimated, (doc or self.doc).name)

	def people(self, doc=None):
		return self.seen_by(ADA, doc)["people"]

	# --- who sees names ------------------------------------------------------------------------------------------

	def test_the_team_sees_every_person_side_by_side(self):
		for user, low, high in ((ADA, 10, 20), (BOB, 20, 30), (CAT, 30, 40)):
			self.estimate(user, low, high)
		result = self.seen_by(ADA)
		self.assertEqual(result["people"], [frappe.utils.get_fullname(user) for user in (ADA, BOB, CAT)])
		line = result["lines"][0]
		self.assertEqual((line["title"], line["hours_from"], line["hours_to"]), (self.stock, 20, 30))
		self.assertEqual([(cell["hours_from"], cell["hours_to"]) for cell in line["estimates"]], [(10, 20), (20, 30), (30, 40)])
		self.assertEqual(result["totals"][2], {"hours_from": 30, "hours_to": 40})
		self.assertFalse(result["left_out"])

	def test_nobody_without_the_role(self):
		self.estimate(ADA, 10, 20)
		close(self.doc)
		for user in (ADMIN, SALES, COLLEAGUE, "Guest"):
			with self.assertRaises(frappe.PermissionError, msg=user):
				self.seen_by(user)
		for user in (ADMIN, SALES):
			result = self.as_user(user, estimates.get_range, self.doc.name)
			self.assertFalse(result["can_see_names"], user)
			self.assertNotIn(frappe.utils.get_fullname(ADA), frappe.as_json(result))
		self.assertTrue(self.as_user(ADA, estimates.get_range, self.doc.name)["can_see_names"])

	def test_the_records_stay_private(self):
		self.estimate(ADA, 10, 20)
		name = frappe.db.get_value("Estimate", {"user": ADA})
		for user in (BOB, ADMIN):
			self.assertEqual(self.as_user(user, frappe.client.get_list, "Estimate", fields=["name", "user"]), [])
			with self.assertRaises(frappe.PermissionError, msg=user):
				self.as_user(user, frappe.client.get, "Estimate", name)

	def test_nothing_while_a_switch_is_off(self):
		self.estimate(ADA, 10, 20)
		self.switch(0)
		with self.assertRaises(frappe.PermissionError):
			self.seen_by(ADA)
		self.assertFalse(self.as_user(ADA, estimates.get_range, self.doc.name)["can_see_names"])
		self.switch(1, enabled=0)
		with self.assertRaises(frappe.ValidationError):
			self.seen_by(ADA)

	def test_in_an_open_round_only_after_the_own_estimate(self):
		self.estimate(ADA, 10, 20)
		with self.assertRaises(frappe.PermissionError):
			self.seen_by(BOB)
		self.estimate(BOB, 10, 20)
		self.assertEqual(len(self.seen_by(BOB)["people"]), 2)
		close(self.doc)
		self.assertEqual(len(self.seen_by(CAT)["people"]), 2)

	# --- whose name ------------------------------------------------------------------------------------------------

	def test_who_was_not_told_has_no_name(self):
		self.estimate(ADA, 10, 20)
		self.estimate(BOB, 11, 21, told=0)  # the dialog was opened before the switch
		self.switch(0)
		self.estimate(CAT, 12, 22, told=1)  # says so, but the switch is off
		self.switch(1)
		# not through save_estimate, and claiming the name itself
		frappe.set_user(DAN)
		frappe.get_doc({"doctype": "Estimate", "round": frappe.db.get_value("Estimate Round", {"configuration": self.doc.name}),
			"name_shown": 1, "lines": [{"line_type": MODULE, "module": self.stock, "hours_from": 13, "hours_to": 23}]}).insert()
		frappe.set_user("Administrator")
		result = self.seen_by(ADA)
		self.assertEqual(result["people"], [frappe.utils.get_fullname(ADA), None, None, None])
		text = frappe.as_json(result)
		for user in (BOB, CAT, DAN):
			self.assertNotIn(user, text)
			self.assertNotIn(frappe.utils.get_fullname(user), text)

	def test_the_dialog_tells_it_only_while_the_switch_is_on(self):
		self.assertTrue(self.as_user(ADA, estimates.get_lines, self.doc.name)["names_shown"])
		self.switch(0)
		self.assertFalse(self.as_user(ADA, estimates.get_lines, self.doc.name)["names_shown"])

	def test_only_the_latest_estimate_of_a_person(self):
		self.estimate(ADA, 1, 2, told=0)
		close(self.doc)
		self.estimate(ADA, 10, 20)
		result = self.seen_by(ADA)
		self.assertEqual(result["people"], [frappe.utils.get_fullname(ADA)])
		self.assertEqual(result["lines"][0]["estimates"][0]["hours_from"], 10)

	# --- what is compared --------------------------------------------------------------------------------------------

	def far_off(self, *hours):
		for user, (low, high) in zip(ESTIMATORS, hours, strict=False):
			self.estimate(user, low, high)
		return [cell["far_off"] for cell in self.seen_by(ADA)["lines"][0]["estimates"]]

	def test_far_off_is_more_than_twice_or_less_than_half(self):
		# the middle is 20 to 40; exactly half or twice of it is not far off
		self.assertEqual(self.far_off((20, 40), (20, 40), (40, 80), (10, 20)), [False, False, False, False])

	def test_far_off_beyond_these(self):
		self.assertEqual(self.far_off((20, 40), (20, 40), (40, 81), (10, 19)), [False, False, True, True])

	def test_nobody_is_far_off_below_three_people(self):
		self.assertEqual(self.far_off((1, 2), (100, 200)), [False, False])

	def test_another_configuration_or_an_earlier_state_is_not_mixed_in(self):
		other = configuration([self.stock])
		self.estimate(BOB, 5, 6, doc=other)
		self.estimate(ADA, 10, 20)
		self.assertEqual(self.people(), [frappe.utils.get_fullname(ADA)])
		self.doc.modules[0].target_level = 5
		self.doc.save(ignore_permissions=True)
		result = self.seen_by(ADA)
		self.assertEqual((result["people"], result["left_out"]), ([], True))

	def test_integrations_are_scaled_to_the_number_there_is_now(self):
		doc = configuration([self.hr], integrations=["A", "B"])
		self.estimate(ADA, 10, 20, doc=doc, line_type=INTEGRATIONS)
		doc.answers = doc.answers.replace('"A", "B"', '"A", "B", "C"')
		doc.save(ignore_permissions=True)
		[cell] = [line["estimates"][0] for line in self.seen_by(ADA, doc)["lines"] if line["title"] == INTEGRATIONS]
		self.assertEqual((cell["hours_from"], cell["hours_to"]), (15, 30))

	def test_a_skipped_line_is_empty(self):
		self.estimate(ADA, 10, 20)
		[cell] = [line["estimates"][0] for line in self.seen_by(ADA)["lines"] if line["title"] == PROJECT_MANAGEMENT]
		self.assertIsNone(cell)
