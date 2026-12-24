# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""How phamos uses the bookstack app; the website pages are in test_web_docs. Run with
bench --site <site> run-tests --module phamos.tests.test_bookstack_app
"""

from unittest.mock import patch

import frappe
from bookstack.utils import notify_content_changed
from frappe.tests.utils import FrappeTestCase

from phamos.web_profile import bookstack as phamos_bookstack
from phamos.web_profile import docs


INSTANCE = "Phamos Bookstack Test"


class TestBookstackApp(FrappeTestCase):
	def setUp(self):
		frappe.db.savepoint("phamos_bookstack")
		self.addCleanup(lambda: frappe.db.rollback(save_point="phamos_bookstack"))
		phamos_bookstack.after_migrate()
		frappe.get_doc(
			{
				"doctype": "Bookstack Configuration",
				"title": INSTANCE,
				"instance_url": "https://wiki.example.test",
				"token_id": "x",
				"token_secret": "x",
				"sync_users": 1,
			}
		).insert(ignore_permissions=True)

	def test_every_sync_clears_the_documentation_cache(self):
		frappe.cache.hset(docs.CACHE_KEY, "books", [])
		notify_content_changed(INSTANCE)
		frappe.db.after_commit.run()  # what a commit does; the tests never commit
		self.assertIsNone(frappe.cache.hget(docs.CACHE_KEY, "books"))

	def test_users_are_linked_to_their_employee(self):
		user = "phamos-bookstack@example.com"
		if not frappe.db.exists("User", user):
			frappe.get_doc(
				{"doctype": "User", "email": user, "first_name": "Test", "send_welcome_email": 0}
			).insert(ignore_permissions=True)
		employee = frappe.get_doc(
			{"doctype": "Employee", "first_name": "Test", "user_id": user, "status": "Active"}
		)
		employee.insert(ignore_permissions=True, ignore_mandatory=True)
		for bookstack_id, linked in ((1, user), (2, None)):
			frappe.get_doc(
				{
					"doctype": "Bookstack User",
					"instance": INSTANCE,
					"bookstack_id": bookstack_id,
					"full_name": "Test",
					"user": linked,
				}
			).insert(ignore_permissions=True)

		notify_content_changed(INSTANCE)
		rows = frappe.get_all(
			"Bookstack User",
			filters={"instance": INSTANCE},
			fields=["bookstack_id", "employee"],
			as_list=True,
		)
		self.assertEqual(dict(rows), {1: employee.name, 2: None})

	def test_migration_stops_without_the_app(self):
		phamos_bookstack.before_migrate()
		with patch.object(frappe, "get_installed_apps", return_value=["frappe", "erpnext", "phamos"]):
			self.assertRaises(frappe.ValidationError, phamos_bookstack.before_migrate)

	def test_one_tile(self):
		tiles = [
			t
			for app in ("phamos", "bookstack")
			for t in frappe.get_hooks("add_to_apps_screen", app_name=app)
			if t["name"] == "bookstack"
		]
		self.assertEqual([t["route"] for t in tiles], ["/app/bookstack"])
