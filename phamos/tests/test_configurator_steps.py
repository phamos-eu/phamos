"""The configurator's step log (phamos/phamos#2543).

bench --site <site> run-tests --app phamos --module phamos.tests.test_configurator_steps
"""

import json

import frappe
from phamos.tests.compat import FrappeTestCase, rate_limit_key
from frappe.utils import add_days, get_datetime, nowdate, set_request

from phamos.configurator import steps
from phamos.tests.test_configurator_web import CUSTOMER, SALES, _user

CMD = "phamos.configurator.steps.log_step"
IP = "203.0.113.47"
CODE = "0123456789abcdef0123456789abcdef"
SETTINGS_FIELDS = ("guests_enabled", "step_log_enabled")


class TestConfiguratorSteps(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.settings = {f: frappe.db.get_single_value("Configurator Settings", f) for f in SETTINGS_FIELDS}
		frappe.db.savepoint("configurator_steps")
		frappe.db.delete(steps.DOCTYPE)
		self._set(guests_enabled=1, step_log_enabled=1)
		frappe.set_user("Guest")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.local.request = None
		frappe.db.rollback(save_point="configurator_steps")
		frappe.db.set_single_value("Configurator Settings", self.settings)

	def _set(self, **values):
		frappe.db.set_single_value("Configurator Settings", values)

	def _log(self, **values):
		steps.log_step(**{"session_code": CODE, "stage": "B", "outcome": "Continued", "seconds": 42,
			"language": "de", **values})

	def _rows(self):
		return frappe.db.sql("select * from `tabConfigurator Step`", as_dict=True)

	def test_a_visitor_leaves_one_row(self):
		self._log()
		(row,) = self._rows()
		self.assertEqual((row.session_code, row.stage, row.outcome, row.seconds, row.language, row.staff),
			(CODE, "Modules", "Continued", 42, "de", 0))

	def test_the_row_names_nobody_and_no_time_of_day(self):
		set_request(method="POST", path=f"/api/method/{CMD}")
		frappe.local.request_ip = IP
		user = _user(SALES, ["Sales User"])
		frappe.set_user(user)
		self._log()
		(row,) = self._rows()
		self.assertEqual(row.staff, 1, "a logged-in person is marked")
		stored = json.dumps(row, default=str)
		for secret in (user, IP):
			self.assertNotIn(secret, stored)
		self.assertEqual((row.owner, row.modified_by), ("Guest", "Guest"))
		midnight = get_datetime(nowdate())
		self.assertEqual((row.creation, row.modified, str(row.day)), (midnight, midnight, nowdate()))
		self.assertRegex(row.name, r"^[0-9a-f]{16}$", "not Frappe's hash name, which starts with the time")
		self.assertFalse(frappe.db.exists("Version", {"ref_doctype": steps.DOCTYPE, "docname": row.name}))

	def test_nothing_while_the_log_is_off(self):
		self._set(step_log_enabled=0)
		self._log()
		self.assertEqual(self._rows(), [])

	def test_nothing_from_people_without_access(self):
		self._set(guests_enabled=0)
		self._log()
		frappe.set_user(_user(CUSTOMER, ["Customer"]))
		self._log()
		self.assertEqual(self._rows(), [])
		frappe.set_user(_user(SALES, ["Sales User"]))
		self._log()
		self.assertEqual(len(self._rows()), 1)

	def test_values_the_page_would_not_send_are_dropped(self):
		for values in ({"session_code": "erika@example.com"}, {"session_code": CODE + "0"}, {"session_code": None},
			{"session_code": [CODE]}, {"stage": "G"}, {"stage": ["B"]}, {"outcome": "<img>"}, {"outcome": ["Sent"]}):
			self._log(**values)
		self.assertEqual(self._rows(), [])
		self._log(seconds=-5, language="<b>")
		self._log(seconds=10**9)
		self._log(seconds="abc")
		self.assertEqual(sorted((r.seconds, r.language) for r in self._rows()), [(0, "de"), (0, "en"), (3600, "de")])

	def test_rate_limit(self):
		set_request(method="POST", path=f"/api/method/{CMD}")
		frappe.local.request_ip = IP
		key = rate_limit_key(CMD, IP, 3600)
		frappe.form_dict.cmd = CMD
		try:
			frappe.cache.setex(key, 60, 120)  # the hour's 120 requests are used up
			self.assertRaises(frappe.RateLimitExceededError, self._log)
		finally:
			frappe.cache.delete(key)
		self.assertEqual(self._rows(), [])

	def test_old_rows_are_cleared_by_log_settings(self):
		self._log()
		self._log(session_code="f" * 32)
		frappe.db.set_value(steps.DOCTYPE, {"session_code": CODE}, "creation", add_days(nowdate(), -31),
			update_modified=False)
		from frappe.core.doctype.log_settings.log_settings import _supports_log_clearing
		from frappe.model.base_document import get_controller

		self.assertTrue(_supports_log_clearing(steps.DOCTYPE))
		self.assertIn(steps.DOCTYPE, frappe.get_hooks("default_log_clearing_doctypes"))
		get_controller(steps.DOCTYPE).clear_old_logs(days=30)
		self.assertEqual([r.session_code for r in self._rows()], ["f" * 32])

	def test_only_sales_reads_and_nobody_writes(self):
		for role, reads in (("Sales User", True), ("Customer", False)):
			user = _user(SALES if reads else CUSTOMER, [role])
			self.assertEqual(frappe.has_permission(steps.DOCTYPE, "read", user=user), reads)
			for action in ("create", "write"):
				self.assertFalse(frappe.has_permission(steps.DOCTYPE, action, user=user))
		self.assertFalse(frappe.has_permission(steps.DOCTYPE, "read", user="Guest"))

	def test_stages_and_outcomes_match_page_and_doctype(self):
		"""The page's stage ids, the names here and the Select options must not drift apart."""
		import re

		source = open(frappe.get_app_path("phamos", "..", "spa_shared", "configurator", "screens.js")).read()
		block = source[source.index("export function buildStages"):source.index("export function buildScreens")]
		block = re.sub(r"\s+", " ", block)
		self.assertEqual(dict(re.findall(r'id: "(\w)", title: __\("([^"]+)"\)', block)), steps.STAGES)
		meta = frappe.get_meta(steps.DOCTYPE)
		self.assertEqual(meta.get_field("stage").options.split("\n"), list(steps.STAGES.values()))
		self.assertEqual(meta.get_field("outcome").options.split("\n"), list(steps.OUTCOMES))
