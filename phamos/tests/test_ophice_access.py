# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Who may enter an area of the Ophice map (phamos/phamos#2442, #2418 A)."""

import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice
from phamos.api import ophice_access as access
from phamos.api import ophice_guest as guests
from phamos.api import ophice_spaces as spaces
from phamos.ophice.doctype.ophice_space.test_ophice_space import _make_user

OWNER = "ophice-access-owner@example.com"
PLAIN = "ophice-access-plain@example.com"
ACCOUNTANT = "ophice-access-accountant@example.com"
EDITOR = "ophice-access-editor@example.com"
CUSTOMER = "ophice-access-customer@example.com"
GUEST = "guest:ophiceaccesstest"
ROLE = "Accounts User"


def _make_customer(email):
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": "Customer", "user_type": "Website User", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	return email


class OphiceAccessTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.delete(ophice.AREA_DOCTYPE)
		frappe.db.delete(spaces.OWNER_DOCTYPE)
		frappe.db.delete(spaces.SPACE_DOCTYPE)
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 40, "rows": 25}))
		frappe.cache.delete_value(ophice.PRESENCE_CACHE_KEY)
		frappe.cache.delete_value(ophice.VIEW_CACHE_KEY)
		_make_user(OWNER)
		_make_user(PLAIN)
		_make_user(ACCOUNTANT, roles=("Employee", ROLE))
		_make_user(EDITOR, roles=("Employee", ophice.MAP_EDITOR_ROLE))
		_make_customer(CUSTOMER)
		self.space = spaces.save_space("Vault Team", "Office", 0, 0, 40, 25, owners=json.dumps([OWNER]))
		self.vault = self._area("Vault", access.SPACE_PEOPLE)
		access.clear_cache()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.cache.delete_value(ophice.PRESENCE_CACHE_KEY)
		frappe.cache.delete_value(ophice.VIEW_CACHE_KEY)
		access.clear_cache()
		frappe.db.rollback()

	def _area(self, title, who, kind="Meeting", x=10, y=10, roles=(), **values):
		doc = frappe.get_doc(
			{
				"doctype": ophice.AREA_DOCTYPE,
				"title": title,
				"kind": kind,
				"x": x,
				"y": y,
				"width": 6,
				"height": 4,
				"meeting_url": f"https://meet.systemli.org/{title}Room",
				"jitsi_domain": "meet.systemli.org",
				"jitsi_room": f"{title}Room",
				"who_may_enter": who,
				"enter_roles": [{"role": r} for r in roles],
				**values,
			}
		).insert(ignore_permissions=True)
		access.clear_cache()
		return doc.name

	def _row(self, name):
		return next(a for a in ophice._areas() if a.name == name)

	def _stand(self, user, x, y):
		frappe.cache.hset(
			ophice.PRESENCE_CACHE_KEY, user, {"user": user, "full_name": user, "user_image": "", "x": x, "y": y, "ts": ophice.time.time()}
		)

	def test_may_enter_for_each_audience_and_setting(self):
		self._area("Roles", access.ROLES, x=20, roles=(ROLE,))
		self._area("Staff", access.EMPLOYEES, x=30)
		self._area("Open", access.EVERYONE, y=16)
		expected = {
			# who may enter: (owner, plain employee, accountant, customer, guest)
			"Open": (True, True, True, True, True),
			"Staff": (True, True, True, False, False),
			"Vault": (True, False, False, False, False),
			"Roles": (False, False, True, False, False),
		}
		for area in ophice._areas():
			got = tuple(access.may_enter(area, u) for u in (OWNER, PLAIN, ACCOUNTANT, CUSTOMER, GUEST))
			self.assertEqual(got, expected[area.title], area.title)
		self.assertEqual(
			(access.audience(PLAIN), access.audience(CUSTOMER), access.audience(GUEST)), ("Employee", "Customer", "Guest")
		)

	def test_a_new_area_is_open_to_everyone(self):
		with patch.object(ophice, "_parse_meeting_url", return_value=("meet.systemli.org", "Fresh")):
			name = ophice.save_area(title="Fresh", x=20, y=2, width=4, height=4, kind="Meeting", meeting_url="x")
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, name, "who_may_enter"), access.EVERYONE)

	def test_the_release_patch_keeps_todays_access(self):
		from phamos.patches.v1_0 import ophice_who_may_enter

		guest = self._area("Lobby", access.EVERYONE, kind="Guest", x=20)
		customer = self._area("Client", access.EVERYONE, kind="Customer meeting", x=30)
		start = self._area("Door", access.EVERYONE, kind="Start", y=16, meeting_url="", jitsi_domain="", jitsi_room="")
		ophice_who_may_enter.execute()
		got = {n: frappe.db.get_value(ophice.AREA_DOCTYPE, n, "who_may_enter") for n in (guest, customer, start, self.vault)}
		self.assertEqual(
			got,
			{guest: access.EVERYONE, customer: access.EMPLOYEES, start: access.EMPLOYEES, self.vault: access.EMPLOYEES},
		)

	def test_a_move_into_a_closed_area_stops_at_its_edge(self):
		frappe.set_user(PLAIN)
		ophice.heartbeat(8, 11)
		self.assertEqual(ophice.move(12, 11), {"user": PLAIN, "x": 8.0, "y": 11.0})
		self.assertEqual(ophice.heartbeat(12, 11)["x"], 8.0)
		frappe.set_user(OWNER)
		ophice.heartbeat(8, 11)
		self.assertEqual(ophice.move(12, 11)["x"], 12.0)

	def test_a_closed_polygon_stops_a_chip_at_its_edge(self):
		# A triangle, stored as the JSON string the dialog saves: [[20, 10], [28, 10], [20, 18]].
		triangle = self._area(
			"Triangle", access.SPACE_PEOPLE, x=20, y=10, width=8, height=8, shape="Polygon",
			points=json.dumps([[20, 10], [28, 10], [20, 18]]),
		)
		row = self._row(triangle)
		frappe.set_user(PLAIN)
		ophice.heartbeat(16, 11)
		chip = ophice.move(22, 11)
		self.assertFalse(ophice.shapes.contains(row, chip["x"] + 0.5, chip["y"] + 0.5))
		self.assertLess(chip["x"], 20)
		# Inside the triangle's box but outside the triangle: open floor.
		ophice.heartbeat(30, 17)
		self.assertEqual(ophice.move(26, 16), {"user": PLAIN, "x": 26.0, "y": 16.0})

	def test_whoever_stands_inside_when_it_closes_is_put_outside(self):
		self._stand(PLAIN, 12, 11)
		frappe.set_user(PLAIN)
		chip = ophice.heartbeat(12, 11)
		vault = self._row(self.vault)
		self.assertFalse(ophice.shapes.contains(vault, chip["x"] + 0.5, chip["y"] + 0.5))
		# The nearest spot outside: just over the top edge.
		self.assertEqual((chip["x"], chip["y"]), (12.0, 9.0))

	def test_get_space_sends_nothing_of_a_closed_area(self):
		self._stand(OWNER, 12, 11)
		self._stand(EDITOR, 2, 2)
		frappe.set_user(PLAIN)
		frappe.defaults.set_user_default(ophice.POSITION_KEY, json.dumps({"x": 3, "y": 3}))
		frappe.cache.hset(ophice.LAST_SEEN_CACHE_KEY, PLAIN, ophice.time.time())
		with patch.object(ophice, "_dummies", return_value=[]):
			data = ophice.get_space(view=json.dumps({"x0": 0, "y0": 0, "x1": 39, "y1": 24}))
		[vault] = [a for a in data["areas"] if a["name"] == self.vault]
		self.assertEqual(vault["closed"], 1)
		self.assertEqual(vault["enter_label"], "Vault Team only")
		for hidden in ("jitsi_room", "jitsi_domain", "meeting_url", "has_channel", "chat_mode", "raven_channel"):
			self.assertNotIn(hidden, vault)
		self.assertEqual({c["user"] for c in data["others"]}, {EDITOR})
		# The owner gets it whole.
		frappe.set_user(OWNER)
		[mine] = [a for a in ophice._public_areas() if a["name"] == self.vault]
		# Inside it whole, but the call's room comes from join_call (#2445).
		self.assertEqual((mine["closed"], mine["has_call"], mine["can_set_access"]), (0, 1, 1))

	def test_stepping_in_tells_outsiders_the_chip_is_gone(self):
		ophice._store_view(PLAIN, (0, 0, 1, 1))
		ophice._store_view(EDITOR, (0, 0, 1, 1))
		frappe.set_user(OWNER)
		self._stand(OWNER, 8, 11)
		with patch.object(ophice.frappe, "publish_realtime") as publish:
			ophice.move(12, 11)
		sent = {c.kwargs["user"]: c.args[1] for c in publish.call_args_list}
		self.assertEqual(sent, {PLAIN: {"user": OWNER, "gone": 1}, EDITOR: {"user": OWNER, "gone": 1}})

	def test_moves_inside_go_to_people_who_may_enter(self):
		ophice._store_view(PLAIN, (0, 0, 1, 1))
		ophice._store_view(OWNER, (0, 0, 1, 1))
		frappe.set_user(OWNER)
		self._stand(OWNER, 11, 11)
		with patch.object(ophice.frappe, "publish_realtime") as publish:
			ophice.move(12, 11)
		self.assertEqual({c.kwargs["user"] for c in publish.call_args_list}, set())
		frappe.set_user("Administrator")
		spaces.save_space("Vault Team", "Office", 0, 0, 40, 25, owners=json.dumps([OWNER, PLAIN]), name=self.space)
		access.clear_cache()
		frappe.set_user(OWNER)
		with patch.object(ophice.frappe, "publish_realtime") as publish:
			ophice.move(13, 11)
		self.assertEqual({c.kwargs["user"] for c in publish.call_args_list}, {PLAIN})

	def test_area_chat_needs_access_also_when_standing_inside(self):
		self._stand(PLAIN, 12, 11)
		frappe.set_user(PLAIN)
		with self.assertRaises(frappe.PermissionError):
			ophice.get_area_chat(self.vault)
		self._stand(OWNER, 12, 11)
		frappe.set_user(OWNER)
		self.assertEqual(ophice.get_area_chat(self.vault)["area"], self.vault)

	def test_guest_chat_only_from_an_area_one_may_enter(self):
		meeting = self._area("Client", access.SPACE_PEOPLE, kind="Customer meeting", x=20)
		self._stand(PLAIN, 22, 11)
		frappe.set_user(PLAIN)
		with self.assertRaises(frappe.PermissionError):
			guests.get_guest_chat(meeting)
		with self.assertRaises(frappe.PermissionError):
			guests.send_guest_chat(meeting, "Hello")
		self._stand(OWNER, 22, 11)
		frappe.set_user(OWNER)
		self.assertEqual(guests.get_guest_chat(meeting)["area"], meeting)

	def test_people_list_says_where_only_for_areas_one_may_enter(self):
		self._stand(OWNER, 12, 11)
		with patch.object(ophice, "_working_on", return_value={}), patch.object(ophice, "_cockpits_now", return_value={}), patch.object(
			ophice, "_in_encounter", return_value=set()
		):
			frappe.set_user(PLAIN)
			plain = {p["user"]: p["area"] for p in ophice.get_people()["people"]}
			frappe.set_user(OWNER)
			owner = {p["user"]: p["area"] for p in ophice.get_people()["people"]}
		if OWNER in plain:
			self.assertEqual((plain[OWNER], owner[OWNER]), ("", "Vault"))

	def test_only_map_editors_and_space_owners_change_who_may_enter(self):
		frappe.set_user(PLAIN)
		with patch.object(spaces, "require_may_build"), patch.object(spaces, "require_builder"), self.assertRaises(
			frappe.PermissionError
		):
			ophice.save_area(name=self.vault, title="Vault", x=10, y=10, width=6, height=4, who_may_enter=access.EVERYONE)
		frappe.set_user(OWNER)
		ophice.save_area(
			name=self.vault,
			title="Vault",
			x=10,
			y=10,
			width=6,
			height=4,
			meeting_url="https://meet.systemli.org/VaultRoom",
			who_may_enter=access.ROLES,
			enter_roles=json.dumps([ROLE]),
		)
		access.clear_cache()
		self.assertTrue(access.may_enter(self._row(self.vault), ACCOUNTANT))
		self.assertFalse(access.may_enter(self._row(self.vault), PLAIN))

	def test_outsiders_who_move_an_area_keep_its_meeting(self):
		frappe.set_user(EDITOR)
		ophice.save_area(name=self.vault, title="Vault 2", x=12, y=10, width=6, height=4, meeting_url="")
		stored = frappe.db.get_value(ophice.AREA_DOCTYPE, self.vault, ["title", "x", "jitsi_room"], as_dict=True)
		self.assertEqual((stored.title, stored.x, stored.jitsi_room), ("Vault 2", 12, "VaultRoom"))

	def test_no_encounter_across_the_wall(self):
		self._stand(OWNER, 12, 11)
		self._stand(PLAIN, 9, 11)
		frappe.set_user(PLAIN)
		with patch.object(ophice, "_call_area_at", return_value=None), self.assertRaises(frappe.ValidationError):
			ophice.open_encounter(OWNER)

	def test_builders_who_may_not_enter_neither_move_nor_delete_it(self):
		# PLAIN may build in the space (patched), but is not one of its people.
		frappe.set_user(PLAIN)
		with patch.object(spaces, "require_may_build"), patch.object(spaces, "require_builder"):
			with self.assertRaises(frappe.PermissionError):
				ophice.save_area(name=self.vault, title="Vault", x=20, y=10, width=6, height=4)
			with self.assertRaises(frappe.PermissionError):
				ophice.delete_area(self.vault)
		self.assertTrue(frappe.db.exists(ophice.AREA_DOCTYPE, self.vault))

	def test_roles_everyone_has_cannot_open_an_area(self):
		doc = frappe.get_doc(ophice.AREA_DOCTYPE, self.vault)
		doc.who_may_enter = access.ROLES
		doc.set("enter_roles", [{"role": "All"}])
		with self.assertRaises(frappe.ValidationError):
			doc.save(ignore_permissions=True)

	def test_moving_an_area_into_another_space_needs_owning_both(self):
		frappe.set_user("Administrator")
		spaces.save_space("Vault Team", "Office", 0, 0, 20, 25, owners=json.dumps([PLAIN]), name=self.space)
		other = spaces.save_space("Other", "Office", 20, 0, 20, 25, owners=json.dumps([OWNER]))
		frappe.db.set_value(ophice.AREA_DOCTYPE, self.vault, {"space": self.space, "who_may_enter": access.EMPLOYEES})
		access.clear_cache()
		frappe.set_user(OWNER)
		with patch.object(spaces, "require_may_build"), patch.object(spaces, "require_builder"), self.assertRaises(
			frappe.PermissionError
		):
			ophice.save_area(
				name=self.vault, title="Vault", x=24, y=10, width=6, height=4,
				meeting_url="https://meet.systemli.org/VaultRoom", who_may_enter=access.EVERYONE,
			)
		self.assertTrue(other)
