# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Start and end dates, planned areas, history and reuse (phamos/phamos#2439)."""

import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice
from phamos.api import ophice_dates as dates
from phamos.api import ophice_history as history
from phamos.api import ophice_spaces as spaces
from phamos.ophice.doctype.ophice_space.test_ophice_space import _make_user

OWNER = "ophice-dates-owner@example.com"
OTHER = "ophice-dates-other@example.com"
URL = "https://meet.systemli.org/OphiceDates"
TODAY = "2027-03-10"


def _on(day):
	return patch.object(dates, "today", return_value=day)


class OphiceDatesTestCase(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.delete(ophice.AREA_DOCTYPE)
		frappe.db.delete(spaces.OWNER_DOCTYPE)
		frappe.db.delete(spaces.SPACE_DOCTYPE)
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 60, "rows": 40}))
		self.realtime = patch.object(ophice.frappe, "publish_realtime")
		self.realtime.start()
		self.today = _on(TODAY)
		self.today.start()
		_make_user(OWNER)
		_make_user(OTHER)
		self.office = spaces.save_space("Office", "Office", 0, 0, 30, 20)
		self.mine = spaces.save_space("Mine", "Personal", 30, 0, 20, 15, owners=json.dumps([OWNER]))

	def tearDown(self):
		self.today.stop()
		self.realtime.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _live(self):
		return {a["title"] for a in ophice._public_areas()}

	def test_planned_area_turns_up_on_its_start_date(self):
		frappe.set_user(OWNER)
		ophice.save_area("Monday standup", URL + "1", 31, 1, 3, 3, start_date="2027-03-15")
		self.assertNotIn("Monday standup", {a["title"] for a in ophice.get_space()["areas"]})
		self.assertEqual([i["title"] for i in history.get_history()["planned"]], ["Monday standup"])
		with _on("2027-03-15"):
			self.assertIn("Monday standup", {a["title"] for a in ophice.get_space()["areas"]})

	def test_ended_area_leaves_the_map_but_is_kept_in_the_history(self):
		frappe.set_user(OWNER)
		name = ophice.save_area("Campaign", URL + "2", 31, 1, 3, 3, end_date="2027-03-12")
		self.assertIn("Campaign", self._live())
		with _on("2027-03-13"):
			self.assertNotIn("Campaign", self._live())
			self.assertTrue(frappe.db.exists(ophice.AREA_DOCTYPE, name))
			self.assertEqual([i["name"] for i in history.get_history()["ended"]], [name])
			frappe.set_user(OTHER)
			self.assertEqual(history.get_history(), {"planned": [], "ended": []})

	def test_reuse_brings_it_back_or_asks_for_another_spot(self):
		frappe.set_user(OWNER)
		name = ophice.save_area("Campaign", URL + "3", 31, 1, 3, 3, end_date="2027-03-12")
		with _on("2027-03-13"):
			# Its land is free again: someone builds there.
			ophice.save_area("Newcomer", URL + "4", 31, 1, 3, 3)
			with self.assertRaisesRegex(frappe.ValidationError, "another free spot"):
				history.reuse("area", name, "2027-03-20", "2027-03-31")
			spot = history.reuse_spot("area", name, "2027-03-20", "2027-03-31")
			self.assertIsNotNone(spot)
			history.reuse("area", name, "2027-03-20", "2027-03-31", spot["x"], spot["y"])
			self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, name, ["x", "y"]), (spot["x"], spot["y"]))
		with _on("2027-03-20"):
			self.assertIn("Campaign", self._live())
		frappe.set_user(OTHER)
		with self.assertRaises(frappe.PermissionError):
			history.reuse("area", name, "2027-04-01", None)

	def test_reuse_of_a_space_on_a_smaller_map_offers_another_spot(self):
		frappe.set_user("Administrator")
		name = spaces.save_space("Far out", "Personal", 50, 30, 10, 8, owners=json.dumps([OWNER]), end_date="2027-03-12")
		with _on("2027-03-13"):
			frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 52, "rows": 40}))
			with self.assertRaises(history.LandTaken):
				history.reuse("space", name, "2027-03-20", None)
			spot = history.reuse_spot("space", name, "2027-03-20", None)
			history.reuse("space", name, "2027-03-20", None, spot["x"], spot["y"])

	def test_a_start_area_can_follow_another_one(self):
		ophice.save_area("Entrance", "", 1, 1, 3, 3, kind="Start", end_date="2027-03-31")
		with self.assertRaises(frappe.ValidationError):
			ophice.save_area("Overlaps", "", 5, 1, 3, 3, kind="Start", start_date="2027-03-31")
		ophice.save_area("New entrance", "", 5, 1, 3, 3, kind="Start", start_date="2027-04-01")

	def test_a_start_area_ends_with_its_space(self):
		# Without dates of its own it is on only while its space is: saving it again must not clash
		# with the one that follows.
		spaces.save_space("Office", "Office", 0, 0, 30, 20, name=self.office, end_date="2027-03-31")
		first = ophice.save_area("Entrance", "", 1, 1, 3, 3, kind="Start")
		ophice.save_area("New entrance", "", 31, 1, 3, 3, kind="Start", start_date="2027-04-01")
		ophice.save_area("Main entrance", "", 1, 1, 3, 3, name=first, kind="Start")

	def test_a_deleted_space_is_gone_from_what_the_maps_get(self):
		sent = []
		with patch.object(ophice.frappe, "publish_realtime", side_effect=lambda *a, **k: sent.append(a)):
			frappe.delete_doc(spaces.SPACE_DOCTYPE, self.mine)
		lists = [a[1]["spaces"] for a in sent if a and a[0] == spaces.EVENT_SPACES]
		self.assertTrue(lists)
		for listed in lists:
			self.assertNotIn(self.mine, [s["name"] for s in listed])

	def test_ended_land_is_free_and_planned_land_is_held_at_its_dates(self):
		frappe.set_user(OWNER)
		ophice.save_area("Ended", URL + "5", 31, 1, 3, 3, end_date="2027-03-01")
		ophice.save_area("Here now", URL + "6", 31, 1, 3, 3)  # the ended one frees its land
		ophice.save_area("April only", URL + "7", 40, 1, 3, 3, start_date="2027-04-01", end_date="2027-04-30")
		ophice.save_area("March only", URL + "8", 40, 1, 3, 3, end_date="2027-03-31")  # no shared day
		with self.assertRaises(frappe.ValidationError):
			ophice.save_area("Always", URL + "9", 40, 1, 3, 3)
		with self.assertRaises(frappe.ValidationError):
			ophice.save_area("Backwards", URL + "10", 45, 5, 2, 2, start_date="2027-03-20", end_date="2027-03-19")

	def test_an_ended_space_takes_its_areas_along_and_frees_its_land(self):
		frappe.set_user(OWNER)
		area = ophice.save_area("In my space", URL + "11", 31, 1, 3, 3)
		frappe.set_user("Administrator")
		spaces.save_space("Mine", "Personal", 30, 0, 20, 15, owners=json.dumps([OWNER]), name=self.mine, end_date="2027-03-10")
		with _on("2027-03-11"):
			self.assertNotIn("In my space", self._live())
			self.assertNotIn(self.mine, [s["name"] for s in spaces.public_spaces()])
			spaces.save_space("Successor", "Personal", 30, 0, 20, 15, owners=json.dumps([OTHER]))
			frappe.set_user(OWNER)
			ended = {i["name"]: i["status"] for i in history.get_history()["ended"]}
			self.assertEqual(ended, {self.mine: "Ended", area: "Ended"})
			with self.assertRaisesRegex(frappe.ValidationError, "Reuse it first"):
				history.reuse("area", area, "2027-03-12", None)
			with self.assertRaisesRegex(frappe.ValidationError, "another free spot"):
				history.reuse("space", self.mine, "2027-03-12", None)
			spot = history.reuse_spot("space", self.mine, "2027-03-12", None)
			history.reuse("space", self.mine, "2027-03-12", None, spot["x"], spot["y"])
		with _on("2027-03-12"):
			self.assertIn("In my space", self._live())
			moved = frappe.db.get_value(ophice.AREA_DOCTYPE, area, ["x", "y"])
			self.assertEqual(moved, (31 + spot["x"] - 30, 1 + spot["y"]))

	def test_areas_of_an_ended_space_hold_no_land(self):
		"""Review B1: a successor space on the old land can be built in at once."""
		old = spaces.save_space("Old team", "Personal", 30, 20, 10, 10, owners=json.dumps([OWNER]), end_date="2027-03-12")
		frappe.set_user(OWNER)
		ophice.save_area("Old corner", URL + "7", 31, 21, 3, 3)
		frappe.set_user("Administrator")
		with _on("2027-03-13"):
			spaces.save_space("New team", "Personal", 30, 20, 10, 10, owners=json.dumps([OTHER]))
			frappe.set_user(OTHER)
			ophice.save_area("New corner", URL + "8", 31, 21, 3, 3)
			self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, {"title": "New corner"}, "space") != old, True)

	def test_owners_build_in_their_planned_space(self):
		"""Review B2: owners prepare a space before its start date."""
		planned = spaces.save_space("Next team", "Personal", 30, 20, 10, 10, owners=json.dumps([OWNER]), start_date="2027-04-01")
		frappe.set_user(OWNER)
		name = ophice.save_area("Kick-off", URL + "9", 31, 21, 3, 3)
		self.assertEqual(frappe.db.get_value(ophice.AREA_DOCTYPE, name, "space"), planned)
		self.assertNotIn("Kick-off", self._live())
		# Wrong start date: changed from the history; a live item is changed in its dialog.
		history.reuse("space", planned, "2027-03-20", "")
		self.assertEqual(str(frappe.db.get_value(spaces.SPACE_DOCTYPE, planned, "start_date")), "2027-03-20")
		with self.assertRaisesRegex(frappe.ValidationError, "on the map now"):
			history.reuse("space", self.mine, "2027-03-20", "")

	def test_chat_of_an_ended_area_is_kept(self):
		area = ophice.save_area("Saved room", URL + "12", 31, 1, 3, 3, end_date="2027-03-10")
		batch = frappe.get_doc({"doctype": ophice.BATCH_DOCTYPE, "area": area, "status": "Open"}).insert(ignore_permissions=True)
		with _on("2027-03-11"), patch.object(ophice, "_online", return_value=[]), patch.object(frappe.db, "commit"):
			ophice._settle_batches()
			self.assertEqual(frappe.db.get_value(ophice.BATCH_DOCTYPE, batch.name, "status"), "Ending")
			frappe.db.set_value(ophice.BATCH_DOCTYPE, batch.name, "grace_until", "2000-01-01 00:00:00")
			ophice._settle_batches()
		self.assertEqual(frappe.db.get_value(ophice.BATCH_DOCTYPE, batch.name, "status"), "Kept")

	def test_the_day_change_reaches_every_map(self):
		# An open map (#2442: the areas go to each open map, as its user may see them).
		frappe.cache.hset(ophice.VIEW_CACHE_KEY, OWNER, {"rect": [0, 0, 1, 1], "ts": ophice.time.time()})
		try:
			history.publish_day()
		finally:
			frappe.cache.hdel(ophice.VIEW_CACHE_KEY, OWNER)
		events = [c.args[0] for c in ophice.frappe.publish_realtime.call_args_list]
		self.assertIn(ophice.EVENT_AREAS, events)
		sent_to = {c.kwargs.get("user") for c in ophice.frappe.publish_realtime.call_args_list if c.args[0] == ophice.EVENT_AREAS}
		self.assertIn(OWNER, sent_to)
		self.assertIn(spaces.EVENT_SPACES, events)
