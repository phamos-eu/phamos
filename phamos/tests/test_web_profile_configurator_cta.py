# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Module and industry pages link to the configurator, only while guests may use it (phamos/phamos#931).

Run with
    bench --site <site> run-tests --app phamos --module phamos.tests.test_web_profile_configurator_cta
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.web_profile.sections import build_profile, clear_items, find_item

MODULE = "WP CTA Test Module"
INDUSTRY = "WP CTA Test Industry"
LABEL = "Put your implementation together (10 min.)"


class TestConfiguratorCta(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.local.lang = "en"
		frappe.db.savepoint("configurator_cta")
		if not frappe.db.exists("Implementation Module", MODULE):
			frappe.get_doc({"doctype": "Implementation Module", "module_name": MODULE}).insert(ignore_permissions=True)
		self.module = frappe.get_doc({"doctype": "Module Web Profile", "module": MODULE, "published": 1,
			"route": "cta-test-modul"}).insert(ignore_permissions=True)
		if not frappe.db.exists("Industry Type", INDUSTRY):
			frappe.get_doc({"doctype": "Industry Type", "industry": INDUSTRY}).insert(ignore_permissions=True)
		self.industry = frappe.get_doc({"doctype": "Industry Web Profile", "industry": INDUSTRY,
			"published": 1}).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.db.rollback(save_point="configurator_cta")  # also restores guests_enabled
		clear_items()

	def _cta(self, section, route, lang, guests):
		frappe.db.set_single_value("Configurator Settings", "guests_enabled", guests)
		clear_items()
		return build_profile(find_item(section, route, lang), lang)["cta"]

	def test_module_and_industry_pages_link_the_configurator_while_guests_are_on(self):
		for section, route in (("modules", self.module.route), ("industries", self.industry.route)):
			with self.subTest(section=section):
				self.assertEqual(self._cta(section, route, "de", 1)["url"], "/de/konfigurator")
				cta = self._cta(section, route, "en", 1)
				self.assertEqual(cta, {"label": LABEL, "url": "/en/configurator"})

	def test_no_link_while_guests_are_off(self):
		for section, route in (("modules", self.module.route), ("industries", self.industry.route)):
			for lang in ("de", "en"):
				with self.subTest(section=section, lang=lang):
					self.assertIsNone(self._cta(section, route, lang, 0))

	def test_other_sections_keep_their_own_link(self):
		department = frappe.get_all("Department Web Profile", filters={"published": 1}, pluck="route", limit=1)
		if not department:
			self.skipTest("no published department page on this site")
		self.assertEqual(self._cta("departments", department[0], "en", 1)["url"], "/jobs")
