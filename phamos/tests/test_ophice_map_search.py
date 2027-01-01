# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Ophice: one search for everything on the map, people, spaces, areas, flags and meeting points."""

from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice, ophice_search, ophice_spaces
from phamos.api import ophice_access as access
from phamos.tests.test_ophice_person_search import ONLINE, WEBSITE, _user

ME = "ophice-search-me@example.com"

SPACE = {
	"name": "s1", "space_name": "Zebra Büro", "space_type": "Team", "link_doctype": "", "link_name": "",
	"x": 60, "y": 50, "width": 12, "height": 8, "owners": [{"user": ONLINE, "full_name": "Olga Searchling"}],
}
AREAS = [
	{"name": "a1", "title": "Zebra Kitchen", "kind": "Meeting", "space": "s1", "closed": 0, "color_hue": 10,
		"shape": "Ellipse", "x": 61, "y": 51, "width": 4, "height": 3},
	{"name": "a2", "title": "Quiet zebra room", "kind": "Cockpit", "space": "s1", "closed": 1, "enter_label": "Employees only",
		"color_hue": 20, "shape": "", "x": 66, "y": 51, "width": 4, "height": 3},
]
FLAG = {"user": ONLINE, "full_name": "Olga Searchling", "x": 5, "y": 6, "color": "teal", "pattern": "dots"}
PIN = {"by": ONLINE, "by_name": "Olga Searchling", "x": 8, "y": 9, "users": [ONLINE, ME], "until": 0}


class OphiceMapSearchTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		_user(ONLINE, "Olga")
		_user(ME, "Mia")
		_user(WEBSITE, "Wanda", user_type="Website User")
		self.chip = {"user": ONLINE, "full_name": "Olga Searchling", "user_image": "", "x": 3, "y": 3, "ts": ophice.time.time()}
		self.closed = []
		# Without the fog of war, whatever the site's setting (its own tests: test_ophice_fog).
		frappe.db.set_single_value("Ophice Settings", "fog", 0)
		# The map itself is made up: the dev site's own spaces and areas are left alone.
		for target, name, value in (
			(ophice_spaces, "public_spaces", lambda: [dict(SPACE)]),
			(ophice, "_public_areas", lambda user=None: [frappe._dict(a) for a in AREAS]),
			(ophice, "_flags", lambda: [dict(FLAG)]),
			(ophice, "_my_pins", lambda user: [p for p in [PIN] if user in p["users"]]),
			(ophice, "_online", lambda exclude=None: [dict(self.chip)]),
			(access, "space_names", lambda: {"s1": "Zebra Büro"}),
			(access, "closed_areas", lambda: self.closed),
		):
			patcher = patch.object(target, name, value)
			patcher.start()
			self.addCleanup(patcher.stop)
		frappe.set_user(ME)

	def tearDown(self):
		frappe.set_user("Administrator")

	def found(self, query):
		return [(r["type"], r["title"]) for r in ophice_search.search_map(query)]

	def test_finds_spaces_and_areas_best_match_first(self):
		self.assertEqual(
			self.found("zebra"),
			[("space", "Zebra Büro"), ("area", "Zebra Kitchen"), ("area", "Quiet zebra room")],
		)

	def test_a_place_says_where_and_what_it_is(self):
		space, kitchen, room = ophice_search.search_map("zebra")
		self.assertEqual((space["x"], space["y"], space["width"], space["height"]), (60, 50, 12, 8))
		self.assertIn("Olga Searchling", space["detail"])
		self.assertEqual(kitchen["shape"], "Ellipse")
		self.assertIn("Zebra Büro", kitchen["detail"])
		self.assertTrue(room["closed"])
		self.assertIn("Employees only", room["detail"])

	def test_a_name_finds_the_person_and_what_is_theirs(self):
		self.assertEqual([kind for kind, _title in self.found("searchling")][-3:], ["space", "flag", "pin"])
		self.assertIn(("person", "Olga Searchling"), self.found("olga"))

	def test_case_accents_and_word_order_do_not_matter(self):
		self.assertEqual(self.found("BURO zebra"), [("space", "Zebra Büro")])
		self.assertEqual(self.found("zebra nowhere"), [])
		# What it is counts too.
		self.assertEqual(self.found("meeting zebra"), [("area", "Zebra Kitchen")])

	def test_what_a_closed_area_is_for_is_not_told(self):
		# Only areas: the site may have people with that name.
		self.assertNotIn("area", [kind for kind, _title in self.found("cockpit")])
		room = next(r for r in ophice_search.search_map("quiet") if r["type"] == "area")
		self.assertEqual((room["title"], room["kind"]), ("Quiet zebra room", ""))
		self.assertNotIn("Cockpit", room["detail"])
		# Once I may enter, the same area is found by what it is for.
		opened = frappe._dict(AREAS[1], closed=0, cockpit_title="Sales Cockpit")
		with patch.object(ophice, "_public_areas", lambda user=None: [opened]):
			self.assertEqual(self.found("sales cockpit"), [("area", "Quiet zebra room")])

	def test_a_meeting_point_is_found_only_by_its_people(self):
		self.assertIn("pin", [kind for kind, _title in self.found("meeting point")])
		frappe.set_user("Administrator")
		self.assertNotIn("pin", [kind for kind, _title in self.found("meeting point")])

	def test_guests_on_the_map_are_found(self):
		self.chip.update(user="guest:1", full_name="Gina Visitor", guest=True)
		self.assertEqual(self.found("gina"), [("guest", "Gina Visitor")])

	def test_who_is_in_a_closed_area_is_not_told(self):
		with patch.object(access, "sees_spot", lambda *args: False):
			person = next(r for r in ophice_search.search_map("olga") if r["type"] == "person")
			self.assertEqual(person["presence"], "online")
			self.assertFalse({"x", "y", "place"} & set(person))
			self.chip.update(user="guest:1", full_name="Gina Visitor", guest=True)
			self.assertEqual(self.found("gina"), [])

	def test_short_queries_and_website_users(self):
		self.assertEqual(ophice_search.search_map("z"), [])
		frappe.set_user(WEBSITE)
		with self.assertRaises(frappe.PermissionError):
			ophice_search.search_map("zebra")
