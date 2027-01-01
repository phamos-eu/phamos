# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The Ophice load test's seed and clean (#2430): they make and remove exactly the marked data.

No commit anywhere on this path (the public seed/clean commit, the tests call _seed/_clean), so
the site keeps nothing of it after the rollback; the Redis presence entries are removed by _clean.
"""

import json
from unittest.mock import patch

import frappe
from phamos.tests.compat import FrappeTestCase

from phamos.api import ophice
from phamos.ophice import loadtest


class TestOphiceLoadtest(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		if loadtest._state():
			self.skipTest("a real load-test seed is on this site")

	def tearDown(self):
		frappe.set_user("Administrator")
		try:
			loadtest._clean()
		finally:
			frappe.db.rollback()
			frappe.local.ophice_grid = None

	def _area(self, title, x=0, y=0):
		return frappe.get_doc(
			{"doctype": ophice.AREA_DOCTYPE, "title": title, "kind": "Meeting", "x": x, "y": y, "width": 1, "height": 1}
		).insert(ignore_permissions=True)

	def _lt_areas(self):
		return frappe.get_all(ophice.AREA_DOCTYPE, filters={"title": ("like", f"{loadtest.PREFIX}%")}, pluck="name")

	def test_seed_makes_marked_areas_and_chips(self):
		before = set(self._lt_areas())
		result = loadtest._seed(areas=4, chips=3, viewer=False)
		self.assertEqual((result["areas"], result["chips"], result["boards"]), (4, 3, 0))
		made = set(self._lt_areas()) - before
		self.assertEqual(made, set(loadtest._state()["areas"]))
		online = {c["user"] for c in ophice._online()}
		self.assertTrue({loadtest._chip_user(i) for i in (1, 2, 3)} <= online)
		self.assertTrue(all(u.endswith(loadtest.DOMAIN) for u in loadtest._state()["chips"]))

	def test_seeded_areas_do_not_overlap(self):
		loadtest._seed(areas=12, chips=0, viewer=False)
		boxes = frappe.get_all(ophice.AREA_DOCTYPE, fields=["name", "x", "y", "width", "height"])
		for a in boxes:
			for b in boxes:
				if a.name < b.name:
					overlap = a.x < b.x + b.width and b.x < a.x + a.width and a.y < b.y + b.height and b.y < a.y + a.height
					self.assertFalse(overlap and (a.name in loadtest._state()["areas"] or b.name in loadtest._state()["areas"]))

	def test_clean_removes_exactly_the_seed(self):
		other = self._area("Real meeting room")
		look_alike = self._area(f"{loadtest.PREFIX}not from the seed", x=1)
		loadtest._seed(areas=5, chips=2, viewer=False)
		seeded = loadtest._state()["areas"]
		loadtest._clean()
		self.assertFalse(any(frappe.db.exists(ophice.AREA_DOCTYPE, n) for n in seeded))
		self.assertTrue(frappe.db.exists(ophice.AREA_DOCTYPE, other.name))
		self.assertTrue(frappe.db.exists(ophice.AREA_DOCTYPE, look_alike.name))
		online = {c["user"] for c in ophice._online()}
		self.assertFalse(any(u.endswith(loadtest.DOMAIN) for u in online))
		self.assertIsNone(loadtest._state())

	def test_grid_grows_for_the_run_and_comes_back(self):
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 8, "rows": 6}))
		result = loadtest._seed(areas=20, chips=0, viewer=False)
		self.assertEqual(result["areas"], 20)
		self.assertGreater(result["grid"]["cols"], 8)
		self.assertEqual(ophice._grid(), (result["grid"]["cols"], result["grid"]["rows"]))
		loadtest._clean()
		self.assertEqual(ophice._grid(), (8, 6))

	def test_areas_lie_in_spaces_and_only_the_seeds_spaces_go(self):
		# #2436: every area lies inside a space. The site's spaces are used where there is room,
		# free land gets marked spaces of the seed; clean removes those and keeps the site's.
		frappe.db.delete(ophice.AREA_DOCTYPE)
		frappe.db.delete("Ophice Space Owner")
		frappe.db.delete("Ophice Space")
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 40, "rows": 25}))
		frappe.local.ophice_grid = None
		own = frappe.get_doc(
			{"doctype": "Ophice Space", "space_name": "Team room", "space_type": "Office", "x": 0, "y": 0, "width": 8, "height": 6}
		).insert(ignore_permissions=True)
		loadtest._seed(areas=30, chips=0, viewer=False)
		areas = frappe.get_all(ophice.AREA_DOCTYPE, filters={"name": ("in", loadtest._state()["areas"])}, fields=["space"])
		self.assertEqual(len(areas), 30)
		self.assertTrue(all(a.space for a in areas))
		self.assertIn(own.name, {a.space for a in areas})
		seeded = loadtest._state()["spaces"]
		self.assertTrue(seeded)
		# A real area drawn into a seed space during the run keeps that space.
		frappe.get_doc(
			{"doctype": ophice.AREA_DOCTYPE, "title": "Real room", "kind": "Meeting", "x": 14, "y": 23, "width": 1, "height": 1}
		).insert(ignore_permissions=True)
		real_space = frappe.db.get_value(ophice.AREA_DOCTYPE, {"title": "Real room"}, "space")
		self.assertIn(real_space, seeded)
		result = loadtest._clean()
		self.assertEqual(len(result["spaces_kept"]), 1)
		self.assertEqual(sorted(frappe.get_all("Ophice Space", pluck="name")), sorted([own.name, real_space]))

	def test_planned_spaces_take_no_areas(self):
		# Areas in a planned space aren't on the map yet: the seed leaves its land alone.
		frappe.db.delete(ophice.AREA_DOCTYPE)
		frappe.db.delete("Ophice Space Owner")
		frappe.db.delete("Ophice Space")
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": 40, "rows": 25}))
		frappe.local.ophice_grid = None
		planned = frappe.get_doc(
			{
				"doctype": "Ophice Space", "space_name": "Next year", "space_type": "Office",
				"x": 0, "y": 0, "width": 8, "height": 6, "start_date": frappe.utils.add_days(frappe.utils.today(), 30),
			}
		).insert(ignore_permissions=True)
		loadtest._seed(areas=10, chips=0, viewer=False)
		self.assertFalse(frappe.db.exists(ophice.AREA_DOCTYPE, {"space": planned.name}))

	def test_second_seed_is_refused(self):
		loadtest._seed(areas=1, chips=0, viewer=False)
		self.assertRaises(frappe.ValidationError, loadtest._seed, areas=1, chips=0, viewer=False)

	def _walk(self, view):
		loadtest._seed(areas=0, chips=2, viewer=False)
		# The viewer's map shows these regions (#2432: moves reach only maps that show them).
		ophice._store_view(loadtest.VIEWER, view)
		calls = []

		def publish(event=None, message=None, room=None, user=None, after_commit=False):
			calls.append((event, message))

		try:
			with patch.object(frappe, "publish_realtime", publish):
				result = loadtest._move(loadtest._state()["chips"], 0.01, 0.0)
		finally:
			frappe.cache.hdel(ophice.VIEW_CACHE_KEY, loadtest.VIEWER)
		return result, calls

	def test_chips_walk_through_move(self):
		result, calls = self._walk((0, 0, 99, 99))
		moved = [message["user"] for event, message in calls if event == ophice.EVENT_MOVE]
		self.assertTrue(set(loadtest._state()["chips"]) <= set(moved))
		self.assertGreater(result["moves_per_s"], 0)
		# Its map shows the whole world: it gets every move.
		self.assertEqual(result["published_per_s"], result["received_per_browser_per_s"])
		self.assertEqual(frappe.session.user, "Administrator")

	def test_counting_accepts_frappes_own_publish(self):
		# frappe.publish_realtime is a *args, **kwargs pass-through to frappe.realtime: not a hidden wrapper.
		sent = []
		original, counting = loadtest._count_publish(sent)
		with patch("frappe.realtime.publish_realtime"):
			counting("ophice_move", {"user": "x"}, user="lt-viewer@loadtest.invalid", after_commit=False)
		self.assertEqual(sent, [{"event": "ophice_move", "room": None, "user": "lt-viewer@loadtest.invalid"}])

	def test_moves_far_away_do_not_reach_the_viewer(self):
		result, calls = self._walk((90, 90, 99, 99))
		self.assertGreater(result["moves_per_s"], 0)
		self.assertEqual(result["received_per_browser_per_s"], 0)

	def test_refused_on_a_production_site(self):
		with patch.dict(frappe.conf, {"developer_mode": 0, "allow_tests": 0}), patch.dict(frappe.flags, {"in_test": False}):
			self.assertRaises(frappe.ValidationError, loadtest._seed, areas=1, chips=0, viewer=False)
		self.assertIsNone(loadtest._state())

	def test_user_comes_back_when_a_move_fails(self):
		loadtest._seed(areas=0, chips=1, viewer=False)
		with patch.object(ophice, "move", side_effect=RuntimeError), self.assertRaises(RuntimeError):
			loadtest._move_round(loadtest._state()["chips"], loadtest.random.Random(1), 10, 10)
		self.assertEqual(frappe.session.user, "Administrator")

	def test_counting_reads_positional_arguments(self):
		sent = []

		def fake(event=None, message=None, room=None, user=None, after_commit=False):
			return None

		with patch.object(frappe, "publish_realtime", fake):
			_original, counting = loadtest._count_publish(sent)
			counting("ev", {}, "room-1", "u@x", after_commit=False)
			counting("ev", {}, user="v@x")
		self.assertEqual(sent, [{"event": "ev", "room": "room-1", "user": "u@x"}, {"event": "ev", "room": None, "user": "v@x"}])

	def test_counting_refuses_a_hidden_signature(self):
		with patch.object(frappe, "publish_realtime", lambda *args, **kwargs: None):
			self.assertRaises(RuntimeError, loadtest._count_publish, [])

	def test_moves_are_counted_per_receiver(self):
		sent = [{"room": None, "user": None}, {"room": "x", "user": None}, {"room": None, "user": loadtest.VIEWER}]
		self.assertEqual(loadtest._received_by_viewer(sent), 2)
