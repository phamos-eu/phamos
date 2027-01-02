# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Ophice v2 (#2448): no people list; anyone is found by name with the person search."""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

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

	def test_someone_online_is_not_pushed_out_by_offline_matches(self):
		# Otto and Ute sort after Olga, Anna before: with room for one, the person online stays.
		_user("ophice-search-first@example.com", "Anna")
		self.assertEqual([p["user"] for p in ophice.search_people("searchl", limit=1)], [ONLINE])
		self.assertEqual(len(ophice.search_people("searchl", limit=2)), 2)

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

	def _places(self):
		# A meeting space inside a space (#2432); only the names and the land matter here.
		room = frappe._dict(title="Kitchen", kind="Meeting", shape="Rectangle", points=[], x=2, y=2, width=4, height=4)
		space = frappe._dict(space_name="Sales floor", x=0, y=0, width=20, height=20)
		return ([room], [space])

	def test_online_result_says_where_they_are(self):
		# #2432: where the chip stands, so a far person can be jumped to, and the place it is in.
		with patch.object(ophice, "_places", self._places):
			found = self.found("searchling")
			self.assertEqual((found[ONLINE]["x"], found[ONLINE]["y"]), (3, 3))
			self.assertEqual(found[ONLINE]["place"], "Kitchen")
			self.assertNotIn("x", found[OFFLINE])
			self.assertNotIn("place", found[OFFLINE])
			# Outside the meeting space: the space it stands in.
			frappe.cache.hset(
				ophice.PRESENCE_CACHE_KEY,
				ONLINE,
				{"user": ONLINE, "full_name": "Olga Searchling", "user_image": "", "x": 12, "y": 12, "ts": ophice.time.time()},
			)
			self.assertEqual(self.found("searchling")[ONLINE]["place"], "Sales floor")

	def test_hidden_details_hide_the_place_but_not_the_chip(self):
		frappe.defaults.set_user_default(ophice.HIDE_KEY, "1", ONLINE)
		with patch.object(ophice, "_places", self._places):
			person = self.found("searchling")[ONLINE]
		# The chip is on the map for anyone near it; where they are is a detail.
		self.assertEqual((person["x"], person["y"]), (3, 3))
		self.assertNotIn("place", person)
