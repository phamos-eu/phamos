# Copyright (c) 2026, phamos GmbH and contributors
# For license information, please see license.txt
"""Guests on the open floor (#2443): walk where everyone may go, anonymous unless an employee opts in."""

import json

import frappe

from phamos.api import ophice
from phamos.api import ophice_access as access
from phamos.tests.test_ophice import _OphiceGuestBase


class OphiceGuestOpenFloorTestCase(_OphiceGuestBase):
	"""Lobby at 10,10 (4 x 3); a garden open to everyone and a back office for employees only."""

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 40, "rows": 25}))
		frappe.db.set_single_value("Ophice Settings", "guests_open_floor", 1)
		frappe.set_user(self.A)
		self.garden = ophice.save_area("Garden", "https://jitsi.example.org/Garden", 20, 18, 4, 4)
		self.office = ophice.save_area(
			"Back office", "https://jitsi.example.org/Back", 20, 9, 4, 5, who_may_enter=access.EMPLOYEES
		)
		access.clear_cache()
		frappe.set_user("Guest")

	def tearDown(self):
		access.clear_cache()
		super().tearDown()

	def _staff(self, user, x, y, name):
		frappe.cache.hset(
			ophice.PRESENCE_CACHE_KEY,
			user,
			{"user": user, "x": x, "y": y, "full_name": name, "user_image": "/files/me.png", "ts": ophice.time.time()},
		)

	def _others(self):
		return {o["user"]: o for o in self.g.guest_space()["others"]}

	def test_off_keeps_guests_in_the_lobby(self):
		frappe.db.set_single_value("Ophice Settings", "guests_open_floor", 0)
		self._enter()
		moved = self.g.guest_move(21, 19)
		self.assertTrue(self.g._inside(self.g.guest_area(), moved["x"], moved["y"]))
		space = self.g.guest_space()
		self.assertFalse(space["open_floor"])
		self.assertEqual(space["walls"], [])

	def test_a_guest_walks_into_an_open_area_not_a_closed_one(self):
		self._enter()
		self.assertEqual(self.g.guest_move(21, 19), {"x": 21, "y": 19})
		# Back to the lobby, then straight east into the back office: stopped at its edge.
		self.g.guest_move(16, 11)
		moved = self.g.guest_move(21, 11)
		self.assertLess(moved["x"] + 0.5, 20)
		space = self.g.guest_space()
		self.assertTrue(space["open_floor"])
		self.assertEqual([w["name"] for w in space["walls"]], [self.office])
		# Outline and lock only: no title, no space name (they may name people).
		self.assertEqual((space["walls"][0]["title"], space["walls"][0]["enter_label"]), ("", "Not open to guests"))

	def test_employees_are_anonymous_with_the_phamos_mark_unless_they_opt_in(self):
		self._enter()
		self.g.guest_move(21, 19)
		self._staff(self.B, 22, 20, "Bea Staff")
		(bea,) = self._others().values()
		self.assertEqual((bea["full_name"], bea["user_image"], bea["staff"]), ("", "", 1))
		self.assertTrue(bea["user"].startswith("anon:"))
		# No e-mail address anywhere in what the guest gets.
		self.assertNotIn(self.B, json.dumps(self.g.guest_space()))
		# Bea shows her name to guests: name and photo.
		frappe.set_user(self.B)
		ophice.set_name_to_guests(1)
		self.assertTrue(ophice.get_space()["name_to_guests"])
		frappe.set_user("Guest")
		bea = self._others()[self.g.public_id(self.B)]
		self.assertEqual((bea["full_name"], bea["user_image"]), ("Bea Staff", "/files/me.png"))
		# And takes it back.
		frappe.set_user(self.B)
		ophice.set_name_to_guests(0)
		frappe.set_user("Guest")
		self.assertNotIn(self.g.public_id(self.B), self._others())

	def test_names_in_the_lobby_anonymous_on_the_floor(self):
		bob = self._enter("Bob Guest")["me"]["user"]
		self.g.guest_move(21, 19)
		frappe.local.ophice_guest_token = None
		self._enter("Ada Guest")
		self._staff(self.A, 11, 11, "Anna Staff")
		others = self._others()
		# Bob is out on the floor: another visitor, no name, no phamos mark, not his own id.
		self.assertNotIn(bob, others)
		(bob_seen,) = [o for o in others.values() if o["guest"]]
		self.assertEqual((bob_seen["full_name"], bob_seen["staff"]), ("", 0))
		# Anna stands in the lobby with Ada: named, as before #2443.
		anna = others[self.g.public_id(self.A)]
		self.assertEqual((anna["full_name"], anna["staff"]), ("Anna Staff", 1))
		# Anna walks out onto the floor: a new id, so Ada cannot follow her by it.
		self._staff(self.A, 21, 20, "Anna Staff")
		self.assertNotIn(self.g.public_id(self.A), self._others())

	def test_nobody_in_a_closed_area_is_shown(self):
		self._enter()
		self._staff(self.B, 21, 10, "Bea Staff")
		self.assertNotIn(self.g.public_id(self.B), self._others())


	def test_someone_elses_customer_meeting_is_a_wall(self):
		frappe.set_user(self.A)
		room = ophice.save_area("Room 1", "https://jitsi.example.org/Room1", 28, 18, 4, 4, kind="Customer meeting")
		access.clear_cache()
		frappe.set_user("Guest")
		guest = self._enter()["me"]["user"]
		self.g.guest_move(26, 19)
		self.assertLess(self.g.guest_move(29, 19)["x"] + 0.5, 28)
		space = self.g.guest_space()
		self.assertIn(room, [w["name"] for w in space["walls"]])
		self.assertIsNone(space["room"])
		self.assertRaises(frappe.ValidationError, self.g.guest_send, "hello")
		# Invited: the way there and the room are open, chat included.
		frappe.set_user(self.A)
		self.g.invite_guest(guest, room)
		frappe.set_user("Guest")
		self.g.answer_invite(1)
		self.assertEqual(self.g.guest_move(29, 19), {"x": 29, "y": 19})
		space = self.g.guest_space()
		self.assertNotIn(room, [w["name"] for w in space["walls"]])
		self.assertEqual(space["room"]["area"], room)

	def test_an_area_closing_under_a_guest_pushes_them_out(self):
		self._enter()
		self.g.guest_move(21, 19)
		frappe.set_user(self.A)
		ophice.save_area("Garden", "https://jitsi.example.org/Garden", 20, 18, 4, 4, name=self.garden, who_may_enter=access.EMPLOYEES)
		access.clear_cache()
		frappe.set_user("Guest")
		me = self.g.guest_space()["me"]
		cx, cy = me["x"] + 0.5, me["y"] + 0.5
		self.assertFalse(20 <= cx <= 24 and 18 <= cy <= 22)


class OphiceWithdrawInviteTestCase(_OphiceGuestBase):
	"""Only who sent an invite, or a map editor, takes it back (#2443, #2418 Decision 8)."""

	def setUp(self):
		super().setUp()
		frappe.set_user(self.A)
		self.room = ophice.save_area("Room 1", "https://jitsi.example.org/Room1", 20, 10, 3, 3, kind="Customer meeting")
		frappe.set_user("Guest")

	def test_another_employee_cannot_withdraw(self):
		guest = self._enter()["me"]["user"]
		# B invites; A (no map editor now) may not take it back, B may.
		frappe.set_user(self.B)
		self.g.invite_guest(guest, self.room)
		frappe.set_user("Administrator")
		frappe.get_doc("User", self.A).remove_roles(ophice.MAP_EDITOR_ROLE)
		frappe.set_user(self.A)
		self.assertRaises(frappe.PermissionError, self.g.withdraw_invite, guest)
		frappe.set_user(self.B)
		self.assertTrue(self.g.withdraw_invite(guest))
		# A map editor may take back anyone's invite.
		self.g.invite_guest(guest, self.room)
		frappe.set_user("Administrator")
		frappe.get_doc("User", self.A).add_roles(ophice.MAP_EDITOR_ROLE)
		frappe.set_user(self.A)
		self.assertTrue(self.g.withdraw_invite(guest))
