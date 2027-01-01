# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Building in your own space (phamos/phamos#2437): claim, draw, move, the map grows."""

import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice
from phamos.api import ophice_spaces as spaces
from phamos.ophice.doctype.ophice_space.test_ophice_space import _make_employee, _make_user

MEMBER = "ophice-build-member@example.com"
OUTSIDER = "ophice-build-outsider@example.com"
LEAD = "ophice-build-lead@example.com"
TEAM = "_Test Ophice Build Team"
URL = "https://meet.systemli.org/OphiceBuild"


class OphiceSpaceBuildingTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.delete(ophice.AREA_DOCTYPE)
		frappe.db.delete(spaces.OWNER_DOCTYPE)
		frappe.db.delete(spaces.SPACE_DOCTYPE)
		self._grid(60, 40)
		self.realtime = patch.object(ophice.frappe, "publish_realtime")
		self.realtime.start()
		member = _make_employee(_make_user(MEMBER))
		lead = _make_employee(_make_user(LEAD))
		_make_user(OUTSIDER)
		if frappe.db.exists("Team", TEAM):
			frappe.delete_doc("Team", TEAM, force=True, ignore_permissions=True)
		frappe.get_doc(
			{"doctype": "Team", "team_name": TEAM, "team_lead": lead, "team_members": [{"employee": member}]}
		).insert(ignore_permissions=True)
		self.office = spaces.save_space("Office", "Office", 0, 0, 30, 20)
		self.team_space = spaces.save_space("Team land", "Team", 30, 0, 20, 15, link_name=TEAM)

	def tearDown(self):
		self.realtime.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _grid(self, cols, rows):
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": cols, "rows": rows}))

	def test_claim_one_personal_space_without_the_map_editor_role(self):
		frappe.set_user(OUTSIDER)
		spot = spaces.suggest_personal_space()
		name = spaces.claim_space(spot["x"], spot["y"])
		space = frappe.get_doc(spaces.SPACE_DOCTYPE, name)
		self.assertEqual((space.space_type, [(r.user, r.source) for r in space.owners]), ("Personal", [(OUTSIDER, "Manual")]))
		self.assertEqual((space.width, space.height), tuple(spaces.default_sizes()["Personal"]))
		self.assertFalse(ophice.get_space()["can_claim_space"])
		with self.assertRaises(frappe.ValidationError):
			spaces.suggest_personal_space()
		with self.assertRaises(frappe.ValidationError):
			spaces.claim_space(0, 30)

	def test_suggested_spot_is_free_and_next_to_the_team_space(self):
		frappe.set_user(MEMBER)
		spot = spaces.suggest_personal_space()
		team = frappe.get_doc(spaces.SPACE_DOCTYPE, self.team_space)
		self.assertEqual(spaces._gap(spot, team), 0)
		self.assertFalse(any(spaces.overlap(spot, s) for s in spaces._space_rows()))
		self.assertEqual((spot["cols"], spot["rows"]), (60, 40))

	def test_team_member_builds_inside_the_team_space_only(self):
		frappe.set_user(MEMBER)
		name = ophice.save_area("Standup", URL + "1", 31, 1, 3, 3)
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, name, "space"), self.team_space)
		self.assertIn(self.team_space, ophice.get_space()["buildable_spaces"])
		with self.assertRaises(frappe.PermissionError):
			ophice.save_area("In the office", URL + "2", 1, 1, 3, 3)
		# No Raven channel, and not the single kinds: they stay with map editors.
		with self.assertRaises(frappe.PermissionError):
			ophice.save_area("Chat", "", 35, 10, 2, 2, raven_channel="general")
		with self.assertRaises(frappe.PermissionError):
			ophice.save_area("Entrance", "", 35, 5, 2, 2, kind="Start")
		frappe.set_user(OUTSIDER)
		with self.assertRaises(frappe.PermissionError):
			ophice.save_area("Intruder", URL + "3", 40, 1, 3, 3)
		with self.assertRaises(frappe.PermissionError):
			ophice.delete_area(name)
		# The member who built it may remove it.
		frappe.set_user(MEMBER)
		ophice.delete_area(name)
		self.assertFalse(frappe.db.exists(ophice.AREA_DOCTYPE, name))

	def test_moving_onto_another_space_is_refused_and_areas_move_along(self):
		area = ophice.save_area("Standup", URL + "4", 31, 1, 3, 3)
		frappe.set_user(LEAD)  # owner of the team space
		with self.assertRaises(frappe.ValidationError):
			spaces.move_space(self.team_space, 20, 0)
		spaces.move_space(self.team_space, 35, 20)
		self.assertEqual(frappe.db.get_value(spaces.SPACE_DOCTYPE, self.team_space, ["x", "y"]), (35, 20))
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, area, ["x", "y"]), (36, 21))
		frappe.set_user(MEMBER)  # builds there, but does not own it
		with self.assertRaises(frappe.PermissionError):
			spaces.move_space(self.team_space, 36, 20)

	def test_the_grid_grows_when_no_free_land_fits(self):
		# Fill the free land: nothing of 10 × 8 is left near the team space.
		spaces.save_space("Rest", "Office", 50, 0, 10, 40)
		spaces.save_space("Below", "Office", 0, 20, 50, 20)
		frappe.set_user(MEMBER)
		spot = spaces.suggest_personal_space()
		self.assertEqual((spot["x"], spot["cols"]), (60, 70))
		spaces.claim_space(spot["x"], spot["y"])
		self.assertEqual(ophice._grid(), (70, 40))

	def test_builder_cannot_turn_a_special_area_into_a_meeting_area(self):
		start = ophice.save_area("Entrance", "", 31, 1, 2, 2, kind="Start")
		frappe.set_user(MEMBER)
		with self.assertRaises(frappe.PermissionError):
			ophice.save_area("Mine now", URL + "5", 31, 1, 2, 2, name=start, kind="Meeting")
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, start, "kind"), "Start")

	def test_builder_cannot_clear_a_channel_either(self):
		area = ophice.save_area("Standup", URL + "6", 31, 1, 3, 3)
		frappe.set_user(MEMBER)
		with self.assertRaises(frappe.PermissionError):
			ophice.save_area("Standup", URL + "6", 31, 1, 3, 3, name=area, raven_channel="")
		# Without the field the change goes through.
		ophice.save_area("Standup renamed", URL + "6", 31, 1, 3, 3, name=area)
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, area, "title"), "Standup renamed")

	def test_claim_only_the_suggested_spot(self):
		frappe.set_user(OUTSIDER)
		spot = spaces.suggest_personal_space()
		# Free land elsewhere, and a far corner that would grow everyone's map.
		for x, y in ((0, 30), (100, 70)):
			with self.assertRaises(frappe.ValidationError):
				spaces.claim_space(x, y)
		self.assertEqual(ophice._grid(), (60, 40))
		self.assertFalse(spaces.personal_space_of(OUTSIDER))
		spaces.claim_space(spot["x"], spot["y"])
		self.assertTrue(spaces.personal_space_of(OUTSIDER))

	def test_only_its_owner_builds_in_a_personal_space(self):
		frappe.set_user(OUTSIDER)
		spot = spaces.suggest_personal_space()
		mine = spaces.claim_space(spot["x"], spot["y"])
		area = ophice.save_area("Focus", URL + "7", spot["x"] + 1, spot["y"] + 1, 2, 2)
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, area, "space"), mine)
		frappe.set_user(MEMBER)
		with self.assertRaises(frappe.PermissionError):
			ophice.delete_area(area)
		with self.assertRaises(frappe.PermissionError):
			ophice.save_area("Taken", URL + "7", spot["x"] + 1, spot["y"] + 1, 2, 2, name=area)

	def test_polygon_area_moves_with_its_corners(self):
		corners = [[31, 1], [35, 1], [33, 4]]
		area = ophice.save_area("Corner", URL + "8", shape="Polygon", points=json.dumps(corners))
		spaces.move_space(self.team_space, 35, 20)
		moved = json.loads(frappe.db.get_value(ophice.AREA_DOCTYPE, area, "points"))
		self.assertEqual(moved, [[p[0] + 5, p[1] + 20] for p in corners])
