# Copyright (c) 2026, phamos GmbH and contributors
# For license information, please see license.txt
"""Call rooms (#2445): the map carries no room names; join_call hands one out to someone inside."""

import frappe

from phamos.api import ophice
from phamos.api import ophice_access as access
from phamos.patches.v1_0 import ophice_new_call_rooms
from phamos.tests.test_ophice import _OphiceRoomBase


class OphiceCallRoomTestCase(_OphiceRoomBase):
	def setUp(self):
		super().setUp()
		frappe.db.delete(ophice.AREA_DOCTYPE)
		frappe.set_user(self.A)
		self.room = ophice.save_area("Call room", "https://jitsi.example.org/SecretRoom", 10, 10, 4, 4)
		self.closed = ophice.save_area(
			"Back office", "https://jitsi.example.org/BackRoom", 20, 10, 4, 4, who_may_enter=access.EMPLOYEES
		)
		access.clear_cache()

	def tearDown(self):
		access.clear_cache()
		super().tearDown()

	def test_the_map_names_no_room(self):
		for user in (self.A, self.B):
			frappe.set_user(user)
			rows = {a["name"]: a for a in ophice._public_areas(user)}
			self.assertNotIn("SecretRoom", frappe.as_json(rows))
			self.assertNotIn("BackRoom", frappe.as_json(rows))
			self.assertEqual(rows[self.room]["has_call"], 1)
			self.assertTrue(rows[self.room]["call_id"])

	def test_join_call_only_inside(self):
		frappe.set_user(self.B)
		self.assertRaises(frappe.PermissionError, ophice.join_call, self.room)
		self._put(self.B, 11, 11)
		self.assertEqual(ophice.join_call(self.room)["jitsi_room"], "SecretRoom")

	def test_join_call_refuses_who_may_not_enter(self):
		frappe.set_user("Administrator")
		frappe.db.set_value(ophice.AREA_DOCTYPE, self.closed, "who_may_enter", access.ROLES)
		frappe.get_doc(ophice.AREA_DOCTYPE, self.closed).append("enter_roles", {"role": "Accounts Manager"}).db_insert()
		access.clear_cache()
		frappe.set_user(self.B)
		# Standing inside (as a stored spot from before it closed) is not enough.
		self._put(self.B, 21, 11)
		self.assertRaises(frappe.PermissionError, ophice.join_call, self.closed)

	def test_saving_without_a_link_keeps_the_call(self):
		frappe.set_user(self.A)
		ophice.save_area("Call room 2", x=10, y=10, width=5, height=4, name=self.room)
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, self.room, "jitsi_room"), "SecretRoom")
		self.assertEqual(ophice.area_meeting_url(self.room), "https://jitsi.example.org/SecretRoom")
		# Not someone who may change it.
		frappe.set_user(self.B)
		self.assertRaises(frappe.PermissionError, ophice.area_meeting_url, self.room)

	def test_the_patch_gives_every_call_a_new_room(self):
		frappe.set_user("Administrator")
		ophice_new_call_rooms.execute()
		for name, old in ((self.room, "SecretRoom"), (self.closed, "BackRoom")):
			area = frappe.db.get_value(ophice.AREA_DOCTYPE, name, ["jitsi_domain", "jitsi_room", "meeting_url"], as_dict=True)
			self.assertNotEqual(area.jitsi_room, old)
			self.assertTrue(area.jitsi_room.startswith("ophice-"))
			self.assertEqual(area.meeting_url, f"https://{area.jitsi_domain}/{area.jitsi_room}")

	def test_join_call_takes_my_spot_along(self):
		# The page sends where it stands: an older move still on its way does not matter.
		frappe.set_user(self.B)
		self.assertEqual(ophice.join_call(self.room, x=11, y=11)["jitsi_room"], "SecretRoom")

	def test_no_call_no_room(self):
		frappe.set_user(self.A)
		quiet = ophice.save_area("Quiet", "", 0, 0, 3, 3, kind="Start")
		self._put(self.A, 1, 1)
		self.assertRaises(frappe.ValidationError, ophice.join_call, quiet)

	def test_an_empty_link_is_no_link(self):
		# "" still means no meeting (a meeting area then needs a channel); only a link not sent keeps it.
		frappe.set_user(self.A)
		self.assertRaisesRegex(
			frappe.ValidationError, "meeting link", ophice.save_area, "Call room", "", 10, 10, 4, 4, name=self.room
		)

	def test_the_call_id_does_not_give_the_room_away(self):
		import hashlib

		frappe.set_user(self.B)
		row = next(a for a in ophice._public_areas(self.B) if a["name"] == self.room)
		plain = hashlib.sha256(b"jitsi.example.org/SecretRoom").hexdigest()[:12]
		self.assertNotEqual(row["call_id"], plain)

	def test_the_call_id_has_a_key_of_its_own(self):
		import hashlib
		import hmac

		from frappe.utils.password import get_encryption_key

		frappe.set_user(self.B)
		row = next(a for a in ophice._public_areas(self.B) if a["name"] == self.room)
		domain = frappe.db.get_value(ophice.AREA_DOCTYPE, self.room, "jitsi_domain")
		room = frappe.db.get_value(ophice.AREA_DOCTYPE, self.room, "jitsi_room")
		with_site_key = hmac.new(get_encryption_key().encode(), f"{domain}/{room}".encode(), hashlib.sha256).hexdigest()[:12]
		self.assertNotEqual(row["call_id"], with_site_key)

	def test_the_patch_leaves_areas_without_a_call(self):
		frappe.set_user("Administrator")
		frappe.db.set_value(ophice.AREA_DOCTYPE, self.room, {"jitsi_domain": "", "meeting_url": ""})
		start = frappe.get_doc(
			{"doctype": ophice.AREA_DOCTYPE, "title": "Start", "kind": "Start", "x": 0, "y": 0, "width": 2, "height": 2}
		).insert(ignore_permissions=True)
		ophice_new_call_rooms.execute()
		self.assertFalse(frappe.db.get_value(ophice.AREA_DOCTYPE, start.name, "jitsi_room"))
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, self.room, "jitsi_domain"), ophice._jitsi_domain())
