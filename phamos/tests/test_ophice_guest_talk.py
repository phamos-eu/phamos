# Copyright (c) 2026, phamos GmbH and contributors
# For license information, please see license.txt
"""Guests talk to each other by consent (#2444): asked, answered, private, limited."""

import json

import frappe

from phamos.api import ophice
from phamos.api import ophice_access as access
from phamos.tests.test_ophice import _OphiceGuestBase


class OphiceGuestTalkTestCase(_OphiceGuestBase):
	"""Ada and Bob on the open floor, in a garden open to everyone."""

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 40, "rows": 25}))
		frappe.db.set_single_value("Ophice Settings", "guests_open_floor", 1)
		frappe.set_user(self.A)
		ophice.save_area("Garden", "https://jitsi.example.org/Garden", 20, 18, 6, 4)
		access.clear_cache()
		frappe.set_user("Guest")
		self.bob = self._enter("Bob Guest")["me"]["user"]
		self.g.guest_move(21, 19)
		self.bob_token = frappe.local.ophice_guest_token
		frappe.local.ophice_guest_token = None
		self.ada = self._enter("Ada Guest")["me"]["user"]
		self.g.guest_move(23, 19)
		self.ada_token = frappe.local.ophice_guest_token
		self.limits = []
		for kind in ("asks", "sends"):
			for guest in (self.ada, self.bob):
				self.limits.append(frappe.cache.make_key(f"phamos_ophice_guest_{kind}:{guest.removeprefix('guest:')}"))
		frappe.cache.delete_value(self.limits, make_keys=False)

	def tearDown(self):
		frappe.cache.delete_value(self.limits, make_keys=False)
		access.clear_cache()
		super().tearDown()

	def _as(self, token):
		frappe.local.ophice_guest_token = token

	def _bob_as_ada_sees_him(self):
		self._as(self.ada_token)
		(seen,) = [o for o in self.g.guest_space()["others"] if o["guest"]]
		return seen

	def test_nothing_before_yes(self):
		seen = self._bob_as_ada_sees_him()
		self.assertEqual(seen["full_name"], "")
		asked = self.g.ask_to_talk(seen["user"])
		self.assertEqual((asked["status"], asked["mine"], asked["other_name"]), ("pending", True, ""))
		# Bob gets the request: anonymous, no messages, and Ada cannot write yet.
		self._as(self.bob_token)
		(talk,) = self.g.guest_space()["talks"]
		self.assertEqual((talk["mine"], talk["other_name"], talk["messages"]), (False, "", []))
		self.assertNotIn(self.ada, json.dumps(self.g.guest_space()))
		self._as(self.ada_token)
		self.assertRaises(frappe.ValidationError, self.g.talk_send, asked["id"], "hello")

	def test_yes_opens_a_private_chat_end_closes_it_for_both(self):
		asked = self.g.ask_to_talk(self._bob_as_ada_sees_him()["user"])
		self._as(self.bob_token)
		accepted = self.g.answer_talk(asked["id"], 1)
		self.assertEqual((accepted["status"], accepted["other_name"]), ("accepted", "Ada Guest"))
		self.g.talk_send(asked["id"], "Hi Ada")
		self._as(self.ada_token)
		space = self.g.guest_space()
		(talk,) = space["talks"]
		self.assertEqual(talk["other_name"], "Bob Guest")
		self.assertEqual([m["text"] for m in talk["messages"]], ["Hi Ada"])
		# Named on the map too, for the two of them.
		self.assertIn("Bob Guest", [o["full_name"] for o in space["others"]])
		self.g.talk_send(asked["id"], "Hi Bob")
		# Ada ends it: gone for both, the messages too.
		self.assertTrue(self.g.end_talk(asked["id"]))
		self.assertEqual(self.g.guest_space()["talks"], [])
		self._as(self.bob_token)
		self.assertEqual(self.g.guest_space()["talks"], [])
		self.assertFalse(frappe.cache.lrange(self.g._talk_key(asked["id"]), 0, -1))
		# Neither asks again during this visit.
		self.assertRaises(frappe.ValidationError, self.g.ask_to_talk, self.g.guest_space()["others"][0]["user"])

	def test_after_a_no_the_same_guest_cannot_ask_again(self):
		seen = self._bob_as_ada_sees_him()
		asked = self.g.ask_to_talk(seen["user"])
		self._as(self.bob_token)
		self.assertIsNone(self.g.answer_talk(asked["id"], 0))
		self._as(self.ada_token)
		self.assertEqual(self.g.guest_space()["talks"], [])
		self.assertRaises(frappe.ValidationError, self.g.ask_to_talk, seen["user"])

	def _ada_as_bob_sees_her(self):
		self._as(self.bob_token)
		(seen,) = [o for o in self.g.guest_space()["others"] if o["guest"]]
		return seen

	def test_taking_back_a_request_blocks_only_the_asker(self):
		bob = self._bob_as_ada_sees_him()["user"]
		asked = self.g.ask_to_talk(bob)
		self.g.end_talk(asked["id"])
		self.assertRaisesRegex(frappe.ValidationError, "cannot ask this visitor again", self.g.ask_to_talk, bob)
		# Bob did nothing: he may still ask Ada.
		ada = self._ada_as_bob_sees_her()["user"]
		self.assertEqual(self.g.ask_to_talk(ada)["status"], "pending")

	def test_ending_a_request_as_the_one_asked_is_a_decline(self):
		asked = self.g.ask_to_talk(self._bob_as_ada_sees_him()["user"])
		ada = self._ada_as_bob_sees_her()["user"]
		self.g.end_talk(asked["id"])
		self.assertEqual(self.g.ask_to_talk(ada)["status"], "pending")

	def test_ending_an_accepted_talk_blocks_both(self):
		asked = self.g.ask_to_talk(self._bob_as_ada_sees_him()["user"])
		self._as(self.bob_token)
		self.g.answer_talk(asked["id"], 1)
		self.g.end_talk(asked["id"])
		ada = self._ada_as_bob_sees_her()["user"]
		self.assertRaises(frappe.ValidationError, self.g.ask_to_talk, ada)

	def test_leaving_ends_the_talk(self):
		asked = self.g.ask_to_talk(self._bob_as_ada_sees_him()["user"])
		self._as(self.bob_token)
		self.g.answer_talk(asked["id"], 1)
		self.g.guest_leave()
		self._as(self.ada_token)
		self.assertEqual(self.g.guest_space()["talks"], [])

	def test_only_the_one_asked_answers(self):
		asked = self.g.ask_to_talk(self._bob_as_ada_sees_him()["user"])
		self.assertRaises(frappe.ValidationError, self.g.answer_talk, asked["id"], 1)

	def test_limits_refuse_the_11th_message_and_the_4th_request(self):
		seen = self._bob_as_ada_sees_him()
		asked = self.g.ask_to_talk(seen["user"])
		self._as(self.bob_token)
		self.g.answer_talk(asked["id"], 1)
		for i in range(10):
			self.g.talk_send(asked["id"], f"message {i}")
		self.assertRaises(frappe.ValidationError, self.g.talk_send, asked["id"], "one too many")
		# Requests: the 4th within a minute is refused, whatever it is for.
		self._as(self.ada_token)
		for _i in range(2):
			self.assertRaises(frappe.ValidationError, self.g.ask_to_talk, seen["user"])
		self.assertRaisesRegex(frappe.ValidationError, "Not so fast", self.g.ask_to_talk, seen["user"])

	def test_nobody_else_reads_a_talk(self):
		asked = self.g.ask_to_talk(self._bob_as_ada_sees_him()["user"])
		frappe.local.ophice_guest_token = None
		self._enter("Cleo Guest")
		self.assertRaises(frappe.ValidationError, self.g.talk_send, asked["id"], "hi")
		self.assertRaises(frappe.ValidationError, self.g.end_talk, asked["id"])
		self.assertEqual(self.g.guest_space()["talks"], [])

	def test_a_request_taken_back_meanwhile_stays_gone(self):
		asked = self.g.ask_to_talk(self._bob_as_ada_sees_him()["user"])
		self._as(self.bob_token)
		talk = frappe.cache.hget(self.g.TALK_CACHE_KEY, asked["id"])
		# Ada takes it back between Bob's read and his write.
		self.g._drop_talk(asked["id"])
		frappe.cache.hset(self.g.TALK_CACHE_KEY, asked["id"], talk)
		self.assertRaises(frappe.ValidationError, self.g.answer_talk, asked["id"], 1)
		self.assertEqual(self.g.guest_space()["talks"], [])

	def test_no_message_outlives_its_talk(self):
		asked = self.g.ask_to_talk(self._bob_as_ada_sees_him()["user"])
		self._as(self.bob_token)
		self.g.answer_talk(asked["id"], 1)
		self.g.talk_send(asked["id"], "hello")
		# A list left behind (a message written as the talk ended): the purge removes it.
		self.g._drop_talk(asked["id"])
		frappe.cache.rpush(self.g._talk_key(asked["id"]), json.dumps({"text": "late"}))
		self.g.purge_guests()
		self.assertFalse(frappe.cache.lrange(self.g._talk_key(asked["id"]), 0, -1))

	def test_one_talk_at_a_time(self):
		self.g.ask_to_talk(self._bob_as_ada_sees_him()["user"])
		frappe.local.ophice_guest_token = None
		self._enter("Cleo Guest")
		self.g.guest_move(22, 20)
		bob = next(o for o in self.g.guest_space()["others"] if o["guest"] and o["x"] == 21)
		self.assertRaisesRegex(frappe.ValidationError, "someone else", self.g.ask_to_talk, bob["user"])

	def test_no_talks_without_the_open_floor(self):
		"""The switch is off on production: guests meet in the guest area only, and cannot talk."""
		asked = self.g.ask_to_talk(self._bob_as_ada_sees_him()["user"])
		self._as(self.bob_token)
		self.g.answer_talk(asked["id"], 1)
		self.g.talk_send(asked["id"], "Hi Ada")
		frappe.db.set_single_value("Ophice Settings", "guests_open_floor", 0)
		self.assertFalse(self.g.guest_info()["open_floor"])
		# The running talk is over for both, and its messages are gone.
		self.assertRaisesRegex(frappe.ValidationError, "has ended", self.g.talk_send, asked["id"], "Still there?")
		self.assertEqual(self.g.guest_space()["talks"], [])
		self.assertFalse(frappe.cache.exists(self.g._talk_key(asked["id"])))
		# Both are in the guest area now, by name; asking is refused all the same.
		self._as(self.ada_token)
		self.assertRaisesRegex(frappe.ValidationError, "cannot talk", self.g.ask_to_talk, self.bob)
