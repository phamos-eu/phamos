# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Ophice load test (phamos/phamos#2430): fill a site to the budget of #2421, measure, clean up.

The budget (#2421 Decision 2): 200 people online, 500 areas, 50 boards, 60 fps, map visible
under 2 s. Every v2 change is measured before and after with the same three commands:

	bench --site dev.localhost execute phamos.ophice.loadtest.seed
	bench --site dev.localhost execute phamos.ophice.loadtest.measure
	bench --site dev.localhost execute phamos.ophice.loadtest.clean

`ophice_frontend/loadtest/run.sh` runs all of it, plus the browser part, and appends a row to
`ophice_frontend/loadtest/results.md`.

What the seed makes, all of it marked and removed again by `clean`:
- areas: "Ophice Area" records titled "LT …"; their names are kept in a site default the script
  owns (STATE_KEY), and `clean` deletes only areas that are in that list AND carry the prefix;
- spaces (#2436, every area lies inside one): areas go into the site's live spaces where there is
  room (on a dev site that may be someone's Personal or Team space), and into marked "LT space …"
  Office spaces on free land; `clean` deletes only those, and keeps one a real area was drawn into;
- chips: presence entries (Redis only, never the database) of fake users "lt-chip-…@loadtest.invalid";
  without movement they drop off the map after PRESENCE_TTL, like real chips;
- a viewer: a System User "lt-viewer@loadtest.invalid" that the server and browser measurements
  look through, with a session for the browser (no password);
- boards: skipped until board areas exist (#2419).

The grid is grown for the run only when the areas don't fit; `clean` restores the stored size.

Seed and clean save site defaults, and Frappe clears the site's cache when a site default changes:
every real chip drops off the map until its next heartbeat (about 10 s), as with set_grid.

Only on a site with developer_mode or allow_tests (or inside the tests): the module ships with the app, and a seed on a
production site would put 500 spaces on everyone's map.
"""

import inspect
import json
import random
import statistics
import time
from unittest.mock import patch

import frappe

from phamos.api import ophice
from phamos.api import ophice_spaces
from phamos.api.ophice_dates import is_live

STATE_KEY = "phamos_ophice_loadtest"
PREFIX = "LT "
DOMAIN = "@loadtest.invalid"
VIEWER = f"lt-viewer{DOMAIN}"
# The smallest role that makes a System User (Ophice is for System Users only).
VIEWER_ROLE = "Desk User"

AREAS = 500
CHIPS = 200
BOARDS = 50

# Each area is AREA_W x AREA_H tiles in a slot one tile wider and taller, so they don't touch.
AREA_W, AREA_H = 3, 2
SLOT_W, SLOT_H = AREA_W + 1, AREA_H + 1
# Free land is taken in blocks of 4 x 4 slots, one marked space each (#2436).
BLOCK_W, BLOCK_H = 4 * SLOT_W, 4 * SLOT_H


def _chip_user(i):
	return f"lt-chip-{i:03d}{DOMAIN}"


def _state():
	raw = frappe.db.get_value("DefaultValue", {"parent": "__default", "defkey": STATE_KEY}, "defvalue")
	try:
		data = json.loads(raw or "null")
	except (TypeError, ValueError):
		data = None
	return data if isinstance(data, dict) else None


def _save_state(state):
	frappe.db.set_default(STATE_KEY, json.dumps(state, separators=(",", ":")))


def _raw_grid():
	return frappe.db.get_value("DefaultValue", {"parent": "__default", "defkey": ophice.GRID_KEY}, "defvalue")


def _box(x, y, w, h):
	return frappe._dict(x=x, y=y, width=w, height=h)


def _layout(cols, rows, taken, spaces):
	"""Where areas go: [(x, y, block, space)], block by block, row by row.

	Areas lie inside a space (#2436). A slot inside one of the site's live `spaces` carries that
	space's name (block None); a block of free land (overlapping no space that holds land, planned
	ones too) becomes a marked space of the seed, and its slots carry the block (x, y, w, h).
	Planned spaces take no slots: their areas aren't on the map yet. Slots overlapping a `taken`
	area are skipped."""
	slots = []
	for by in range(0, rows, BLOCK_H):
		for bx in range(0, cols, BLOCK_W):
			block = (bx, by, min(BLOCK_W, cols - bx), min(BLOCK_H, rows - by))
			free = not any(ophice_spaces.overlap(_box(*block), s) for s in spaces)
			for y in range(by, by + block[3] - AREA_H + 1, SLOT_H):
				for x in range(bx, bx + block[2] - AREA_W + 1, SLOT_W):
					area = _box(x, y, AREA_W, AREA_H)
					if any(ophice_spaces.overlap(area, t) for t in taken):
						continue
					if free:
						slots.append((x, y, block, None))
						continue
					home = next((s for s in spaces if is_live(s) and ophice_spaces.inside(area, s)), None)
					if home:
						slots.append((x, y, None, home.name))
	return slots


def _grid_for(count, taken, spaces):
	"""The current grid if `count` areas fit, else the smallest step up to the largest grid."""
	cols, rows = ophice._grid()
	(_cmin, cmax), (_rmin, rmax) = ophice.GRID_LIMITS
	while len(_layout(cols, rows, taken, spaces)) < count and (cols < cmax or rows < rmax):
		cols, rows = min(cmax, cols + 10), min(rmax, rows + 10)
	return cols, rows


def _require_test_site():
	if not (frappe.conf.developer_mode or frappe.conf.allow_tests or frappe.flags.in_test):
		frappe.throw("The Ophice load test only runs on a site with developer_mode or allow_tests.")


def _seed(areas=AREAS, chips=CHIPS, boards=BOARDS, viewer=True):
	"""Create the marked load-test data; no commit (the tests rely on rollback)."""
	_require_test_site()
	if _state():
		frappe.throw("A load-test seed is still on this site. Run phamos.ophice.loadtest.clean first.")
	areas, chips = int(areas), int(chips)
	taken = frappe.get_all(ophice.AREA_DOCTYPE, fields=["x", "y", "width", "height"])
	spaces = ophice_spaces.land_spaces()
	state = {"grid": _raw_grid(), "areas": [], "spaces": [], "chips": [], "viewer": None, "seeded": time.time()}
	# Saved now and again below: a second seed is refused from here on. A failing seed rolls its
	# database writes back as a whole (bench execute commits only at the end).
	_save_state(state)

	cols, rows = _grid_for(areas, taken, spaces)
	if (cols, rows) != ophice._grid():
		frappe.db.set_default(ophice.GRID_KEY, json.dumps({"cols": cols, "rows": rows}, separators=(",", ":")))
		frappe.local.ophice_grid = None
		state["grid_changed"] = True

	blocks = {}
	for i, (x, y, block, home) in enumerate(_layout(cols, rows, taken, spaces)[:areas]):
		if block and block not in blocks:
			space = frappe.get_doc(
				{
					"doctype": ophice_spaces.SPACE_DOCTYPE,
					"space_name": f"{PREFIX}space {len(blocks) + 1:03d}",
					"space_type": "Office",
					"x": block[0],
					"y": block[1],
					"width": block[2],
					"height": block[3],
				}
			).insert(ignore_permissions=True)
			blocks[block] = space.name
			state["spaces"].append(space.name)
		doc = frappe.get_doc(
			{
				"doctype": ophice.AREA_DOCTYPE,
				"title": f"{PREFIX}{i + 1:03d}",
				"kind": "Meeting",
				"x": x,
				"y": y,
				"width": AREA_W,
				"height": AREA_H,
				"color_hue": (i * 37) % 360,
				"chat_mode": "Not saved",
				# The seed's own space, or the site's space the slot lies in.
				"space": blocks[block] if block else home,
			}
		).insert(ignore_permissions=True)
		state["areas"].append(doc.name)

	if viewer:
		state["viewer"] = _make_viewer()
	state["chips"] = [_chip_user(i + 1) for i in range(chips)]
	# Saving a site default clears the site's cache, presence included: the chips go in last.
	_save_state(state)

	rng = random.Random(2430)
	now = time.time()
	for i, user in enumerate(state["chips"]):
		chip = {
			"user": user,
			"full_name": f"{PREFIX}Chip {i + 1:03d}",
			"user_image": "",
			"status": None,
			"x": round(rng.uniform(0, cols - 1), 2),
			"y": round(rng.uniform(0, rows - 1), 2),
		}
		frappe.cache.hset(ophice.PRESENCE_CACHE_KEY, user, {**chip, "ts": now})

	return {
		"areas": len(state["areas"]),
		"chips": len(state["chips"]),
		# Board areas come with #2419; until then there is nothing to seed.
		"boards": 0,
		"boards_note": f"{int(boards)} boards skipped: board areas don't exist yet (#2419)",
		"grid": {"cols": cols, "rows": rows},
	}


def _make_viewer():
	if not frappe.db.exists("User", VIEWER):
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": VIEWER,
				"first_name": f"{PREFIX}Viewer",
				"send_welcome_email": 0,
				"roles": [{"role": VIEWER_ROLE}],
			}
		)
		user.flags.no_welcome_mail = True
		user.insert(ignore_permissions=True)
	return VIEWER


def _clean():
	"""Remove exactly what the seed made and restore the grid; no commit."""
	state = _state() or {"areas": [], "chips": [], "viewer": None, "grid": _raw_grid()}
	removed = 0
	for name in state.get("areas") or []:
		title = frappe.db.get_value(ophice.AREA_DOCTYPE, name, "title")
		if title and title.startswith(PREFIX):
			frappe.delete_doc(ophice.AREA_DOCTYPE, name, ignore_permissions=True, force=True)
			removed += 1
	# The seed's spaces, after their areas. One a real area was drawn into during the run stays
	# (deleting it would leave that area in a space that is gone); `kept` names it.
	kept = []
	for name in state.get("spaces") or []:
		title = frappe.db.get_value(ophice_spaces.SPACE_DOCTYPE, name, "space_name")
		if not (title and title.startswith(PREFIX)):
			continue
		if frappe.db.exists(ophice.AREA_DOCTYPE, {"space": name}):
			kept.append(title)
			continue
		frappe.delete_doc(ophice_spaces.SPACE_DOCTYPE, name, ignore_permissions=True, force=True)
	chips = [c for c in state.get("chips") or [] if c.endswith(DOMAIN)]
	for user in chips:
		frappe.cache.hdel(ophice.PRESENCE_CACHE_KEY, user)
	# Also without a state: a seed that broke off may have made the viewer (its address is ours).
	if state.get("viewer") == VIEWER or frappe.db.exists("User", VIEWER):
		_drop_viewer()
	if state.get("grid_changed"):
		if state.get("grid"):
			frappe.db.set_default(ophice.GRID_KEY, state["grid"])
		else:
			frappe.defaults.clear_default(key=ophice.GRID_KEY, parent="__default")
		frappe.local.ophice_grid = None
	frappe.defaults.clear_default(key=STATE_KEY, parent="__default")
	result = {"areas_removed": removed, "chips_removed": len(chips), "grid": ophice._grid()}
	if kept:
		result["spaces_kept"] = kept
	return result


def _drop_viewer():
	frappe.cache.hdel(ophice.PRESENCE_CACHE_KEY, VIEWER)
	frappe.cache.hdel(ophice.VIEW_CACHE_KEY, VIEWER)
	# Sessions is a plain table, not a DocType.
	for (sid,) in frappe.db.sql("select sid from `tabSessions` where user=%s", VIEWER):
		frappe.cache.hdel("session", sid)
	frappe.db.sql("delete from `tabSessions` where user=%s", VIEWER)
	if frappe.db.exists("DocType", "Raven User"):
		for name in frappe.get_all("Raven User", filters={"user": VIEWER}, pluck="name"):
			frappe.delete_doc("Raven User", name, ignore_permissions=True, force=True)
	for name in frappe.get_all("Contact", filters={"email_id": VIEWER}, pluck="name"):
		frappe.delete_doc("Contact", name, ignore_permissions=True, force=True)
	if frappe.db.exists("User", VIEWER):
		frappe.delete_doc("User", VIEWER, ignore_permissions=True, force=True)
	frappe.db.delete("DefaultValue", {"parent": VIEWER})


def seed(areas=AREAS, chips=CHIPS, boards=BOARDS):
	"""bench execute phamos.ophice.loadtest.seed: fill the site to the budget."""
	result = _seed(areas=areas, chips=chips, boards=boards)
	frappe.db.commit()  # nosemgrep: a command-line script, never called by the tests
	return result


def clean():
	"""bench execute phamos.ophice.loadtest.clean: remove every load-test record."""
	result = _clean()
	frappe.db.commit()  # nosemgrep: a command-line script, never called by the tests
	return result


def session():
	"""A browser session (sid) for the viewer, so the browser test needs no password.

	Written like frappe.sessions.Session.start does, which needs a web request; `clean` ends it."""
	_require_test_site()
	state = _state()
	if not state or state.get("viewer") != VIEWER:
		frappe.throw("Seed first: phamos.ophice.loadtest.seed")
	sid = frappe.generate_hash()
	data = frappe._dict(
		{
			"user": VIEWER,
			"sid": sid,
			"data": frappe._dict(
				{
					"user": VIEWER,
					"session_ip": "127.0.0.1",
					"last_updated": frappe.utils.now(),
					"creation": frappe.utils.now(),
					"session_expiry": "06:00:00",
					"full_name": f"{PREFIX}Viewer",
					"user_type": "System User",
				}
			),
		}
	)
	frappe.db.sql(
		"insert into `tabSessions` (sessiondata, user, lastupdate, sid, status) values (%s, %s, %s, %s, 'Active')",
		(str(data["data"]), VIEWER, frappe.utils.now(), sid),
	)
	frappe.cache.hset("session", sid, data)
	frappe.db.commit()  # nosemgrep: a command-line script, never called by the tests
	return sid


def _timed(fn, runs):
	times, result = [], None
	for _ in range(runs):
		start = time.perf_counter()
		result = fn()
		times.append((time.perf_counter() - start) * 1000)
	return round(statistics.median(times), 1), round(len(frappe.as_json(result)) / 1024, 1), result


def _move_round(chips, rng, cols, rows):
	"""Every chip takes one step, through ophice.move as that user, as a walking page would.
	Returns how many moves went through (not throttled)."""
	moved = 0
	try:
		for user in chips:
			entry = frappe.cache.hget(ophice.PRESENCE_CACHE_KEY, user)
			if not isinstance(entry, dict):
				continue
			frappe.set_user(user)
			x = min(cols - 1, max(0, entry["x"] + rng.uniform(-1, 1)))
			y = min(rows - 1, max(0, entry["y"] + rng.uniform(-1, 1)))
			moved += 1 if ophice.move(x, y) else 0
	finally:
		frappe.set_user("Administrator")
	return moved


def _count_publish(sent):
	"""Wrap frappe.publish_realtime to count what goes out, and to whom (None = every System User)."""
	original = frappe.publish_realtime
	signature = inspect.signature(original)
	# frappe.publish_realtime itself only passes *args, **kwargs on to frappe.realtime: bind against
	# that one. Any other wrapper that hides the parameters would make every message look
	# site-wide: refuse to count.
	if getattr(original, "__module__", "") == "frappe" and original.__qualname__ == "publish_realtime":
		from frappe.realtime import publish_realtime as real

		signature = inspect.signature(real)
	if not {"room", "user"} <= set(signature.parameters):
		raise RuntimeError("frappe.publish_realtime hides its parameters: the load test can't count receivers")

	def counting(*args, **kwargs):
		# A call the real function would refuse raises here, before anything is counted wrongly.
		bound = signature.bind(*args, **kwargs).arguments
		sent.append({"event": bound.get("event"), "room": bound.get("room"), "user": bound.get("user")})
		return original(*args, **kwargs)

	return original, counting


def _received_by_viewer(sent):
	"""Messages the viewer's browser gets: site-wide ones, and its own (since #2432 only moves
	near its view)."""
	return sum(1 for m in sent if (m["room"] is None and m["user"] is None) or m["user"] == VIEWER)


def move(seconds=60, step_seconds=1.0):
	"""bench execute phamos.ophice.loadtest.move: every chip takes a step each second, keeping the
	seeded chips online (and moving) while the browser measurement runs."""
	state = _state()
	if not state:
		frappe.throw("Seed first: phamos.ophice.loadtest.seed")
	return _move(state["chips"], float(seconds), float(step_seconds))


def _move(chips, seconds, step_seconds):
	cols, rows = ophice._grid()
	rng = random.Random()
	sent = []
	moves = 0
	original, counting = _count_publish(sent)
	frappe.publish_realtime = counting
	start = time.time()
	try:
		# The chips are not users: move() would refuse them in _require_user. Everything after
		# that check runs as it does for a real page.
		with patch.object(ophice, "_require_user", lambda: None):
			while time.time() - start < seconds:
				tick = time.time()
				moves += _move_round(chips, rng, cols, rows)
				time.sleep(max(0.0, step_seconds - (time.time() - tick)))
	finally:
		frappe.publish_realtime = original
	elapsed = max(time.time() - start, 1e-6)
	return {
		# Moves made, messages sent for them (one per receiving map since #2432; one for all before).
		"moves_per_s": round(moves / elapsed, 1),
		"published_per_s": round(len(sent) / elapsed, 1),
		"received_per_browser_per_s": round(_received_by_viewer(sent) / elapsed, 1),
	}


def measure(runs=5, move_seconds=5, out=None):
	"""bench execute phamos.ophice.loadtest.measure: server times and sizes, seen by the viewer.

	`out`: a file path to write the numbers to as JSON (the run script reads it)."""
	state = _state()
	if not state or state.get("viewer") != VIEWER:
		frappe.throw("Seed first: phamos.ophice.loadtest.seed")
	runs = int(runs)
	frappe.set_user(VIEWER)
	space_ms, space_kb, space = _timed(ophice.get_space, runs)
	people_ms, people_kb, people = _timed(ophice.get_people, runs)
	frappe.set_user("Administrator")
	moves = _move(state["chips"], float(move_seconds), 1.0)
	result = {
		"seeded": {
			"areas": len(state["areas"]),
			"chips": len(state["chips"]),
			"boards": 0,
		},
		"grid": ophice._grid(),
		"get_space_ms": space_ms,
		"get_space_kb": space_kb,
		"get_space_areas": len(space.get("areas") or []),
		"get_space_chips": len(space.get("others") or []),
		"get_people_ms": people_ms,
		"get_people_kb": people_kb,
		"get_people_rows": len(people.get("people") or []),
		**moves,
	}
	if out:
		with open(out, "w") as f:
			json.dump(result, f, indent=1)
	return result
