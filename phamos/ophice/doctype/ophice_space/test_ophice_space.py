# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Spaces with owners on the Ophice map (phamos/phamos#2436)."""

import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice
from phamos.api import ophice_spaces as spaces

LEAD = "ophice-space-lead@example.com"
CO_LEAD = "ophice-space-colead@example.com"
NEW_LEAD = "ophice-space-newlead@example.com"
EDITOR = "ophice-space-editor@example.com"
PLAIN = "ophice-space-plain@example.com"
TEAM = "_Test Ophice Space Team"


def _make_user(email, roles=("Employee",)):
	"""A System User (it needs a desk role) with exactly these roles."""
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": email.split("@")[0],
				"user_type": "System User",
				"send_welcome_email": 0,
			}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	user.remove_roles(*[r.role for r in user.roles if r.role not in ("All", "Guest", "Desk User")])
	if roles:
		user.add_roles(*roles)
	return email


def _make_employee(user):
	existing = frappe.db.get_value("Employee", {"user_id": user}, "name")
	if existing:
		return existing
	return (
		frappe.get_doc(
			{
				"doctype": "Employee",
				"first_name": user.split("@")[0],
				"gender": frappe.db.get_value("Gender", {}, "name"),
				"date_of_birth": "1990-01-01",
				"date_of_joining": "2020-01-01",
				"company": frappe.db.get_value("Company", {}, "name"),
				"user_id": user,
				"create_user_permission": 0,
				"status": "Active",
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


class OphiceSpaceTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		# The site's own map must not get in the way; everything is rolled back.
		frappe.db.delete(ophice.AREA_DOCTYPE)
		frappe.db.delete(spaces.OWNER_DOCTYPE)
		frappe.db.delete(spaces.SPACE_DOCTYPE)
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 80, "rows": 50}))
		self.realtime = patch.object(ophice.frappe, "publish_realtime")
		self.realtime.start()

	def tearDown(self):
		self.realtime.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _space(self, title, x, y, width=10, height=8, space_type="Office", **kwargs):
		return spaces.save_space(title, space_type, x, y, width, height, **kwargs)

	def _team(self):
		lead, co_lead = _make_employee(_make_user(LEAD)), _make_employee(_make_user(CO_LEAD))
		if frappe.db.exists("Team", TEAM):
			frappe.delete_doc("Team", TEAM, force=True, ignore_permissions=True)
		return frappe.get_doc(
			{"doctype": "Team", "team_name": TEAM, "team_lead": lead, "co_team_lead": co_lead}
		).insert(ignore_permissions=True)

	def test_spaces_cannot_overlap(self):
		self._space("North", 0, 0, 10, 8)
		with self.assertRaisesRegex(frappe.ValidationError, "North"):
			self._space("Clash", 9, 7, 4, 4)
		# Touching edges is fine.
		self._space("East", 10, 0, 5, 8)
		with self.assertRaises(frappe.ValidationError):
			self._space("Off the map", 78, 0, 5, 5)

	def test_area_outside_its_space_is_refused(self):
		space = self._space("Room", 0, 0, 10, 8)
		self._space("Other", 20, 0, 10, 8)
		name = ophice.save_area("Inside", "https://meet.systemli.org/OphiceSpaceIn", 1, 1, 3, 3)
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, name, "space"), space)
		# Half in, half out, or on land without a space: refused.
		with self.assertRaisesRegex(frappe.ValidationError, "inside a space"):
			ophice.save_area("Across", "https://meet.systemli.org/OphiceSpaceAcross", 8, 1, 4, 2)
		with self.assertRaisesRegex(frappe.ValidationError, "inside a space"):
			ophice.save_area("Nowhere", "https://meet.systemli.org/OphiceSpaceNowhere", 12, 20, 2, 2)
		# In the Desk too.
		area = frappe.get_doc(ophice.AREA_DOCTYPE, name)
		area.x = 9
		with self.assertRaises(frappe.ValidationError):
			area.save(ignore_permissions=True)
		# A space cannot shrink away from its areas.
		with self.assertRaisesRegex(frappe.ValidationError, "Inside"):
			self._space("Room", 0, 0, 3, 3, name=space)

	def test_users_of_a_team(self):
		team = self._team()
		member = _make_user(PLAIN)
		team.append("team_members", {"employee": _make_employee(member)})
		team.save(ignore_permissions=True)
		self.assertEqual(spaces.users_of_team(team.name), {LEAD, CO_LEAD, member})
		for user in (LEAD, CO_LEAD, member):
			self.assertIn(team.name, spaces._teams_of(user))
		self.assertEqual(spaces.users_of_team(None), set())

	def test_team_space_owners_follow_the_team(self):
		team = self._team()
		name = self._space("Team land", 0, 0, 20, 15, space_type="Team", link_name=team.name)
		owners = lambda: [(r.user, r.source) for r in frappe.get_doc(spaces.SPACE_DOCTYPE, name).owners]
		self.assertEqual(owners(), [(LEAD, "Record"), (CO_LEAD, "Record")])
		# A Manual owner next to them stays when the team changes.
		self._space("Team land", 0, 0, 20, 15, space_type="Team", link_name=team.name, owners=json.dumps([_make_user(PLAIN)]), name=name)
		team.team_lead = _make_employee(_make_user(NEW_LEAD))
		team.save(ignore_permissions=True)
		self.assertEqual(owners(), [(NEW_LEAD, "Record"), (CO_LEAD, "Record"), (PLAIN, "Manual")])
		shown = next(s for s in ophice.get_space()["spaces"] if s["name"] == name)
		self.assertEqual([o["user"] for o in shown["owners"]], [NEW_LEAD, CO_LEAD, PLAIN])
		self.assertEqual(shown["no_owner"], 0)

	def test_space_without_owners_shows_no_owner(self):
		team = self._team()
		name = self._space("Team land", 0, 0, 20, 15, space_type="Team", link_name=team.name)
		team.team_lead = None
		team.co_team_lead = None
		team.save(ignore_permissions=True)
		shown = next(s for s in ophice.get_space()["spaces"] if s["name"] == name)
		self.assertEqual((shown["owners"], shown["no_owner"]), ([], 1))

	def test_only_map_editors_change_spaces(self):
		_make_user(PLAIN)
		frappe.set_user(PLAIN)
		with self.assertRaises(frappe.PermissionError):
			self._space("Mine", 0, 0)

	def test_default_sizes_from_settings(self):
		settings = frappe.get_single(spaces.SETTINGS_DOCTYPE)
		settings.team_width, settings.team_height = 22, 14
		settings.save(ignore_permissions=True)
		self.assertEqual(spaces.default_sizes()["Team"], [22, 14])
		team = self._team()
		name = spaces.save_space("Sized", "Team", 0, 0, link_name=team.name)
		self.assertEqual(frappe.db.get_value(spaces.SPACE_DOCTYPE, name, ["width", "height"]), (22, 14))
		settings.team_width = 0
		with self.assertRaises(frappe.ValidationError):
			settings.save(ignore_permissions=True)

	def test_patch_puts_every_area_into_phamos_office(self):
		from phamos.patches.v1_0 import ophice_phamos_office

		_make_user(EDITOR, ["Employee", ophice.MAP_EDITOR_ROLE])
		for i, title in enumerate(("One", "Two")):
			frappe.get_doc(
				{"doctype": ophice.AREA_DOCTYPE, "title": title, "kind": "Meeting", "x": i * 5, "y": 1, "width": 3, "height": 3}
			).db_insert()
		ophice_phamos_office.execute()
		office = frappe.get_doc(spaces.SPACE_DOCTYPE, {"space_name": spaces.OFFICE_NAME})
		self.assertEqual((office.space_type, office.x, office.y, office.width, office.height), ("Office", 0, 0, 80, 50))
		self.assertIn(EDITOR, [r.user for r in office.owners])
		self.assertEqual(set(frappe.get_all(ophice.AREA_DOCTYPE, pluck="space")), {office.name})
		# Run again: nothing changes.
		ophice_phamos_office.execute()
		self.assertEqual(frappe.db.count(spaces.SPACE_DOCTYPE), 1)

	def test_first_area_on_a_site_without_spaces_gets_the_office(self):
		name = ophice.save_area("First", "https://meet.systemli.org/OphiceSpaceFirst", 1, 1, 2, 2)
		office = frappe.db.get_value(spaces.SPACE_DOCTYPE, {"space_name": spaces.OFFICE_NAME}, "name")
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, name, "space"), office)

	def test_grid_cannot_shrink_under_a_space(self):
		self._space("Far", 60, 40, 10, 8)
		with self.assertRaisesRegex(frappe.ValidationError, "Far"):
			ophice.set_grid(50, 30)

	def test_desk_area_without_space_gets_the_one_it_lies_in(self):
		room = self._space("Room", 0, 0, 10, 8)
		area = frappe.get_doc(
			{"doctype": ophice.AREA_DOCTYPE, "title": "Desk", "kind": "Meeting", "x": 1, "y": 1, "width": 2, "height": 2}
		).insert(ignore_permissions=True)
		self.assertEqual(area.space, room)
		with self.assertRaisesRegex(frappe.ValidationError, "inside a space"):
			frappe.get_doc(
				{"doctype": ophice.AREA_DOCTYPE, "title": "Out", "kind": "Meeting", "x": 30, "y": 30, "width": 2, "height": 2}
			).insert(ignore_permissions=True)

	def test_disabled_owners_are_not_shown(self):
		name = self._space("Room", 0, 0, 10, 8, owners=json.dumps([_make_user(PLAIN), _make_user(EDITOR)]))
		frappe.db.set_value("User", PLAIN, "enabled", 0)
		shown = next(s for s in ophice.get_space()["spaces"] if s["name"] == name)
		self.assertEqual([o["user"] for o in shown["owners"]], [EDITOR])

	def test_a_broken_space_does_not_stop_the_team_from_saving(self):
		team = self._team()
		name = self._space("Team land", 0, 0, 20, 15, space_type="Team", link_name=team.name)
		# Land a Desk fix left off the map.
		frappe.db.set_value(spaces.SPACE_DOCTYPE, name, "x", 500)
		team.co_team_lead = None
		team.save(ignore_permissions=True)
		self.assertEqual([r.user for r in frappe.get_doc(spaces.SPACE_DOCTYPE, name).owners], [LEAD])
