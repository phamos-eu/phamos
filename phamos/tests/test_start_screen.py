# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Every cockpit the user may open has its tile on Frappe 16's start screen, which shows one per app (#2597)."""

from unittest.mock import patch

import frappe

from phamos.setup import start_screen
from phamos.tests.compat import FrappeTestCase
from phamos.tests.test_personal_checkin import _ensure_user

USER = "start-screen@phamos.test"


class TestStartScreen(FrappeTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")

	def app_data(self):
		try:
			from frappe.desk.doctype.dock.dock import get_app_entry_set  # noqa: F401
		except ImportError:
			self.skipTest("Frappe 15 shows every tile by itself")
		from frappe.boot import get_app_data

		bootinfo = frappe._dict(app_data=get_app_data())
		start_screen.boot_session(bootinfo)
		return bootinfo.app_data

	def routes(self):
		own = {tile["route"] for tile in frappe.get_hooks("add_to_apps_screen", app_name="phamos")}
		return [app["app_route"] for app in self.app_data() if app["on_apps_screen"] and app["app_route"] in own]

	def test_each_permitted_tile_shows_once(self):
		routes = self.routes()
		self.assertEqual(routes, [tile["route"] for tile in start_screen.permitted_tiles()])
		self.assertEqual(len(routes), len(set(routes)))
		self.assertIn("/personal-cockpit", routes)

	def test_a_user_without_rights_gets_no_cockpit_tile(self):
		_ensure_user(USER)
		frappe.set_user(USER)
		routes = self.routes()
		self.assertEqual(routes, [tile["route"] for tile in start_screen.permitted_tiles()])
		self.assertNotIn("/general-management-cockpit", routes)

	def test_the_modules_stay_reachable_when_ophice_is_not_the_start_page(self):
		with patch("phamos.api.ophice.check_start_tile_permission", return_value=False):
			[app] = [app for app in self.app_data() if app["app_name"] == "phamos"]
		self.assertFalse(app["on_apps_screen"])
		self.assertIn("Phamos", [entry["link_to"] for entry in app["dock"]])

	def test_a_broken_check_hides_only_its_tile(self):
		names = {tile["name"] for tile in start_screen.permitted_tiles()}
		with patch("phamos.api.scan.check_app_permission", side_effect=ValueError):
			self.assertEqual(names - {tile["name"] for tile in start_screen.permitted_tiles()}, {"scan"})

	def test_frappe_15_is_left_alone(self):
		bootinfo = frappe._dict(app_data=[{"app_name": "phamos", "app_route": "/ophice"}])
		start_screen.boot_session(bootinfo)
		self.assertEqual(bootinfo.app_data, [{"app_name": "phamos", "app_route": "/ophice"}])
		start_screen.boot_session(frappe._dict())
