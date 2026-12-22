# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Ophice v2 (#2448): no people list; anyone is found by name with the person search."""

import frappe
from frappe.tests.utils import FrappeTestCase

from phamos.api import ophice

ONLINE = "ophice-search-online@example.com"
OFFLINE = "ophice-search-offline@example.com"
DISABLED = "ophice-search-disabled@example.com"
WEBSITE = "ophice-search-web@example.com"
UNDERSCORE = "ophice-search-underscore@example.com"


def _user(email, first_name, user_type="System User", enabled=1):
	"""A test user of that type. Set after the insert: a new User without roles is saved as a Website User."""
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": first_name,
				"last_name": "Searchling",
				"user_type": user_type,
				"enabled": enabled,
				"send_welcome_email": 0,
				}
		).insert(ignore_permissions=True)
	frappe.db.set_value("User", email, {"user_type": user_type, "enabled": enabled})


class OphicePersonSearchTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		_user(ONLINE, "Olga")
		_user(OFFLINE, "Otto")
		_user(DISABLED, "Dora", enabled=0)
		_user(WEBSITE, "Wanda", user_type="Website User")
		_user(UNDERSCORE, "Ute_Mai")
		# Only this test's entry in the presence cache: the dev site's own chips stay.
		frappe.cache.hset(
			ophice.PRESENCE_CACHE_KEY,
			ONLINE,
			{"user": ONLINE, "full_name": "Olga Searchling", "user_image": "", "x": 3, "y": 3, "ts": ophice.time.time()},
		)
		frappe.db.delete("DefaultValue", {"parent": ONLINE, "defkey": ("in", [ophice.STATUS_KEY, ophice.HIDE_KEY])})

	def tearDown(self):
		frappe.cache.hdel(ophice.PRESENCE_CACHE_KEY, ONLINE)
		frappe.set_user("Administrator")

	def found(self, query):
		return {p["user"]: p for p in ophice.search_people(query)}

	def test_finds_online_and_offline_users_by_part_of_the_name(self):
		found = self.found("searchl")
		self.assertIn(ONLINE, found)
		self.assertIn(OFFLINE, found)
		# Online first.
		users = [p["user"] for p in ophice.search_people("searchl")]
		self.assertLess(users.index(ONLINE), users.index(OFFLINE))

	def test_leaves_out_disabled_and_website_users(self):
		found = self.found("searchling")
		self.assertNotIn(DISABLED, found)
		self.assertNotIn(WEBSITE, found)

	def test_online_carries_status_offline_says_offline(self):
		frappe.defaults.set_user_default(ophice.STATUS_KEY, frappe.as_json({"kind": "brb", "note": "Coffee"}), ONLINE)
		found = self.found("searchling")
		self.assertEqual(found[ONLINE]["presence"], "online")
		self.assertEqual((found[ONLINE]["status"] or {}).get("kind"), "brb")
		self.assertEqual(found[OFFLINE]["presence"], "offline")
		self.assertIsNone(found[OFFLINE]["status"])

	def test_hidden_details_hide_the_status(self):
		frappe.defaults.set_user_default(ophice.STATUS_KEY, frappe.as_json({"kind": "brb"}), ONLINE)
		frappe.defaults.set_user_default(ophice.HIDE_KEY, "1", ONLINE)
		found = self.found("searchling")
		self.assertEqual(found[ONLINE]["presence"], "online")
		self.assertIsNone(found[ONLINE]["status"])

	def test_short_queries_find_nobody_and_wildcards_are_literal(self):
		self.assertEqual(ophice.search_people("s"), [])
		# As wildcards, "t_o" would match "Otto" and "%%" everyone.
		self.assertNotIn(OFFLINE, self.found("t_o"))
		self.assertNotIn(ONLINE, self.found("%%"))
		# A literal underscore in a name is found.
		self.assertIn(UNDERSCORE, self.found("e_Ma"))

	def test_leaves_out_myself_and_refuses_website_users(self):
		frappe.set_user(OFFLINE)
		self.assertNotIn(OFFLINE, self.found("searchling"))
		frappe.set_user(WEBSITE)
		with self.assertRaises(frappe.PermissionError):
			ophice.search_people("searchling")
