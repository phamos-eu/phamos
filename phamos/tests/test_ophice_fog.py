# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt
"""Fog of war on the Ophice map (#2090): what a person has discovered."""

import json
from unittest.mock import patch

import frappe

from phamos.api import ophice
from phamos.api import ophice_access as access
from phamos.api import ophice_fog as fog
from phamos.api import ophice_search
from phamos.api import ophice_spaces

# The module, not its classes: their own tests would run here a second time.
from phamos.tests import test_ophice


class _FogBase(test_ophice.OphiceEncounterTestCase):
	"""Two people on an empty map, the fog on."""

	def setUp(self):
		super().setUp()
		frappe.db.delete(fog.FOG_DOCTYPE)
		frappe.db.set_single_value(ophice_spaces.SETTINGS_DOCTYPE, {"fog": 1, "fog_radius": 5})
		self.addCleanup(access.clear_cache)
		access.clear_cache()
		# Each arrival from where they stood last, not beamed to the start area.
		for user, x, y in ((self.A, 20, 20), (self.B, 60, 20)):
			frappe.defaults.set_user_default(ophice.POSITION_KEY, json.dumps({"x": x, "y": y}), user)
		self.grid = patch.multiple(ophice, _cols=lambda: 120, _rows=lambda: 80, _grid=lambda: (120, 80))
		self.grid.start()
		self.addCleanup(self.grid.stop)

	def _fog(self, user=None):
		if user:
			frappe.set_user(user)
		return ophice.get_space()["fog"]

	def _clear_at(self, data, x, y):
		return bool(fog.decode(data["cleared"]) & fog._bit(int(x // fog.BLOCK), int(y // fog.BLOCK)))

	def _space(self, title, x, y, width=10, height=8, owners=(), **more):
		frappe.set_user("Administrator")
		return frappe.get_doc(
			{
				"doctype": "Ophice Space",
				"space_name": title,
				"space_type": "Personal",
				"x": x,
				"y": y,
				"width": width,
				"height": height,
				"owners": [{"user": user} for user in owners],
				**more,
			}
		).insert(ignore_permissions=True)


# Only the helpers of the base class: its tests run in test_ophice.py.
for _name in [n for n in dir(test_ophice.OphiceEncounterTestCase) if n.startswith("test_")]:
	setattr(_FogBase, _name, None)


class OphiceFogTestCase(_FogBase):
	def test_off_nothing_is_sent_or_stored(self):
		frappe.db.set_single_value(ophice_spaces.SETTINGS_DOCTYPE, "fog", 0)
		self.assertIsNone(self._fog(self.A))
		self.assertFalse(fog.clear_fog([1]))
		self.assertFalse(fog.set_fog_lifted(1))
		self.assertEqual(frappe.db.count(fog.FOG_DOCTYPE), 0)

	def test_starts_clear_only_around_the_last_position(self):
		data = self._fog(self.A)
		self.assertTrue(self._clear_at(data, 20, 20))
		self.assertFalse(self._clear_at(data, 60, 20))
		self.assertEqual((data["lifted"], data["radius"]), (False, 5))

	def test_cleared_ground_stays_and_is_only_mine(self):
		self._fog(self.A)
		block = 10 * fog.BLOCK_COLS + 40  # tile 80, 20
		self.assertTrue(fog.clear_fog(json.dumps([block, -1, 99999, True])))
		fog.clear_fog([block + 1])
		mine = self._fog(self.A)
		self.assertTrue(self._clear_at(mine, 80, 20) and self._clear_at(mine, 82, 20) and self._clear_at(mine, 20, 20))
		self.assertFalse(self._clear_at(self._fog(self.B), 80, 20))
		# Nobody reads the rows, not even through the list or the form.
		self.assertFalse(frappe.has_permission(fog.FOG_DOCTYPE, "read", user=self.A))

	def test_junk_is_refused(self):
		self._fog(self.A)
		for junk in ("no json", "{}", json.dumps(list(range(fog.BLOCKS + 1)))):
			with self.assertRaises(frappe.ValidationError):
				fog.clear_fog(junk)
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			fog.clear_fog([1])

	def test_own_space_is_clear_someone_elses_is_not(self):
		self._space("Mine", 90, 50, owners=[self.A])
		data = self._fog(self.A)
		self.assertTrue(self._clear_at(data, 98, 56))
		self.assertFalse(self._clear_at(self._fog(self.B), 98, 56))

	def test_lifted_shows_all_and_records_nothing(self):
		self._fog(self.A)
		before = frappe.db.get_value(fog.FOG_DOCTYPE, {"user": self.A}, "cleared")
		self.assertTrue(fog.set_fog_lifted(1))
		self.assertFalse(fog.clear_fog([7]))
		self.assertTrue(self._fog(self.A)["lifted"])
		self.assertFalse(fog.set_fog_lifted("0"))
		self.assertFalse(self._fog(self.A)["lifted"])
		self.assertEqual(frappe.db.get_value(fog.FOG_DOCTYPE, {"user": self.A}, "cleared"), before)

	def test_who_leaves_is_forgotten(self):
		for user in (self.A, self.B):
			self._fog(user)
		frappe.set_user("Administrator")
		doc = frappe.get_doc("User", self.A)
		doc.enabled = 0
		fog_hooks = frappe.get_hooks("doc_events")["User"]
		self.assertIn("phamos.api.ophice_fog.on_user_update", fog_hooks["on_update"])
		doc.save(ignore_permissions=True)
		self.assertEqual(frappe.get_all(fog.FOG_DOCTYPE, pluck="user"), [self.B])
		self.assertIn("phamos.api.ophice_fog.on_user_trash", fog_hooks["on_trash"])
		fog.on_user_trash(frappe.get_doc("User", self.B))
		self.assertEqual(frappe.db.count(fog.FOG_DOCTYPE), 0)


class OphiceFogPeopleTestCase(_FogBase):
	"""People stay hidden until we have met (#2485)."""

	def _met(self, user):
		# Not get_space: coming in moves the chips the base class put next to each other.
		frappe.set_user(user)
		return fog.for_page(ophice_spaces.spaces())["met"]

	def _found(self, user, name):
		frappe.set_user(user)
		return {(r["type"], r.get("user") or r["name"]): r for r in ophice_search.search_map(name)}

	def test_met_once_the_chat_opened_for_both(self):
		self.assertEqual((self._met(self.A), self._met(self.B)), ([], []))
		self._open(self.A, self.B)
		self.assertEqual((self._met(self.A), self._met(self.B), self._met(self.C)), ([self.B], [self.A], []))
		# Again: nothing twice.
		self._open(self.B, self.A)
		self.assertEqual(self._met(self.A), [self.B])

	def test_off_or_lifted_nothing_is_kept(self):
		self._met(self.B)
		fog.set_fog_lifted(1)
		self._open(self.A, self.B)
		self.assertEqual((self._met(self.A), self._met(self.B)), ([self.B], []))
		frappe.db.set_single_value(ophice_spaces.SETTINGS_DOCTYPE, "fog", 0)
		frappe.db.delete(fog.FOG_DOCTYPE)
		self._open(self.A, self.B)
		self.assertEqual(frappe.db.count(fog.FOG_DOCTYPE), 0)

	def test_own_team_counts_as_met_but_is_not_stored(self):
		with patch.object(fog, "_colleagues", return_value={self.C}):
			self.assertEqual(self._met(self.A), [self.C])
		self.assertFalse(frappe.db.get_value(fog.FOG_DOCTYPE, {"user": self.A}, "met"))

	def test_search_finds_unmet_people_without_their_place(self):
		frappe.set_user(self.B)
		ophice.set_my_flag(7, 7)
		row = self._found(self.A, "ophice-b")[("person", self.B)]
		self.assertEqual((row["met"], row["presence"]), (0, "online"))
		self.assertFalse({"x", "y", "place"} & set(row))
		self.assertNotIn(("flag", self.B), self._found(self.A, "ophice-b"))
		self._open(self.A, self.B)
		found = self._found(self.A, "ophice-b")
		self.assertNotIn("met", found[("person", self.B)])
		self.assertEqual(found[("person", self.B)]["x"], 6)
		self.assertIn(("flag", self.B), found)

	def test_who_leaves_is_forgotten_by_the_others(self):
		self._open(self.A, self.B)
		fog.meet(self.A, self.C)
		fog.forget(self.B)
		self.assertEqual(self._met(self.A), [self.C])


class OphiceFogNewSpaceTestCase(_FogBase):
	"""A new space starts in fog, also on cleared ground (#2487)."""

	def setUp(self):
		super().setUp()
		# Both have cleared the ground around 80..100, 40..60.
		self.ground = fog.land({"x": 80, "y": 40, "width": 20, "height": 20})
		for user in (self.A, self.B):
			frappe.get_doc({"doctype": fog.FOG_DOCTYPE, "user": user, "cleared": fog.encode(self.ground)}).insert(
				ignore_permissions=True
			)

	def _stored(self, user, x, y):
		return self._clear_at({"cleared": frappe.db.get_value(fog.FOG_DOCTYPE, {"user": user}, "cleared")}, x, y)

	def _seen(self, x, y):
		return self._stored(self.A, x, y), self._stored(self.B, x, y)

	def test_fog_for_everyone_but_the_owners(self):
		with patch.object(fog.frappe, "publish_realtime") as publish:
			self._space("New", 84, 44, owners=[self.A])
		self.assertEqual(self._seen(88, 48), (True, False))
		# The ground beside it stays clear.
		self.assertEqual(self._seen(81, 41), (True, True))
		told = [c.kwargs["user"] for c in publish.call_args_list if c.args[0] == fog.EVENT_FOG]
		self.assertEqual(told, [self.B])

	def test_another_name_or_size_brings_no_fog_back(self):
		space = self._space("New", 84, 44, owners=[self.A])
		frappe.db.set_value(fog.FOG_DOCTYPE, {"user": self.B}, "cleared", fog.encode(self.ground))
		space.space_name = "Newer"
		space.width = 12
		space.save(ignore_permissions=True)
		self.assertEqual(self._seen(88, 48), (True, True))

	def test_moved_it_stays_clear_for_who_knew_it(self):
		space = self._space("New", 84, 44)
		frappe.db.set_value(fog.FOG_DOCTYPE, {"user": self.A}, "cleared", fog.encode(self.ground))
		space.x, space.y = 100, 10
		space.save(ignore_permissions=True)
		self.assertEqual(self._seen(104, 14), (True, False))

	def test_moved_away_and_resized_at_once_counts_as_moved(self):
		space = self._space("New", 84, 44)
		frappe.db.set_value(fog.FOG_DOCTYPE, {"user": self.A}, "cleared", fog.encode(self.ground))
		space.x, space.y, space.width = 100, 10, 12
		space.save(ignore_permissions=True)
		self.assertEqual(self._seen(104, 14), (True, False))

	def test_a_border_dragged_to_the_left_is_another_size(self):
		space = self._space("New", 84, 44, owners=[self.A])
		frappe.db.set_value(fog.FOG_DOCTYPE, {"user": self.B}, "cleared", fog.encode(self.ground))
		space.x, space.width = 82, space.width + 2
		space.save(ignore_permissions=True)
		self.assertEqual(self._seen(88, 48), (True, True))

	def test_switched_off_open_maps_hear_nothing(self):
		frappe.db.set_single_value(ophice_spaces.SETTINGS_DOCTYPE, "fog", 0)
		with patch.object(fog.frappe, "publish_realtime") as publish:
			self._space("New", 84, 44, owners=[self.A])
		self.assertEqual(self._seen(88, 48), (True, False))
		self.assertNotIn(fog.EVENT_FOG, [c.args[0] for c in publish.call_args_list])

	def test_the_team_sees_its_new_space_at_once(self):
		with patch.object(ophice_spaces, "users_of_team", return_value={self.B}) as team, patch.object(
			fog.frappe, "publish_realtime"
		) as publish:
			fog.cover(
				frappe._dict(space_type="Team", link_name="Team X", x=84, y=44, width=10, height=8, owners=[])
			)
		team.assert_called_once_with("Team X")
		# Nothing taken from the member, and their open map hears that it is home.
		self.assertEqual(self._seen(88, 48), (False, True))
		told = {c.kwargs["user"]: c.args[1] for c in publish.call_args_list if c.args[0] == fog.EVENT_FOG}
		self.assertEqual({user: (m["clear"], m.get("home")) for user, m in told.items()}, {self.A: (False, None), self.B: (True, True)})

	def test_the_daily_run_covers_only_once(self):
		self._forget_todays_run()
		today = frappe.utils.nowdate()
		space = self._space("Later", 84, 44, start_date=frappe.utils.add_days(today, 3))
		frappe.db.set_value("Ophice Space", space.name, "start_date", today)
		with patch.object(frappe.db, "after_commit") as later:
			fog.cover_starting_today()
		self.assertEqual(self._seen(88, 48), (False, False))
		# Remembered only when it is stored.
		self.assertIn(fog._remember_covered, [c.args[0] for c in later.add.call_args_list])
		fog._remember_covered()
		frappe.db.set_value(fog.FOG_DOCTYPE, {"user": self.A}, "cleared", fog.encode(self.ground))
		fog.cover_starting_today()
		self.assertEqual(self._seen(88, 48), (True, False))

	def test_the_daily_run_is_a_job_of_its_own(self):
		jobs = frappe.get_hooks("scheduler_events")["cron"]["1 0 * * *"]
		self.assertIn("phamos.api.ophice_history.publish_day", jobs)
		self.assertIn("phamos.api.ophice_fog.cover_starting_today", jobs)

	def _forget_todays_run(self):
		"""The site's own nightly run may have been there before; put its mark back afterwards."""
		key = fog._covered_key()
		had = frappe.cache.get_value(key, expires=True)
		self.addCleanup(fog._remember_covered if had else lambda: frappe.cache.delete_value(key))
		frappe.cache.delete_value(key)

	def test_planned_it_turns_up_in_fog_on_its_first_day(self):
		self._forget_todays_run()
		today = frappe.utils.nowdate()
		space = self._space("Later", 84, 44, start_date=frappe.utils.add_days(today, 3))
		self.assertEqual(self._seen(88, 48), (True, True))
		frappe.db.set_value("Ophice Space", space.name, "start_date", today)
		fog.cover_starting_today()
		self.assertEqual(self._seen(88, 48), (False, False))


class OphiceFogGuestTestCase(test_ophice._OphiceGuestBase):
	"""Guests under the fog (#2486): the page keeps what they cleared, the server only says how."""

	def setUp(self):
		super().setUp()
		frappe.db.set_single_value(ophice_spaces.SETTINGS_DOCTYPE, {"fog": 1, "fog_radius": 6})

	def test_off_there_is_no_fog(self):
		frappe.db.set_single_value(ophice_spaces.SETTINGS_DOCTYPE, "fog", 0)
		self.assertIsNone(self._enter()["fog"])

	def test_arrival_and_invited_area_are_home_and_nothing_is_stored(self):
		space = self._enter()
		self.assertEqual(space["fog"], {"radius": 6, "land": None})
		self.assertEqual([(a["title"], a["home"]) for a in space["areas"]], [("Lobby", True)])
		frappe.set_user(self.A)
		room = ophice.save_area("Room 1", "https://jitsi.example.org/Room1", 28, 18, 4, 4, kind="Customer meeting")
		self.g.invite_guest(space["me"]["user"], room)
		frappe.set_user("Guest")
		self.g.answer_invite(1)
		self.assertEqual([(a["title"], a["home"]) for a in self.g.guest_space()["areas"]], [("Lobby", True), ("Room 1", True)])
		self.assertFalse(frappe.db.exists(fog.FOG_DOCTYPE, {"user": "Guest"}))
		# A visitor has no way to the stored fog of employees.
		for method in (fog.clear_fog, fog.set_fog_lifted):
			with self.assertRaises(frappe.PermissionError):
				method(1)

	def test_the_space_they_stand_in_comes_as_a_box_without_its_name(self):
		chip = self._enter()["me"]
		row = frappe._dict(space_type="Team", space_name="Secret", x=8, y=8, width=10, height=9, start_date="", end_date="")
		with patch.object(ophice_spaces, "_space_rows", return_value=[row]):
			land = fog.for_guest(chip["x"], chip["y"])["land"]
			self.assertIsNone(fog.for_guest(30, 30)["land"])
		self.assertEqual(land, {"x": 8, "y": 8, "width": 10, "height": 9})


for _name in [n for n in dir(test_ophice._OphiceGuestBase) if n.startswith("test_")]:
	setattr(OphiceFogGuestTestCase, _name, None)
