# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Ophice (#2053): colleagues as avatar chips on a grid.

Slice 1 (#2054) keeps the user's own chip: where it stands, saved as a user default so it is
back in the same spot after a reload, in any browser. No DocType, nothing to migrate.

Positions are in tile units but not whole tiles: the grid is drawn, movement is free.

Slice 2 (#2055), presence: who has the page open lives in the Redis cache only (a hash
user → position and last heartbeat), never in the database, and no history is kept. A heartbeat
every few seconds keeps a user online; without one for PRESENCE_TTL seconds, or after leave(),
the chip is gone. Joins, moves and leaves go out over Frappe realtime to the site room, which
only System Users join, so only System Users may use Ophice.

Dummy chips for testing come from the site config, so they never appear on a site that does
not set them:

	"ophice_dummies": [{"user": "chip-buddy@example.com", "x": 24, "y": 12}]
"""

import functools
import hashlib
import html
import json
import math
import random
import re
import time
from urllib.parse import quote
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import add_to_date, escape_html, flt, get_datetime, getdate, now_datetime, strip_html, today

from phamos.api import ophice_shapes as shapes
from phamos.api import ophice_access as access
from phamos.api import calendar_access
from phamos.api import group_calendars
from phamos.api import ophice_dates
from phamos.api import ophice_fog
from phamos.api import ophice_spaces
from phamos.api import personal_checkin
from phamos.cockpits.settings import COCKPITS as _COCKPITS
from phamos.cockpits.workdays import _employee

# One shared world for everyone; the frontend draws exactly this grid.
# The walkable grid (#2089): a site value map editors can grow; these are the defaults.
COLS = 40
ROWS = 25
GRID_KEY = "phamos_ophice_grid"
GRID_LIMITS = ((5, 120), (5, 80))
EVENT_GRID = "ophice_grid"
POSITION_KEY = "phamos_ophice_position"
DUMMIES_CONF_KEY = "ophice_dummies"
MAX_DUMMIES = 10

PRESENCE_CACHE_KEY = "phamos_ophice_presence"
# Seconds without a heartbeat after which a chip counts as gone (the page beats every 10 s).
PRESENCE_TTL = 45
# Moves per user: at most this many in MOVE_WINDOW seconds (the page sends about 8 a second).
MOVE_LIMIT = 60
MOVE_WINDOW = 5

EVENT_PRESENCE = "ophice_presence"
EVENT_MOVE = "ophice_move"
EVENT_LEAVE = "ophice_leave"
EVENT_MESSAGE = "ophice_message"
# The other person's page opens the chat too when one of the two starts it (#2056).
EVENT_STARTED = "ophice_encounter_started"
EVENT_BACKGROUND = "ophice_background"

# Ophice's background image: one for everyone, any Ophice user may change it (PM, 2026-11-21).
# Stored as a global default {"url", "file"}; the previous image's File is deleted on change.
BACKGROUND_KEY = "phamos_ophice_background"
BACKGROUND_MAX_BYTES = 5 * 1024 * 1024
# Checked by opening the image, not by the file name: no SVG (scripts), no disguised files.
BACKGROUND_FORMATS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp", "GIF": "gif"}

# Encounters (#2056): two chips closer than ENCOUNTER_DISTANCE (centres, in tiles) meet. The
# server allows some slack, since positions it knows may be a few hundred ms old.
ENCOUNTER_DISTANCE = 2.0  # the pages draw a perimeter of radius 1 tile around every chip
SERVER_DISTANCE_SLACK = 1.5
ENCOUNTER_DOCTYPE = "Ophice Encounter"
MAX_MESSAGE_LENGTH = 2000
MESSAGES_SHOWN = 100

# After parting (#2057; PM, 2026-12-23): for this many seconds the two can burn the chat together;
# then it is kept in their direct messages. As long as a meeting chat's grace time.
BURN_SECONDS = 10 * 60
# A chat that could not be moved to the direct messages waits this long for the next try.
KEEP_RETRY_HOURS = 24
EVENT_BURN_NOTICE = "ophice_burn_notice"
EVENT_BURN_CANCEL = "ophice_burn_cancel"
EVENT_BURN_VOTE = "ophice_burn_vote"
EVENT_KEPT = "ophice_kept"
EVENT_BURNED = "ophice_burned"
# What pages loaded before this change listen to; goes with save_encounter and burn_if_due.
EVENT_SAVED_OLD = "ophice_saved"

# Video call on encounter (#2059): a Jitsi room per encounter, joined muted with the camera off.
# Site config: "ophice_jitsi_domain" (default meet.systemli.org), "ophice_video": 0 turns it off.
# meet.jit.si was the default until #2108: a new room there waits for a logged-in moderator, and
# embedded calls end after 5 minutes. Its links still work: they move to the site's server.
JITSI_DEFAULT_DOMAIN = "meet.systemli.org"
LEGACY_JITSI_DOMAINS = ("meet.jit.si",)


def _jitsi_domain():
	"""The site's Jitsi server: site config or the default."""
	return str(frappe.conf.get("ophice_jitsi_domain") or JITSI_DEFAULT_DOMAIN).strip().strip("/").lower()

# Meeting areas (#2060): rectangles of the grid with a fixed Jitsi meeting.
AREA_DOCTYPE = "Ophice Area"
EVENT_AREAS = "ophice_areas"
MAX_AREAS = 50
# Every area gets its own random color (PM, 2026-11-22): a hue, at least this far from the others.
AREA_HUE_GAP = 30
AREA_TITLE_LENGTH = 60
# The app icon colours of the cockpits (phamos/cockpits/settings.py), for cockpit spaces (#2076).
COCKPIT_COLORS = {route: color for route, (_prefix, color) in _COCKPITS.items()}
# Areas are drawn in half tiles (#2067).
AREA_STEP = 0.5
# Kinds of space (#2072): a meeting, or the start space where chips are beamed in.
AREA_KINDS = ("Meeting", "Start", "Guest", "Customer meeting", "Cockpit", "Phriend")
# Kinds with a meeting: whoever stops inside joins it (#2060, #2081). Guest and Customer meeting
# are also where external guests may be (#2080).
MEETING_KINDS = ("Meeting", "Guest", "Customer meeting", "Cockpit")
# Spaces whose meeting has the normal area chat (Raven batches); guest kinds have the guest chat.
AREA_CHAT_KINDS = ("Meeting", "Cockpit")
# Only one of each of these on the map.
SINGLE_KINDS = ("Start", "Guest", "Phriend")
# Coming in (#2072): first visit of the day, or back after this long. Last visit per user in Redis.
ARRIVAL_GAP_SECONDS = 5 * 60
LAST_SEEN_CACHE_KEY = "phamos_ophice_last_seen"
# Chips in the start space keep at least this distance (tiles) from each other.
START_SPOT_GAP = 1.2
# Closer than this (tiles, centres) is on top of each other: MIN_DISTANCE in Ophice.vue.
CHIP_MIN_DISTANCE = 0.8
# Area chat (#2062): what happens to what is written in an area.
CHAT_MODES = ("Saved", "Not saved", "Confidential")
EVENT_AREA_MESSAGE = "ophice_area_message"
EVENT_AREA_BATCHES = "ophice_area_batches"
# Chat batches (#2066): one per meeting; grace time after the area empties, then a Keep/Burn vote.
BATCH_DOCTYPE = "Ophice Chat Batch"
# A batch people can still write in.
RUNNING = ("Open", "Ending")
# How often a request that lost a deadlock is run again (#2453).
DEADLOCK_RETRIES = 2
BATCH_GRACE_MINUTES = 10
BATCH_VOTE_HOURS = 24
BATCHES_SHOWN = 20
# People list (#2063): everyone sees who is around; each user can hide their details.
HIDE_KEY = "phamos_ophice_hide_details"
# Cockpit spaces (#2076): stopping inside opens the cockpit, unless switched off (per user).
AUTO_COCKPIT_KEY = "phamos_ophice_no_auto_cockpit"
# The timer's menu reminds me of my timesheet timer (#2494), unless switched off (per user).
TIMER_REMINDERS_KEY = "phamos_ophice_no_timer_reminders"
RECENT_CHATS = 5
# Which cockpit someone is in (#2065): a heartbeat from every cockpit tab while it is visible.
COCKPIT_CACHE_KEY = "phamos_ophice_cockpits"
COCKPIT_TTL = 75
# The server sees moves a moment late: a chip this close to the edge still counts as inside.
AREA_SLACK = 0.5

# Status (#2053): "Be right back" or "Away" with a note and a return time, shown above the chip.
STATUS_KEY = "phamos_ophice_status"
EVENT_STATUS = "ophice_status"
STATUS_KINDS = ("brb", "away")
# "Be right back" with a return time, at most this far ahead (#2074).
BRB_MAX_HOURS = 24
STATUS_NOTE_LENGTH = 140
AWAY_MAX_DAYS = 14
# An away chip stays on the map (offline) until this long after its return time.
AWAY_GRACE_SECONDS = 3600


def check_app_permission():
	"""Ophice on the Apps screen (#2070): for the people who may use it, every System User, as
	when it was a page of the Personal Cockpit."""
	if frappe.session.user == "Guest":
		return False
	return frappe.get_cached_value("User", frappe.session.user, "user_type") == "System User"


# Who may change the map (#2071): spaces and the background. Everyone else only uses it.
MAP_EDITOR_ROLE = "Ophice Map Editor"


def can_edit_map(user=None):
	user = user or frappe.session.user
	return user == "Administrator" or MAP_EDITOR_ROLE in frappe.get_roles(user)


def _start_page_on():
	return bool(frappe.db.get_single_value("Cockpit Settings", "ophice_start_page"))


def check_start_tile_permission():
	"""Ophice's first Apps-screen tile: only while it is the start page (#2077)."""
	return check_app_permission() and _start_page_on()


def check_tile_permission():
	"""Ophice's other Apps-screen tile: while it is not the start page."""
	return check_app_permission() and not _start_page_on()


def _require_map_editor():
	_require_user()
	if not can_edit_map():
		frappe.throw(_("Only Ophice map editors can change the map."), frappe.PermissionError)


def _require_user():
	if frappe.session.user == "Guest":
		frappe.throw(_("Please log in to use Ophice."), frappe.PermissionError)
	# Realtime events reach System Users only (the site room), so nobody else could see anyone.
	if frappe.get_cached_value("User", frappe.session.user, "user_type") != "System User":
		frappe.throw(_("Ophice is only available to System Users."), frappe.PermissionError)


def _grid():
	"""(cols, rows) of the walkable grid: the stored size, else 40 x 25 (#2089)."""
	# Read from the table, not frappe.db.get_default(): its Redis cache survives test rollbacks.
	raw = frappe.db.get_value("DefaultValue", {"parent": "__default", "defkey": GRID_KEY}, "defvalue")
	try:
		data = json.loads(raw or "{}")
	except (TypeError, ValueError):
		data = {}
	if not isinstance(data, dict):
		data = {}
	(cmin, cmax), (rmin, rmax) = GRID_LIMITS
	cols = max(cmin, min(cmax, frappe.utils.cint(data.get("cols")) or COLS))
	rows = max(rmin, min(rmax, frappe.utils.cint(data.get("rows")) or ROWS))
	return cols, rows


def _cols():
	return _request_grid()[0]


def _rows():
	return _request_grid()[1]


def _request_grid():
	"""The grid size, read once per request: move and heartbeat (several a second per walking
	user) would otherwise read it from the database twice on every call."""
	# Only inside a web request: frappe.local lives as long as the request there. Elsewhere (jobs,
	# tests) it can outlive a rollback, so the value is read fresh.
	request = getattr(frappe.local, "request", None)
	if request is None:
		return _grid()
	cached = getattr(frappe.local, "ophice_grid", None)
	if cached is None or cached[0] is not request:
		cached = frappe.local.ophice_grid = (request, _grid())
	return cached[1]


def _retry_deadlock(fn):
	"""Run a request again when MariaDB picked it as the victim of a deadlock (#2453). By then its
	whole transaction is undone, so the second run starts from scratch. Only for whitelisted
	functions that do all their work in this one transaction. Raven's own push and realtime events
	of a new message are not undone: nothing after the message insert may take a lock."""

	@functools.wraps(fn)
	def wrapper(*args, **kwargs):
		for _attempt in range(DEADLOCK_RETRIES):
			try:
				return fn(*args, **kwargs)
			except frappe.QueryDeadlockError:
				# Also drops queued realtime events and releases the named locks (_lock_pair).
				frappe.db.rollback()
		return fn(*args, **kwargs)

	return wrapper


@frappe.whitelist(methods=["POST"])
def set_grid(cols, rows):
	"""Grow or shrink the walkable grid, for everyone (map editors only, #2089). Shrinking is
	refused while a space would end up outside; chips are moved onto the grid as they arrive."""
	_require_map_editor()
	(cmin, cmax), (rmin, rmax) = GRID_LIMITS
	cols = max(cmin, min(cmax, frappe.utils.cint(cols)))
	rows = max(rmin, min(rmax, frappe.utils.cint(rows)))
	for area in _land_areas():
		if area.x + area.width > cols + 1e-9 or area.y + area.height > rows + 1e-9:
			frappe.throw(
				_("The space {0} would be cut off. Move or shrink it first.").format(area.title),
				title=_("Grid too small"),
			)
	for space in ophice_spaces.land_spaces():
		if space.x + space.width > cols + ophice_spaces.EPS or space.y + space.height > rows + ophice_spaces.EPS:
			frappe.throw(
				_("The space {0} would be cut off. Move or shrink it first.").format(space.space_name),
				title=_("Grid too small"),
			)
	_store_grid(cols, rows)
	return {"cols": cols, "rows": rows}


def _store_grid(cols, rows, after_commit=False):
	"""Store the grid size and tell every map (also when a claimed space grows it, #2437: then
	only after commit, so a failed claim doesn't show a bigger grid)."""
	frappe.db.set_default(GRID_KEY, json.dumps({"cols": cols, "rows": rows}, separators=(",", ":")))
	frappe.local.ophice_grid = None
	frappe.publish_realtime(
		EVENT_GRID, {"cols": cols, "rows": rows, "by": frappe.session.user}, after_commit=after_commit
	)


def _clamp(value, cells):
	"""A float inside 0..cells-1, two decimals; anything that is not a finite number counts as 0."""
	try:
		value = float(value)
	except (TypeError, ValueError):
		value = 0.0
	if not math.isfinite(value):
		value = 0.0
	return round(max(0.0, min(cells - 1.0, value)), 2)


def _spawn():
	return {"x": float(_cols() // 2), "y": float(_rows() // 2)}


def _stored_position():
	raw = frappe.defaults.get_user_default(POSITION_KEY)
	if not raw:
		return None
	try:
		data = json.loads(raw)
	except (TypeError, ValueError):
		return None
	if not isinstance(data, dict):
		return None
	return {"x": _clamp(data.get("x"), _cols()), "y": _clamp(data.get("y"), _rows())}


def _chip(user, position):
	full_name, user_image = frappe.db.get_value("User", user, ["full_name", "user_image"]) or ("", "")
	return {
		**position,
		"user": user,
		"full_name": full_name or user,
		"user_image": user_image or "",
		"status": _status_of(user),
	}


def _dummies(me):
	"""Test chips from the site config: existing, enabled users other than me."""
	entries = frappe.conf.get(DUMMIES_CONF_KEY) or []
	if not isinstance(entries, list):
		return []
	chips = []
	for entry in entries[:MAX_DUMMIES]:
		if not isinstance(entry, dict):
			continue
		user = entry.get("user")
		if not isinstance(user, str) or user == me or not frappe.db.get_value("User", user, "enabled"):
			continue
		chips.append(_chip(user, {"x": _clamp(entry.get("x"), _cols()), "y": _clamp(entry.get("y"), _rows()), "dummy": True}))
	return chips


def _online(exclude=None):
	"""Chips of users with a recent heartbeat; stale entries are dropped on the way."""
	now = time.time()
	chips = []
	for user, entry in (frappe.cache.hgetall(PRESENCE_CACHE_KEY) or {}).items():
		user = frappe.safe_decode(user)
		if not isinstance(entry, dict) or now - entry.get("ts", 0) > PRESENCE_TTL:
			frappe.cache.hdel(PRESENCE_CACHE_KEY, user)
			continue
		if user != exclude:
			chips.append({k: v for k, v in entry.items() if k != "ts"})
	return chips


def _publish(event, message):
	# No user and no room: the site room, i.e. every System User's open cockpit tab.
	frappe.publish_realtime(event, message, after_commit=False)


# --- Regions (#2432): the map is cut into REGION_SIZE × REGION_SIZE tiles. Every open map tells the
# server which tiles it shows (its view); get_space and get_regions send only the areas and chips of
# those regions plus REGION_MARGIN around them, and moves and presence reach only the maps that show
# them. Frappe's Socket.IO server has no handler for joining app-defined rooms (and its task rooms
# take anyone, guests included), so the views are kept here and each message goes to its users.

REGION_SIZE = 20
REGION_MARGIN = 1
VIEW_CACHE_KEY = "phamos_ophice_views"
# A view the page has not refreshed for this long belongs to a closed tab: dropped on the next read.
# The heartbeat refreshes it.
VIEW_TTL = 5 * 60
# Spaces every map gets wherever it looks: the start space (arrivals beam in there), the guest
# space and Phriend's place (found by kind), and the cockpit spaces (which cockpits are placed).
GLOBAL_AREA_KINDS = ("Start", "Guest", "Phriend", "Cockpit")


def _region_of(x, y):
	return int(max(0.0, x) // REGION_SIZE), int(max(0.0, y) // REGION_SIZE)


def _regions_around(x0, y0, x1, y1):
	"""The regions covering the tiles x0..x1, y0..y1, plus REGION_MARGIN around, inside the grid:
	(rx0, ry0, rx1, ry1), both ends included."""
	last_x, last_y = (_cols() - 1) // REGION_SIZE, (_rows() - 1) // REGION_SIZE
	rx0, ry0 = _region_of(x0, y0)
	rx1, ry1 = _region_of(x1, y1)
	return (
		min(last_x, max(0, rx0 - REGION_MARGIN)),
		min(last_y, max(0, ry0 - REGION_MARGIN)),
		min(last_x, rx1 + REGION_MARGIN),
		min(last_y, ry1 + REGION_MARGIN),
	)


def _parse_view(view):
	"""The regions of a view the page sent: {x0, y0, x1, y1} in tiles (a dict or JSON). None when
	missing or broken, so the caller falls back to the regions around the chip."""
	if isinstance(view, str):
		try:
			view = json.loads(view)
		except ValueError:
			return None
	if not isinstance(view, dict):
		return None
	try:
		x0, y0, x1, y1 = (float(view[k]) for k in ("x0", "y0", "x1", "y1"))
	except (KeyError, TypeError, ValueError):
		return None
	if not all(math.isfinite(v) for v in (x0, y0, x1, y1)) or x1 < x0 or y1 < y0:
		return None
	return _regions_around(x0, y0, x1, y1)


def _covers(rect, x, y):
	rx, ry = _region_of(x, y)
	return rect[0] <= rx <= rect[2] and rect[1] <= ry <= rect[3]


def _area_near(rect, area):
	"""The area's box overlaps the regions, or it is one every map needs."""
	if area.kind in GLOBAL_AREA_KINDS:
		return True
	left, top = rect[0] * REGION_SIZE, rect[1] * REGION_SIZE
	right, bottom = (rect[2] + 1) * REGION_SIZE, (rect[3] + 1) * REGION_SIZE
	ax, ay = flt(area.x), flt(area.y)
	return ax < right and ax + flt(area.width) > left and ay < bottom and ay + flt(area.height) > top


def _store_view(user, rect):
	frappe.cache.hset(VIEW_CACHE_KEY, user, {"rect": list(rect), "ts": time.time()})


def _viewers():
	"""{user: regions} of every open map; views of closed tabs are dropped on the way."""
	now = time.time()
	viewers = {}
	for user, entry in (frappe.cache.hgetall(VIEW_CACHE_KEY) or {}).items():
		user = frappe.safe_decode(user)
		rect = entry.get("rect") if isinstance(entry, dict) else None
		if not isinstance(rect, list) or len(rect) != 4 or now - entry.get("ts", 0) > VIEW_TTL:
			frappe.cache.hdel(VIEW_CACHE_KEY, user)
			continue
		viewers[user] = tuple(rect)
	return viewers


def _publish_presence(chip):
	"""A chip joined or is still here: to every map that shows its spot (not its own). Inside a
	closed area only to the people who may enter it (#2442)."""
	closed = access.closed_areas()
	for viewer, rect in _viewers().items():
		if (
			viewer != chip["user"]
			and _covers(rect, chip["x"], chip["y"])
			and access.sees_spot(chip["x"], chip["y"], viewer, closed)
		):
			frappe.publish_realtime(EVENT_PRESENCE, chip, user=viewer, after_commit=False)


def _publish_move(message, old, chip):
	"""A chip moved from `old` (x, y) to the spot in `message`.

	Maps that showed the old spot get the move: also the step out of their regions, after which
	they drop the chip. Maps that only show the new spot have not had the chip yet: they get it
	whole, as a presence, and its moves from then on. A step across a region border so reaches
	the maps of both regions.

	Inside a closed area (#2442) the chip is only for the people who may enter it: whoever saw it
	outside gets `gone` when it steps in, and it turns up for them when it steps out again.
	"""
	closed = access.closed_areas()
	for viewer, rect in _viewers().items():
		if viewer == message["user"]:
			continue
		covers_new = _covers(rect, message["x"], message["y"])
		saw_old = _covers(rect, *old) and (not closed or access.sees_spot(old[0], old[1], viewer, closed))
		if not saw_old and not covers_new:
			continue
		sees_new = not closed or access.sees_spot(message["x"], message["y"], viewer, closed)
		if saw_old:
			frappe.publish_realtime(
				EVENT_MOVE, message if sees_new else {"user": message["user"], "gone": 1}, user=viewer, after_commit=False
			)
		elif sees_new:
			arrival = {**chip, "x": message["x"], "y": message["y"]}
			if message.get("beam"):
				arrival["beam"] = True
			frappe.publish_realtime(EVENT_PRESENCE, arrival, user=viewer, after_commit=False)


def _chips_near(rect, user):
	"""The other chips in these regions: online ones and the away chips of closed pages."""
	dummies = _dummies(user)
	dummy_users = {d["user"] for d in dummies}
	online = [c for c in _online(exclude=user) if c["user"] not in dummy_users]
	present = dummy_users | {c["user"] for c in online} | {user}
	chips = dummies + online + [c for c in _away_offline() if c["user"] not in present]
	closed = access.closed_areas()
	# Nobody inside an area closed to me (#2442).
	return [c for c in chips if _covers(rect, c["x"], c["y"]) and access.sees_spot(c["x"], c["y"], user, closed)]


def _areas_near(rect, user=None):
	return [a for a in _public_areas(user) if _area_near(rect, a)]


def _throttled():
	"""True when this user sent more than MOVE_LIMIT moves in the current window."""
	# incrby/expire are plain redis calls: the key needs the site prefix itself.
	key = frappe.cache.make_key(f"phamos_ophice_moves:{frappe.session.user}")
	count = frappe.cache.incrby(key, 1)
	if count == 1:
		frappe.cache.expire(key, MOVE_WINDOW)
	return count > MOVE_LIMIT


# --- Coming in (#2072): the chip is beamed in at the start space.


def _last_seen(user):
	try:
		return float(frappe.cache.hget(LAST_SEEN_CACHE_KEY, user) or 0)
	except (TypeError, ValueError):
		return 0.0


def _touch(user):
	frappe.cache.hset(LAST_SEEN_CACHE_KEY, user, time.time())


def _arriving(user):
	"""First visit of the day, or back after more than ARRIVAL_GAP_SECONDS: a reload or a short
	connection loss is not an arrival, so nobody drops out of a meeting."""
	seen = _last_seen(user)
	if not seen or time.time() - seen > ARRIVAL_GAP_SECONDS:
		return True
	zone = ZoneInfo(frappe.utils.get_system_timezone())
	return datetime.fromtimestamp(seen, zone).date() != datetime.now(zone).date()


def _start_space():
	return next((a for a in _areas() if a.kind == "Start"), None)


def _start_spot(user):
	"""A free spot in the start space (not on top of anyone), or the middle of the map without one."""
	start = _start_space()
	if not start:
		return _spawn()
	return _free_spot(start, user)


def _free_spot(start, user):
	"""A free spot inside an area (not on top of anyone), or its middle when it is full (#2072, #2082)."""
	taken = [(c["x"], c["y"]) for c in _online(exclude=user)]
	spots = []
	y = start.y
	while y + 1 <= start.y + start.height + 1e-9:
		x = start.x
		while x + 1 <= start.x + start.width + 1e-9:
			if shapes.contains(start, x + 0.5, y + 0.5) and all(
				math.hypot(x - tx, y - ty) >= START_SPOT_GAP for tx, ty in taken
			):
				spots.append({"x": float(x), "y": float(y)})
			x += 1
		y += 1
	if spots:
		return random.choice(spots)
	# Too small or full: the middle of it (chips are drawn one tile wide), moved into the shape
	# when the middle lies outside (an L-shaped polygon, #2144).
	mx, my = shapes.nearest_inside(start, start.x + start.width / 2, start.y + start.height / 2)
	return {"x": _clamp(mx - 0.5, _cols()), "y": _clamp(my - 0.5, _rows())}


def _clear_spot(position, user):
	"""This spot, or the nearest free one around it when someone else stands on it (#2160).

	Back after a reload, my chip lands where it stood; someone may have walked there meanwhile.
	On top of each other, the two chats and calls kept reopening.
	"""
	taken = [(c["x"], c["y"]) for c in _online(exclude=user)]
	if all(math.hypot(position["x"] - tx, position["y"] - ty) >= CHIP_MIN_DISTANCE for tx, ty in taken):
		return position
	areas = _areas()

	def area_at(x, y):
		cx, cy = x + 0.5, y + 0.5
		return next((a.name for a in areas if a.x <= cx < a.x + a.width and a.y <= cy < a.y + a.height), None)

	# Stay in the space I was in (or outside all of them): a free spot must not put me into a
	# meeting or cockpit space I did not walk into.
	home = area_at(position["x"], position["y"])
	max_x, max_y = _cols() - 1, _rows() - 1
	for radius in range(1, 6):
		ring = [
			(dx, dy)
			for dx in range(-radius, radius + 1)
			for dy in range(-radius, radius + 1)
			if max(abs(dx), abs(dy)) == radius
		]
		for dx, dy in sorted(ring, key=lambda d: math.hypot(*d)):
			x, y = position["x"] + dx, position["y"] + dy
			if (
				0 <= x <= max_x
				and 0 <= y <= max_y
				and area_at(x, y) == home
				and all(math.hypot(x - tx, y - ty) >= START_SPOT_GAP for tx, ty in taken)
			):
				return {"x": float(x), "y": float(y)}
	# Crowded all around: stay; walking away is always possible on the page.
	return position


def _beam_key(user):
	return f"phamos_ophice_beam:{user}"


def _present(user):
	"""My chip is on the map right now (a recent heartbeat, e.g. from another tab)."""
	entry = frappe.cache.hget(PRESENCE_CACHE_KEY, user)
	return isinstance(entry, dict) and time.time() - entry.get("ts", 0) <= PRESENCE_TTL


@frappe.whitelist()
def get_space(view=None):
	"""The grid size, my chip (where it stands, or the spawn), and the areas and other chips near
	my view (#2432).

	`view`: the tiles the page shows, {x0, y0, x1, y1}. Without it (the page does not know its view
	before it knows where my chip stands) the regions around my chip; the page sends its real view
	with get_regions once the map is drawn.
	"""
	_require_user()
	user = frappe.session.user
	arriving = _arriving(user)
	# Spaces read once for "where may I build / move" below (#2437).
	space_rows = ophice_spaces.spaces()
	# The fog (#2090), before the stored position changes: its first clear ground is around it.
	fog = ophice_fog.for_page(space_rows)
	if arriving:
		# Came in: the chip lands in the start space.
		position = _start_spot(user)
	else:
		stored = _stored_position() or _spawn()
		position = _clear_spot(stored, user)
	# Never inside an area closed to me (#2442): it may have closed since I stood there.
	spot = access.stop_at_edge(user, None, (position["x"], position["y"]), _cols(), _rows())
	position = {"x": spot[0], "y": spot[1]}
	if arriving or position != _stored_position():
		frappe.defaults.set_user_default(POSITION_KEY, json.dumps(position, separators=(",", ":")))
	# Every re-join beams in (PM, 2026-11-22): a reload too, at the spot it had. Not a second tab
	# while the chip is already on the map. The others see it with my first heartbeat.
	beam_in = arriving or not _present(user)
	if beam_in:
		frappe.cache.set_value(_beam_key(user), 1, expires_in_sec=60)
	_touch(user)
	rect = _parse_view(view) or _regions_around(position["x"], position["y"], position["x"], position["y"])
	_store_view(user, rect)
	calendars = calendar_access.shows_colleagues_calendars()
	return {
		"cols": _cols(),
		"rows": _rows(),
		"me": {**_chip(user, position), "cols": _cols(), "rows": _rows()},
		"beam_in": beam_in,
		"others": _chips_near(rect, user),
		# Which regions the areas and chips are of (#2432): the page asks for more when its view leaves them.
		"regions": list(rect),
		"region_size": REGION_SIZE,
		"presence_ttl": PRESENCE_TTL,
		# Meeting points set for me (or by me), e.g. after a reload.
		"pins": _my_pins(user),
		# Chats I can still burn (#2057), e.g. after a reload.
		"notices": _my_notices(user),
		"background": _background().get("url") or "",
		"background_layout": _background_layout(_background()),
		"background_ratio": _background_ratio(_background()),
		"areas": _areas_near(rect, user),
		# Spaces with owners (#2436), and the default size of each type (Ophice Settings).
		"spaces": ophice_spaces.public_spaces(),
		"space_sizes": ophice_spaces.default_sizes(),
		# Where I may build and which spaces I may move (#2437); whether I can still claim my own.
		"buildable_spaces": ophice_spaces.buildable(user, rows=space_rows),
		"movable_spaces": ophice_spaces.movable(user, rows=space_rows),
		"can_claim_space": not ophice_spaces.personal_space_of(user),
		# Everyone's flags (#2130), and how mine looks while it waits in the sidebar.
		"flags": _flags(),
		"flag_look": _my_flag_look(user),
		# The map tools and the Debug menu are only shown to map editors (#2071).
		"can_edit_map": can_edit_map(user),
		# Cockpit spaces open their cockpit when I stop inside (#2076), unless I switched it off.
		"auto_cockpit": _auto_cockpit(user),
		# Whether the timer's menu reminds me of my timer (#2494).
		"timer_reminders": _timer_reminders(user),
		# Whether I can see calendars of colleagues here (#2481).
		"calendars": calendars,
		# The teams and departments with a calendar (#2482), for their spaces.
		"group_calendars": group_calendars.by_record() if calendars else {},
		# The pause after a stop before an encounter opens, in ms (#2303).
		"encounter_delay": _encounter_delay(),
		# Whether guests see my name and photo (#2443).
		"name_to_guests": bool(names_shown_to_guests([user])),
		"guests_open_floor": bool(frappe.db.get_single_value("Ophice Settings", "guests_open_floor")),
		# The places I have been to (#2090), or None while the fog of war is off.
		"fog": fog,
	}


@frappe.whitelist(methods=["POST"])
def get_regions(view):
	"""The map moved to other regions (#2432): its areas and other chips, and from now on the moves
	there. `view`: the tiles the page shows, {x0, y0, x1, y1}."""
	_require_user()
	user = frappe.session.user
	rect = _parse_view(view)
	if not rect:
		frappe.throw(_("Invalid view."))
	_store_view(user, rect)
	return {"regions": list(rect), "areas": _areas_near(rect, user), "others": _chips_near(rect, user)}


@frappe.whitelist(methods=["POST"])
def heartbeat(x, y):
	"""I am here (join, and every few seconds while the page is open), standing at x, y."""
	_require_user()
	user = frappe.session.user
	entry = frappe.cache.hget(PRESENCE_CACHE_KEY, user)
	old = (entry["x"], entry["y"]) if isinstance(entry, dict) else None
	# Not into an area closed to me (#2442): the chip stays where it was, or is put outside.
	spot = access.stop_at_edge(user, old, (_clamp(x, _cols()), _clamp(y, _rows())), _cols(), _rows())
	chip = _chip(user, {"x": spot[0], "y": spot[1]})
	# Just came in (#2072), or back after the chip had dropped off the map (sleep, lost
	# connection): the others play the beam-in once, and so does my own page.
	beam = bool(frappe.cache.get_value(_beam_key(user))) or not _present(user)
	frappe.cache.hset(PRESENCE_CACHE_KEY, user, {**chip, "ts": time.time()})
	_touch(user)
	if beam:
		frappe.cache.delete_value(_beam_key(user))
	_keep_view(user, chip)
	_publish_presence({**chip, "beam": True} if beam else chip)
	return {**chip, "beam": True} if beam else chip


def _keep_view(user, chip):
	"""The page is still open: its view stays. A page from before #2432 never sends one; it gets
	the regions around its chip, so it still sees the moves nearby."""
	entry = frappe.cache.hget(VIEW_CACHE_KEY, user)
	rect = entry.get("rect") if isinstance(entry, dict) else None
	if not isinstance(rect, list) or len(rect) != 4:
		rect = _regions_around(chip["x"], chip["y"], chip["x"], chip["y"])
	_store_view(user, rect)


@frappe.whitelist(methods=["POST"])
def move(x, y, lift=0, beam=0):
	"""Tell the others where my chip is now. Only for a chip that is present (heartbeat first).

	`lift`: the chip was lifted out of a meeting space (Leave or Esc), the others see it carried.
	`beam`: the chip beamed there ("Go to" → Beam), the others see it beam in.
	"""
	_require_user()
	user = frappe.session.user
	entry = frappe.cache.hget(PRESENCE_CACHE_KEY, user)
	if not isinstance(entry, dict):
		return None
	old = (entry.get("x", 0.0), entry.get("y", 0.0))
	# A closed area (#2442) stops the chip at its edge: it stays where it was.
	spot = access.stop_at_edge(user, old, (_clamp(x, _cols()), _clamp(y, _rows())), _cols(), _rows())
	entry.update({"x": spot[0], "y": spot[1], "ts": time.time()})
	frappe.cache.hset(PRESENCE_CACHE_KEY, user, entry)
	# Over the limit only the broadcast is dropped: the spot is kept, so the distance check of
	# open_encounter sees where the chip stands (#2161).
	if _throttled():
		return None
	message = {"user": user, "x": entry["x"], "y": entry["y"]}
	if frappe.utils.cint(lift):
		message["lift"] = 1
	if frappe.utils.cint(beam):
		message["beam"] = 1
	_publish_move(message, old, {k: v for k, v in entry.items() if k != "ts"})
	return message


@frappe.whitelist(methods=["POST"])
def leave(x=None, y=None):
	"""I closed the page: my chip disappears for everyone right away.

	`x`, `y`: where it stood. Saved here, since the page saves only a moment after the last
	step and a quick reload would otherwise beam the chip in at an older spot (PM, 2026-11-23).
	"""
	_require_user()
	user = frappe.session.user
	if x is not None and y is not None:
		save_my_position(x, y)
	frappe.cache.hdel(PRESENCE_CACHE_KEY, user)
	frappe.cache.hdel(VIEW_CACHE_KEY, user)
	status = _status_of(user)
	if status and status["kind"] == "away":
		# Away chips stay on the map, greyed out, so the others see when I am back.
		_publish_presence({**_chip(user, _stored_position() or _spawn()), "offline": True})
	else:
		_publish(EVENT_LEAVE, {"user": user})
	# Leaving the page is parting from everyone I was chatting with (#2057).
	_part_all_mine(user)


# --- Meeting points (PM, 2026-11-22): a bouncing pin for me and the people I selected. Nobody is
# moved; each one decides to go there. One per person who sets it; gone after PIN_TTL, when its
# setter removes it, or (in the pages) once everyone stands at it. Kept in Redis, so a reload keeps it.

PIN_CACHE_KEY = "phamos_ophice_pins"
PIN_TTL = 10 * 60
PIN_MAX_PEOPLE = 50
# Each pin notifies up to PIN_MAX_PEOPLE people; a short wait keeps a script from flooding them.
PIN_WAIT_SECONDS = 2
EVENT_PIN = "ophice_pin"
EVENT_PIN_REMOVED = "ophice_pin_removed"


def _pins():
	"""All running meeting points, by setter; expired ones are dropped on the way."""
	now = time.time()
	pins = {}
	for setter, pin in (frappe.cache.hgetall(PIN_CACHE_KEY) or {}).items():
		setter = frappe.safe_decode(setter)
		if not isinstance(pin, dict) or pin.get("until", 0) <= now:
			frappe.cache.hdel(PIN_CACHE_KEY, setter)
			continue
		pins[setter] = pin
	return pins


def _pin_wait_key(user):
	return f"phamos_ophice_pin_wait:{user}"


def _my_pins(user):
	return [pin for pin in _pins().values() if user in pin.get("users", [])]


@frappe.whitelist(methods=["POST"])
def set_meeting_pin(users, x, y):
	"""A meeting point at x, y for me and `users` (a list); replaces my earlier one."""
	_require_user()
	me = frappe.session.user
	if isinstance(users, str):
		users = frappe.parse_json(users)
	if not isinstance(users, list):
		frappe.throw(_("Choose the people to meet."))
	if frappe.cache.get_value(_pin_wait_key(me)):
		frappe.throw(_("A meeting point was just set. Please wait a moment."))
	wanted = list(dict.fromkeys(u for u in users if isinstance(u, str) and u != me))[:PIN_MAX_PEOPLE]
	# Only System Users can see the map (and get realtime events); guests have their own invite (#2084).
	allowed = set(
		frappe.get_all(
			"User",
			filters={"name": ["in", wanted or [""]], "enabled": 1, "user_type": "System User"},
			pluck="name",
		)
	)
	people = [user for user in wanted if user in allowed]
	if not people:
		frappe.throw(_("Choose the people to meet."))
	frappe.cache.set_value(_pin_wait_key(me), 1, expires_in_sec=PIN_WAIT_SECONDS)
	_remove_pin(me)
	pin = {
		"by": me,
		"by_name": frappe.db.get_value("User", me, "full_name") or me,
		"x": _clamp(x, _cols()),
		"y": _clamp(y, _rows()),
		"users": [me, *people],
		"until": time.time() + PIN_TTL,
	}
	frappe.cache.hset(PIN_CACHE_KEY, me, pin)
	for user in pin["users"]:
		frappe.publish_realtime(EVENT_PIN, pin, user=user, after_commit=False)
	return pin


def _remove_pin(setter):
	pin = frappe.cache.hget(PIN_CACHE_KEY, setter)
	frappe.cache.hdel(PIN_CACHE_KEY, setter)
	if isinstance(pin, dict):
		for user in pin.get("users", []):
			frappe.publish_realtime(EVENT_PIN_REMOVED, {"by": setter}, user=user, after_commit=False)


@frappe.whitelist(methods=["POST"])
def remove_meeting_pin():
	"""Take my meeting point away, for everyone it was for."""
	_require_user()
	_remove_pin(frappe.session.user)


@frappe.whitelist(methods=["POST"])
@_retry_deadlock
def save_my_position(x, y):
	"""Remember where my chip stands; values outside the grid are moved onto its edge."""
	_require_user()
	position = {"x": _clamp(x, _cols()), "y": _clamp(y, _rows())}
	frappe.defaults.set_user_default(POSITION_KEY, json.dumps(position, separators=(",", ":")))
	return position


# --- My flag (#2129, #2130): one flag per person, planted on a cell of the map.
#
# Stored per user as a user default (JSON): the cell (x, y), the cloth's colour and pattern. Not
# a desk: the owner moves it or takes it down whenever they like. Not inside an area (spaces stay
# free), not on a cell that already has a flag.

FLAG_KEY = "phamos_ophice_flag"
EVENT_FLAG = "ophice_flag"
EVENT_FLAG_REMOVED = "ophice_flag_removed"
# The same keys as FLAG_COLORS / FLAG_PATTERNS in ophice_frontend/src/utils/ophiceFlag.js.
FLAG_COLORS = ("red", "orange", "amber", "green", "teal", "blue", "violet", "pink")
FLAG_PATTERNS = ("plain", "dots", "stripes", "grid", "waves")


def _default_flag_color(user):
	"""A steady first colour per person, so a new flag does not need a choice before it is planted."""
	return FLAG_COLORS[int(hashlib.md5(user.encode()).hexdigest(), 16) % len(FLAG_COLORS)]


def _parse_flag(raw):
	try:
		data = json.loads(raw) if raw else None
	except (TypeError, ValueError):
		return None
	if not isinstance(data, dict):
		return None
	try:
		x, y = int(data.get("x")), int(data.get("y"))
	except (TypeError, ValueError):
		return None
	return {
		"x": max(0, min(_cols() - 1, x)),
		"y": max(0, min(_rows() - 1, y)),
		"color": data.get("color") if data.get("color") in FLAG_COLORS else FLAG_COLORS[0],
		"pattern": data.get("pattern") if data.get("pattern") in FLAG_PATTERNS else FLAG_PATTERNS[0],
	}


def _flags():
	"""Every planted flag of an enabled System User, with the owner's name."""
	# Straight from the table, as for the status: the defaults' cache can outlive a test rollback.
	rows = frappe.db.get_all(
		"DefaultValue",
		filters={"defkey": FLAG_KEY, "parent": ["not like", "\\_\\_%"]},
		fields=["parent", "defvalue"],
	)
	if not rows:
		return []
	users = {
		u.name: u.full_name
		for u in frappe.get_all(
			"User",
			filters={"name": ["in", [r.parent for r in rows]], "enabled": 1, "user_type": "System User"},
			fields=["name", "full_name"],
		)
	}
	flags = []
	for row in rows:
		flag = _parse_flag(row.defvalue) if row.parent in users else None
		if flag:
			flags.append({**flag, "user": row.parent, "full_name": users[row.parent] or row.parent})
	return flags


def _flag_blocked(x, y, user):
	"""Why a flag can't stand on cell x, y, or "" when it can."""
	cx, cy = x + 0.5, y + 0.5
	for area in frappe.get_all(AREA_DOCTYPE, fields=["x", "y", "width", "height"], limit=MAX_AREAS):
		ax, ay = flt(area.x), flt(area.y)
		if ax <= cx < ax + flt(area.width) and ay <= cy < ay + flt(area.height):
			return _("A flag can't stand inside an area.")
	if any(f["user"] != user and (f["x"], f["y"]) == (x, y) for f in _flags()):
		return _("There is already a flag on this spot.")
	return ""


def _my_flag_raw(user):
	return frappe.db.get_value("DefaultValue", {"parent": user, "defkey": FLAG_KEY}, "defvalue")


def _my_flag(user):
	return _parse_flag(_my_flag_raw(user))


def _my_flag_look(user):
	"""My flag's colour and pattern, also while it is taken down (it keeps its look)."""
	try:
		data = json.loads(_my_flag_raw(user) or "{}")
	except (TypeError, ValueError):
		data = {}
	data = data if isinstance(data, dict) else {}
	return {
		"color": data.get("color") if data.get("color") in FLAG_COLORS else _default_flag_color(user),
		"pattern": data.get("pattern") if data.get("pattern") in FLAG_PATTERNS else FLAG_PATTERNS[0],
	}


@frappe.whitelist(methods=["POST"])
def set_my_flag(x=None, y=None, color=None, pattern=None):
	"""Plant or move my flag (x, y: a cell), or change its colour or pattern.

	Without x and y the flag stays where it is; a flag that is not planted yet needs them.
	"""
	_require_user()
	user = frappe.session.user
	flag = _my_flag(user)
	if x is not None or y is not None:
		try:
			x, y = int(float(x)), int(float(y))
		# OverflowError: "inf" / "1e999" pass float() but not int().
		except (TypeError, ValueError, OverflowError):
			frappe.throw(_("Choose a spot on the map."))
		if not (0 <= x < _cols() and 0 <= y < _rows()):
			frappe.throw(_("Choose a spot on the map."))
		reason = _flag_blocked(x, y, user)
		if reason:
			frappe.throw(reason)
		flag = {**(flag or _my_flag_look(user)), "x": x, "y": y}
	elif not flag:
		frappe.throw(_("Plant your flag on the map first."))
	if color is not None and color not in FLAG_COLORS:
		frappe.throw(_("Unknown colour."))
	if pattern is not None and pattern not in FLAG_PATTERNS:
		frappe.throw(_("Unknown pattern."))
	flag["color"] = color or flag["color"]
	flag["pattern"] = pattern or flag["pattern"]
	frappe.defaults.set_user_default(FLAG_KEY, json.dumps(flag, separators=(",", ":")), user)
	flag = {**flag, "user": user, "full_name": frappe.db.get_value("User", user, "full_name") or user}
	_publish(EVENT_FLAG, flag)
	return flag


@frappe.whitelist(methods=["POST"])
def take_down_my_flag():
	"""Take my flag off the map; it waits in the sidebar again, in the same colour and pattern."""
	_require_user()
	user = frappe.session.user
	frappe.defaults.set_user_default(FLAG_KEY, json.dumps(_my_flag_look(user), separators=(",", ":")), user)
	_publish(EVENT_FLAG_REMOVED, {"user": user})


# --- Status (#2053): "Be right back" and "Away", with a note and a return time.
#
# Stored per user as a user default (JSON). The return time is an instant in UTC ("...Z");
# each page shows it in the viewer's own time zone. "tz" is the IANA zone of whoever set it,
# so others can also see the time on their clock.


def _utc(value):
	return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_instant(value):
	"""An ISO 8601 time with a zone (from the browser: Date.toISOString()) as an aware datetime."""
	if not isinstance(value, str) or not value.strip():
		return None
	try:
		parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
	except ValueError:
		return None
	# A time without a zone is ambiguous across time zones: refuse it.
	return parsed if parsed.tzinfo else None


def _clean_status(data):
	"""A stored status, or None when it is empty, broken or an away that is long over."""
	if not isinstance(data, dict) or data.get("kind") not in STATUS_KINDS:
		return None
	status = {
		"kind": data["kind"],
		"note": str(data.get("note") or "")[:STATUS_NOTE_LENGTH],
		"until": "",
		"tz": str(data.get("tz") or ""),
		"since": str(data.get("since") or ""),
	}
	if status["kind"] == "away":
		until = _parse_instant(data.get("until"))
		if not until:
			return None
		if until + timedelta(seconds=AWAY_GRACE_SECONDS) < datetime.now(timezone.utc):
			return None
		status["until"] = _utc(until)
	elif data.get("until"):
		# "Be right back" may say when (#2074: "I'll get back to you in 15 min"), counting down.
		until = _parse_instant(data.get("until"))
		if until:
			status["until"] = _utc(until)
	return status


def _status_of(user):
	# Straight from the table: the defaults' Redis cache can outlive a test rollback.
	raw = frappe.db.get_value("DefaultValue", {"parent": user, "defkey": STATUS_KEY}, "defvalue")
	if not raw:
		return None
	try:
		return _clean_status(json.loads(raw))
	except (TypeError, ValueError):
		return None


def _valid_zone(name):
	if not isinstance(name, str) or not name or len(name) > 64:
		return ""
	try:
		ZoneInfo(name)
	except Exception:
		return ""
	return name


@frappe.whitelist(methods=["POST"])
def set_status(kind="", note="", until="", tz=""):
	"""Set my status ("brb" or "away"), or clear it (empty kind). Away needs a return time."""
	_require_user()
	user = frappe.session.user
	kind = (kind or "").strip()
	if not kind:
		frappe.defaults.clear_user_default(STATUS_KEY, user)
		status = None
	else:
		if kind not in STATUS_KINDS:
			frappe.throw(_("Unknown status."))
		note = strip_html(note or "").strip()
		if len(note) > STATUS_NOTE_LENGTH:
			frappe.throw(_("The note can be at most {0} characters.").format(STATUS_NOTE_LENGTH))
		now = datetime.now(timezone.utc)
		status = {"kind": kind, "note": note, "until": "", "tz": _valid_zone(tz), "since": _utc(now)}
		if kind == "away":
			back = _parse_instant(until)
			if not back:
				frappe.throw(_("Please say when you will be back."))
			if back <= now:
				frappe.throw(_("The return time must be in the future."))
			if back > now + timedelta(days=AWAY_MAX_DAYS):
				frappe.throw(_("The return time can be at most {0} days ahead.").format(AWAY_MAX_DAYS))
			status["until"] = _utc(back)
		elif until:
			# "Be right back" with a time (#2074): in the future, within a day.
			back = _parse_instant(until)
			if not back or back <= now:
				frappe.throw(_("The return time must be in the future."))
			if back > now + timedelta(hours=BRB_MAX_HOURS):
				frappe.throw(_("For more than {0} hours, please set Away.").format(BRB_MAX_HOURS))
			status["until"] = _utc(back)
		frappe.defaults.set_user_default(STATUS_KEY, json.dumps(status, separators=(",", ":")), user)
	entry = frappe.cache.hget(PRESENCE_CACHE_KEY, user)
	if isinstance(entry, dict):
		entry["status"] = status
		frappe.cache.hset(PRESENCE_CACHE_KEY, user, entry)
	_publish(EVENT_STATUS, {"user": user, "status": status})
	return status


def _away_offline():
	"""Chips of users who are away and closed the page: shown greyed out until they are back."""
	rows = frappe.db.get_all(
		"DefaultValue",
		filters={"defkey": STATUS_KEY, "parent": ["not like", "\\_\\_%"]},
		fields=["parent", "defvalue"],
	)
	chips = []
	for row in rows:
		try:
			status = _clean_status(json.loads(row.defvalue or ""))
		except (TypeError, ValueError):
			continue
		if not status or status["kind"] != "away":
			continue
		enabled, user_type = frappe.db.get_value("User", row.parent, ["enabled", "user_type"]) or (0, "")
		if not enabled or user_type != "System User":
			continue
		raw = frappe.db.get_value("DefaultValue", {"parent": row.parent, "defkey": POSITION_KEY}, "defvalue")
		try:
			data = json.loads(raw) if raw else None
		except (TypeError, ValueError):
			data = None
		if not isinstance(data, dict):
			continue
		position = {"x": _clamp(data.get("x"), _cols()), "y": _clamp(data.get("y"), _rows()), "offline": True}
		chips.append(_chip(row.parent, position))
	return chips


# --- Background image of Ophice (shared).


def _background():
	# Read from the table, not frappe.db.get_default(): its Redis cache survives a rollback and
	# could show a background whose File was never committed.
	raw = frappe.db.get_value("DefaultValue", {"parent": "__default", "defkey": BACKGROUND_KEY}, "defvalue")
	try:
		value = json.loads(raw or "{}")
	except (TypeError, ValueError):
		value = {}
	return value if isinstance(value, dict) else {}


# Where the grid lies on the image (#2139): the image is the world, the grid is placed on it.
# Stored as "grid": {"x", "y", "tile"}, all in image widths: the grid's top left corner and the
# size of one square. Changing the number of squares keeps their size: the grid grows or shrinks.
# The API still answers in squares ("layout": where the image lies, seen from the grid), so the
# maps draw as before. The image may reach beyond the grid; its own edges fade out (BackgroundImage).
# "zoom" is everyone's starting zoom (1 = the whole map fills the window's height, #2224).
# The legacy conversion below (_legacy_box, _legacy_zoom) also serves the patch
# ophice_grid_on_background and values stored before it ran: keep it while sites may not have migrated.
BACKGROUND_MIN_WIDTH = 5
ZOOM_RANGE = (1.0, 3.0)
# The window size the old starting zoom (1 = the whole grid fits) is converted for (#2139).
ZOOM_REFERENCE_VIEW = (1600, 1000)


def _background_ratio(value):
	"""Width / height of the background image: stored at upload, else read once from the file."""
	ratio = frappe.utils.flt(value.get("ratio"))
	if ratio > 0:
		return ratio
	if not value.get("file") or not frappe.db.exists("File", value["file"]):
		return None
	from PIL import Image

	try:
		path = frappe.get_doc("File", value["file"]).get_full_path()
		with Image.open(path) as image:
			width, height = image.size
	except Exception:
		return None
	return round(width / height, 6) if height else None


def _clamp_zoom(zoom):
	return round(max(ZOOM_RANGE[0], min(ZOOM_RANGE[1], frappe.utils.flt(zoom) or 1)), 2)


def _cover_box(ratio, cols, rows):
	"""The image covering the grid, centred: (left, top, width) in squares."""
	if ratio >= cols / rows:
		width = rows * ratio
		return (cols - width) / 2, 0.0, width
	return 0.0, (rows - cols / ratio) / 2, float(cols)


def _clamp_box(left, top, width, ratio, cols, rows):
	width = max(BACKGROUND_MIN_WIDTH, min(4 * cols, width))
	height = width / ratio
	return max(-width, min(cols, left)), max(-height, min(rows, top)), width


def _legacy_box(layout, ratio, cols, rows):
	"""Where the image lay before #2139, in squares: "fit", the first % layout (#2058) or tiles (#2089)."""
	if layout.get("fit", True):
		return _cover_box(ratio, cols, rows)
	if "width" not in layout:
		width = frappe.utils.flt(layout.get("scale") or 100) / 100 * cols
		height = width / ratio
		left = (cols - width) * frappe.utils.flt(layout.get("x", 50)) / 100
		top = (rows - height) * frappe.utils.flt(layout.get("y", 50)) / 100
	else:
		width = frappe.utils.flt(layout.get("width")) or cols
		left = frappe.utils.flt(layout.get("left"))
		top = frappe.utils.flt(layout.get("top"))
	return _clamp_box(left, top, width, ratio, cols, rows)


def _grid_from_box(left, top, width):
	"""The image at (left, top), width squares wide, seen the other way round: the grid on the image."""
	return {"x": round(-left / width, 6), "y": round(-top / width, 6), "tile": round(1 / width, 8)}


def _legacy_zoom(zoom, box, ratio, cols, rows):
	"""The old starting zoom (1 = the grid fits) as the new one (1 = the image fits), for a typical window.

	Approximate: it assumes a 1600 x 1000 window and is clamped to ZOOM_RANGE, so a map whose image
	is much larger or smaller than the grid may start at a slightly different zoom than before."""
	view_w, view_h = ZOOM_REFERENCE_VIEW
	width = box[2]
	grid_fit = min(view_w / cols, view_h / rows)
	image_fit = min(view_w / width, view_h / (width / ratio))
	return _clamp_zoom((frappe.utils.flt(zoom) or 1) * grid_fit / image_fit)


def _grid_on_image(value, cols=None, rows=None):
	"""(grid, zoom) of a background value: stored since #2139, else converted from the old layout."""
	if cols is None:
		cols, rows = _grid()
	ratio = _background_ratio(value) or cols / rows
	grid = value.get("grid")
	if isinstance(grid, dict) and frappe.utils.flt(grid.get("tile")) > 0:
		grid = {key: frappe.utils.flt(grid.get(key)) for key in ("x", "y", "tile")}
		return grid, _clamp_zoom(value.get("zoom"))
	layout = value.get("layout") if isinstance(value.get("layout"), dict) else {}
	box = _legacy_box(layout, ratio, cols, rows)
	return _grid_from_box(*box), _legacy_zoom(layout.get("zoom"), box, ratio, cols, rows)


def _background_layout(value):
	"""Where the image lies, seen from the grid, in squares: what the maps draw."""
	cols, rows = _grid()
	if not value.get("url"):
		return {"fit": True, "left": 0, "top": 0, "width": cols, "zoom": 1.0}
	ratio = _background_ratio(value) or cols / rows
	grid, zoom = _grid_on_image(value, cols, rows)
	# Not clamped to the grid: the grid lies on the image, so growing or shrinking the grid keeps
	# the squares' size on the image. Limits apply where an editor places the image.
	width = 1 / grid["tile"]
	left, top = -grid["x"] * width, -grid["y"] * width
	cover = _cover_box(ratio, cols, rows)
	fit = all(abs(a - b) < 1e-3 for a, b in zip((left, top, width), cover))
	return {"fit": fit, "left": round(left, 3), "top": round(top, 3), "width": round(width, 3), "zoom": zoom}


def _save_background(value):
	value.pop("layout", None)
	frappe.db.set_default(BACKGROUND_KEY, json.dumps(value, separators=(",", ":")))
	layout = _background_layout(value)
	_publish(EVENT_BACKGROUND, {"url": value["url"], "layout": layout, "ratio": _background_ratio(value), "by": frappe.session.user})
	return layout


@frappe.whitelist(methods=["POST"])
def set_background_layout(fit=1, left=0, top=0, width=None, zoom=1):
	"""Place and size of the background image on the map, and the starting zoom, for everyone.
	Given in squares as the image seen from the grid; stored as the grid on the image (#2139)."""
	_require_map_editor()
	value = _background()
	if not value.get("url"):
		frappe.throw(_("Upload a background first."))
	cols, rows = _grid()
	ratio = _background_ratio(value) or cols / rows
	if frappe.utils.cint(fit):
		box = _cover_box(ratio, cols, rows)
	else:
		box = _clamp_box(frappe.utils.flt(left), frappe.utils.flt(top), frappe.utils.flt(width) or cols, ratio, cols, rows)
	value["grid"] = _grid_from_box(*box)
	value["zoom"] = _clamp_zoom(zoom)
	return _save_background(value)


def _set_background(value):
	previous = _background().get("file")
	if value:
		# A new image: the grid lies on it as large as fits, centred; zoom 1 shows the whole image.
		cols, rows = _grid()
		value["grid"] = _grid_from_box(*_cover_box(_background_ratio(value) or cols / rows, cols, rows))
		value["zoom"] = 1.0
	frappe.db.set_default(BACKGROUND_KEY, json.dumps(value, separators=(",", ":")) if value else "")
	# The map's background is the Office space's (#2433): its record says so too.
	office = ophice_spaces.office()
	if office:
		frappe.db.set_value(ophice_spaces.SPACE_DOCTYPE, office, "background_image", value.get("url") or None)
	if previous and previous != value.get("file") and frappe.db.exists("File", previous):
		frappe.delete_doc("File", previous, ignore_permissions=True, delete_permanently=True)
	_publish(
		EVENT_BACKGROUND,
		{
			"url": value.get("url", ""),
			"layout": _background_layout(value),
			"ratio": _background_ratio(value) if value else None,
			"by": frappe.session.user,
		},
	)


def _store_background(content, filename):
	"""Check that the bytes are a real image of an allowed format, save them as a public File and
	make it the background. Returns the URL."""
	file_doc, (width, height) = _image_file(content, filename)
	# The ratio places the image in grid tiles (#2089).
	_set_background({"url": file_doc.file_url, "file": file_doc.name, "ratio": round(width / height, 6) if height else None})
	return file_doc.file_url


def _image_file(content, filename, attach=None):
	"""A public File from the bytes, if they are a real image of an allowed format, and its size."""
	from io import BytesIO

	from PIL import Image, UnidentifiedImageError

	if not content:
		frappe.throw(_("Choose an image first."))
	if len(content) > BACKGROUND_MAX_BYTES:
		frappe.throw(_("The image can be at most {0} MB.").format(BACKGROUND_MAX_BYTES // (1024 * 1024)))
	try:
		with Image.open(BytesIO(content)) as image:
			image_format = image.format
			width, height = image.size
			image.verify()
	except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
		frappe.throw(_("This file is not an image Ophice can show (PNG, JPEG, WebP or GIF)."))
	extension = BACKGROUND_FORMATS.get(image_format)
	if not extension:
		frappe.throw(_("This file is not an image Ophice can show (PNG, JPEG, WebP or GIF)."))
	stem = re.sub(r"[^A-Za-z0-9_-]+", "-", (filename or "").rsplit(".", 1)[0]).strip("-")[:60] or "background"
	file_doc = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"ophice-{stem}.{extension}",
			"content": content,
			# Public: every Ophice user loads it as a CSS background (see "Verify before production").
			"is_private": 0,
			"folder": "Home",
			# A space's own image belongs to the space (#2433): only its own File is ever removed.
			**(attach or {}),
		}
	).insert(ignore_permissions=True)
	return file_doc, (width, height)


@frappe.whitelist(methods=["POST"])
def upload_background():
	"""Upload an image (multipart field "file") as Ophice's background, for everyone."""
	_require_map_editor()
	upload = frappe.request.files.get("file") if frappe.request else None
	if not upload:
		frappe.throw(_("Choose an image first."))
	# One byte more than allowed is enough to know it is too big.
	content = upload.stream.read(BACKGROUND_MAX_BYTES + 1)
	return {"url": _store_background(content, upload.filename)}


@frappe.whitelist(methods=["POST"])
def remove_background():
	"""Back to the plain grid, for everyone."""
	_require_map_editor()
	_set_background({})


# --- Encounters (#2056): a temporary private Raven channel for two chips that meet.


def _position_of(user):
	"""Where the server last saw a user's chip: presence first, then a dummy from the site config."""
	entry = frappe.cache.hget(PRESENCE_CACHE_KEY, user)
	if isinstance(entry, dict) and time.time() - entry.get("ts", 0) <= PRESENCE_TTL:
		return entry["x"], entry["y"]
	for dummy in _dummies(None):
		if dummy["user"] == user:
			return dummy["x"], dummy["y"]
	return None


PAIR_LOCK_SECONDS = 10


def _lock_pair(pair_key):
	"""MariaDB GET_LOCK for this pair, released when this request commits or rolls back."""
	# Lock names are at most 64 characters.
	name = "phamos_ophice_" + hashlib.md5(pair_key.encode()).hexdigest()
	got = frappe.db.sql("SELECT GET_LOCK(%s, %s)", (name, PAIR_LOCK_SECONDS))[0][0]
	if not got:
		frappe.throw(_("The chat is just being opened. Please try again."))

	def release():
		frappe.db.sql("SELECT RELEASE_LOCK(%s)", (name,))

	frappe.db.after_commit.add(release)
	frappe.db.after_rollback.add(release)


def _pair_key(user_a, user_b):
	return "|".join(sorted((user_a, user_b)))


def _open_encounter_name(pair_key, for_update=False):
	# Open or Parting: the record exists only until it is kept or burned. `for_update` is a
	# locking read: it sees a row another request committed after this transaction began.
	return frappe.db.get_value(ENCOUNTER_DOCTYPE, {"pair_key": pair_key}, "name", for_update=for_update)


ENCOUNTER_FIELDS = [
	"name", "user_a", "user_b", "status", "raven_channel", "jitsi_room", "burn_at", "burn_by_a", "burn_by_b"
]


def _require_party(encounter, statuses=("Open",), for_update=False):
	"""The encounter, if the session user is one of its two people and it is in one of `statuses`.

	A kept or burned encounter no longer exists: "This chat has ended." `for_update` reads the
	latest committed row (see open_encounter).
	"""
	doc = frappe.db.get_value(ENCOUNTER_DOCTYPE, encounter, ENCOUNTER_FIELDS, as_dict=True, for_update=for_update)
	if not doc:
		frappe.throw(_("This chat has ended."))
	if frappe.session.user not in (doc.user_a, doc.user_b):
		frappe.throw(_("This chat is not yours."), frappe.PermissionError)
	if doc.status not in statuses:
		frappe.throw(_("This chat has ended."))
	return doc


def _peer(doc):
	return doc.user_b if frappe.session.user == doc.user_a else doc.user_a


def _create_channel(user_a, user_b):
	from phamos.api.issue_chat import _ensure_members, _resolve_workspace

	channel = frappe.get_doc(
		{
			"doctype": "Raven Channel",
			# Raven needs a unique, readable name; the time keeps re-meetings apart.
			"channel_name": f"encounter-{frappe.generate_hash(length=10)}",
			"channel_description": _("Ophice encounter, {0}").format(now_datetime().strftime("%Y-%m-%d %H:%M")),
			"type": "Private",
			"workspace": _resolve_workspace(),
		}
	)
	channel.flags.do_not_add_member = True
	channel.insert(ignore_permissions=True)
	skipped = _ensure_members(channel, [user_a, user_b], admin=user_a, silent=True)
	if skipped:
		frappe.throw(
			_("{0} can't chat: no Raven access.").format(
				", ".join(frappe.utils.get_fullname(u) for u in skipped)
			)
		)
	return channel.name


def _plain_text(markup):
	"""Raven's HTML as the text the person typed: line breaks kept, tags dropped, entities decoded."""
	text = re.sub(r"(?i)<br\s*/?>|</p>\s*<p[^>]*>", "\n", markup or "")
	return html.unescape(strip_html(text)).strip()


def _message_row(row):
	return {
		"name": row.name,
		"owner": row.owner,
		# Raven stores HTML; the bubble shows plain text (and Vue escapes it again).
		"text": _plain_text(row.text),
		"creation": str(row.creation),
	}


def _messages(channel):
	rows = frappe.get_all(
		"Raven Message",
		# Not "is_thread": in Raven that marks a message that *started* a thread; its replies live
		# in their own thread channel, so filtering by channel is enough.
		filters={"channel_id": channel, "message_type": ("!=", "System")},
		fields=["name", "owner", "text", "creation"],
		order_by="creation desc",
		limit=MESSAGES_SHOWN,
	)
	return [_message_row(r) for r in reversed(rows)]


def _video(doc):
	"""Where the two meet on video, or None when video is off for this site."""
	switch = frappe.conf.get("ophice_video")
	if switch is not None and not frappe.utils.cint(switch):
		return None
	domain = _jitsi_domain()
	# A bare host name: the page loads https://<domain>/external_api.js from it.
	if not re.fullmatch(r"[A-Za-z0-9.-]+(:\d+)?", domain):
		return None
	# From the row the caller read: open_encounter reads it fresh, so both pages get one room.
	room = doc.get("jitsi_room")
	if not room:
		# Encounters from before #2059 get their room on first use.
		room = _new_jitsi_room()
		frappe.db.set_value(ENCOUNTER_DOCTYPE, doc.name, "jitsi_room", room, update_modified=False)
	return {"domain": domain, "room": room}


def _new_jitsi_room():
	# Unguessable: on a public Jitsi server, whoever knows the name can walk in.
	return f"ophice-{frappe.generate_hash(length=24)}"


def _encounter_payload(doc):
	return {
		"video": _video(doc),
		"encounter": doc.name,
		"with": _peer(doc),
		"channel": doc.raven_channel,
		"messages": _messages(doc.raven_channel),
	}


@frappe.whitelist(methods=["POST"])
def open_encounter(with_user):
	"""Two chips met: get or start the encounter chat of the pair and return it with its messages.

	Both pages notice the meeting and both call this at the same moment. A database lock per
	pair, held until this request commits, lets them run one after the other: the second one
	finds the first one's encounter. (Racing inserts on the unique pair key deadlocked.)
	"""
	_require_user()
	me = frappe.session.user
	if not isinstance(with_user, str) or with_user == me or not frappe.db.get_value("User", with_user, "enabled"):
		frappe.throw(_("Nobody to chat with here."))
	mine, theirs = _position_of(me), _position_of(with_user)
	# Not across the wall of a closed area (#2442): either of us standing where the other may not
	# go. Asked first, so the answer says nothing about where someone inside stands.
	closed = access.closed_areas()
	if theirs and (not access.sees_spot(*theirs, me, closed) or (mine and not access.sees_spot(*mine, with_user, closed))):
		frappe.throw(_("Nobody to chat with here."))
	if not theirs:
		# Reloading or gone (#2161): standing next to them is not the problem. No name: `with_user`
		# comes from the caller, and the reply must not turn any e-mail address into a full name.
		frappe.throw(_("Not on the map right now."))
	if not mine or math.dist(mine, theirs) > ENCOUNTER_DISTANCE + SERVER_DISTANCE_SLACK:
		frappe.throw(_("Move closer to chat."))
	if _call_area_at(mine) or _call_area_at(theirs):
		frappe.throw(_("This space has its own meeting: use its call and chat."))
	# Away can't be met (#2168). Be right back can (#2292): they join muted, see _approached_muted.
	if (_status_of(with_user) or {}).get("kind") == "away":
		frappe.throw(_("Not available right now."))
	# My own page asks too when someone walked up to me, so Be right back passes here (#2292); a page
	# that starts a chat itself sets me back to Available first.
	if (_status_of(me) or {}).get("kind") == "away":
		frappe.throw(_("Set yourself to Available first."))

	pair_key = _pair_key(me, with_user)
	_lock_pair(pair_key)
	# A locking read: it sees what the other request committed while this one waited.
	name = _open_encounter_name(pair_key, for_update=True)
	if name:
		# Met again while the countdown ran: the chat goes on.
		_cancel_burn(_require_party(name, ("Open", "Parting"), for_update=True))
	else:
		user_a, user_b = sorted((me, with_user))
		doc = frappe.get_doc(
			{
				"doctype": ENCOUNTER_DOCTYPE,
				"user_a": user_a,
				"user_b": user_b,
				"status": "Open",
				"opened_at": now_datetime(),
				"pair_key": pair_key,
				"jitsi_room": _new_jitsi_room(),
			}
		)
		# The lock keeps the other page out; the unique index stays the last line of defence.
		frappe.db.savepoint("ophice_encounter")
		try:
			doc.insert(ignore_permissions=True)
		except (frappe.UniqueValidationError, frappe.DuplicateEntryError):
			frappe.db.rollback(save_point="ophice_encounter")
			# Frappe msgprints "Pair Key must be unique" before raising: drop it, or the page
			# shows an error although the chat opens fine.
			frappe.clear_last_message()
			name = _open_encounter_name(pair_key)
			if not name:
				frappe.throw(_("The chat is just being opened. Please try again."))
		else:
			doc.db_set("raven_channel", _create_channel(user_a, user_b), update_modified=False)
			name = doc.name
	# Locking read again: this transaction's snapshot may predate the other page's commit.
	payload = _encounter_payload(_require_party(name, for_update=True))
	# Now they have met (#2485): the fog hides neither from the other any more.
	ophice_fog.meet(me, with_user)
	# Only for me: whether I join muted if it was the other one who walked up (#2292).
	payload["approached_muted"] = _approached_muted(me)
	# Chats start on a key press now (standing next to someone), not by walking past: tell the
	# other page, so its bubble opens without a key press there.
	frappe.publish_realtime(EVENT_STARTED, {"encounter": name, "with": me}, user=with_user, after_commit=True)
	return payload


@frappe.whitelist(methods=["POST"])
def send_encounter_message(encounter, text):
	"""Post a message into the encounter's Raven channel and tell both people right away."""
	_require_user()
	doc = _require_party(encounter)
	text = (text or "").strip()
	if not text:
		frappe.throw(_("Write something first."))
	if len(text) > MAX_MESSAGE_LENGTH:
		frappe.throw(_("A message can be at most {0} characters.").format(MAX_MESSAGE_LENGTH))
	# Not while the other page parts: it would remove a chat it still sees as empty (#2057).
	_locked(doc)
	doc = _require_party(encounter, for_update=True)
	# The party check above is the permission: the sender is a member of this private channel.
	message = frappe.get_doc(
		{
			"doctype": "Raven Message",
			"channel_id": doc.raven_channel,
			"message_type": "Text",
			"text": "<p>{}</p>".format(escape_html(text).replace("\n", "<br>")),
		}
	).insert(ignore_permissions=True)
	row = _message_row(message)
	payload = {"encounter": doc.name, "message": row}
	# Raven's own events differ between Raven 2 and 3; the bubble listens to this one only.
	for user in (doc.user_a, doc.user_b):
		frappe.publish_realtime(EVENT_MESSAGE, payload, user=user, after_commit=True)
	peer = _peer(doc)
	if peer in _dummy_users() and frappe.session.user not in _dummy_users():
		frappe.enqueue(
			"phamos.api.ophice.dummy_reply",
			queue="short",
			enqueue_after_commit=True,
			encounter=doc.name,
			dummy=peer,
		)
	return row


def _dummy_users():
	entries = frappe.conf.get(DUMMIES_CONF_KEY) or []
	return {e.get("user") for e in entries if isinstance(e, dict)} if isinstance(entries, list) else set()


DUMMY_REPLY_DELAY = 1.0


def dummy_reply(encounter, dummy):
	"""Background job: a test dummy (site config only) answers "Yes", "No" or "Maybe" at random."""
	if dummy not in _dummy_users():
		return
	time.sleep(DUMMY_REPLY_DELAY)  # a moment to "think", so it reads like a reply
	frappe.set_user(dummy)
	try:
		send_encounter_message(encounter, random.choice((_("Yes"), _("No"), _("Maybe"))))
	except frappe.ValidationError:
		# The encounter ended meanwhile.
		pass


# --- Keep or burn (#2057; PM, 2026-12-23: kept unless both burn it).
#
# Parting starts a countdown (status Parting, burn_at). Meeting again cancels it. While it runs, the
# two can burn the chat: when both say so, the channel and its messages are deleted for good. One
# "Keep", or the end of the countdown, keeps it: the messages move into the two people's Raven DM
# (the page asks at zero; burn_due_encounters runs every minute for closed tabs). Either way the
# encounter record itself is deleted.


def _burn_flags(doc, user):
	"""(I want to burn it, they want to burn it) from `user`'s point of view."""
	if user == doc.user_a:
		return bool(doc.burn_by_a), bool(doc.burn_by_b)
	return bool(doc.burn_by_b), bool(doc.burn_by_a)


def _notice_for(doc, user):
	peer = doc.user_b if user == doc.user_a else doc.user_a
	burn_me, burn_peer = _burn_flags(doc, user)
	full_name, user_image = frappe.db.get_value("User", peer, ["full_name", "user_image"]) or ("", "")
	return {
		"encounter": doc.name,
		"with": peer,
		"full_name": full_name or peer,
		"user_image": user_image or "",
		# Seconds, not a timestamp: browser and server clocks need not agree.
		"burn_in": max(0, round((get_datetime(doc.burn_at) - now_datetime()).total_seconds(), 1)),
		"total": BURN_SECONDS,
		"burn_by_me": burn_me,
		"burn_by_peer": burn_peer,
	}


def _publish_notice(doc, event=EVENT_BURN_NOTICE):
	for user in (doc.user_a, doc.user_b):
		frappe.publish_realtime(event, _notice_for(doc, user), user=user, after_commit=True)


def _publish_both(doc, event, message):
	for user in (doc.user_a, doc.user_b):
		frappe.publish_realtime(event, message, user=user, after_commit=True)


def _has_messages(doc):
	if not doc.raven_channel:
		return False
	filters = {"channel_id": doc.raven_channel, "message_type": ("!=", "System")}
	# "Empty" means it gets deleted: ask again with a locking read, which also sees a message
	# committed after this transaction began.
	return bool(
		frappe.db.exists("Raven Message", filters)
		or frappe.db.get_value("Raven Message", filters, "name", order_by=None, for_update=True)
	)


def _start_parting(doc):
	"""Open → Parting with a fresh countdown; an empty chat simply disappears."""
	if doc.status != "Open":
		return
	if not _has_messages(doc):
		_burn(doc, silent=True)
		return
	burn_at = add_to_date(now_datetime(), seconds=BURN_SECONDS)
	frappe.db.set_value(
		ENCOUNTER_DOCTYPE,
		doc.name,
		{"status": "Parting", "burn_at": burn_at, "burn_by_a": 0, "burn_by_b": 0},
		update_modified=False,
	)
	doc.update({"status": "Parting", "burn_at": burn_at, "burn_by_a": 0, "burn_by_b": 0})
	_publish_notice(doc)


def _cancel_burn(doc):
	if doc.status != "Parting":
		return
	frappe.db.set_value(
		ENCOUNTER_DOCTYPE,
		doc.name,
		{"status": "Open", "burn_at": None, "burn_by_a": 0, "burn_by_b": 0},
		update_modified=False,
	)
	_publish_both(doc, EVENT_BURN_CANCEL, {"encounter": doc.name})


def _delete_permanently(doctype, name):
	# No Deleted Document copy: burned means gone.
	frappe.delete_doc(doctype, name, ignore_permissions=True, force=True, delete_permanently=True)


def _delete_channel(channel):
	"""Delete a Raven channel for good: its messages the Raven way (search index, attached files,
	Raven's own events), and also the threads someone started on them in Raven. A thread is a
	channel of its own, named after its first message; Raven does not delete it with the channel
	(RavenChannel.on_trash: "TODO: Delete all threads"), so "burned" would not mean gone."""
	if not channel or not frappe.db.exists("Raven Channel", channel):
		return
	messages = frappe.get_all("Raven Message", filters={"channel_id": channel}, pluck="name")
	threads = (
		frappe.get_all("Raven Channel", filters={"name": ("in", messages), "is_thread": 1}, pluck="name")
		if messages
		else []
	)
	for thread in threads:
		_delete_channel(thread)
	for message in messages:
		_delete_permanently("Raven Message", message)
	_delete_permanently("Raven Channel", channel)


def _burn(doc, silent=False):
	"""Delete the chat for good: messages, threads, channel, then the encounter."""
	_delete_channel(doc.raven_channel)
	_delete_permanently(ENCOUNTER_DOCTYPE, doc.name)
	if not silent:
		_publish_both(doc, EVENT_BURNED, {"encounter": doc.name})


def _up_to_date(dm_channel, users):
	"""Who of them is on the map and has read their DM so far: for them the messages about to move
	in are not news. Someone who left may have missed the last ones: those stay unread."""
	from phamos.api.issue_chat import _raven_user

	read = []
	for user in users:
		member = frappe.db.get_value(
			"Raven Channel Member",
			{"channel_id": dm_channel, "user_id": _raven_user(user)},
			["name", "last_visit"],
			as_dict=True,
		)
		if not member or not _present(user):
			continue
		unread = {"channel_id": dm_channel, "message_type": ("!=", "System")}
		if member.last_visit:
			unread["creation"] = (">", member.last_visit)
		if not frappe.db.exists("Raven Message", unread):
			read.append(member.name)
	return read


def _keep(doc):
	"""Move the messages into the two people's Raven DM, unchanged (sender, time, files,
	reactions) and without notifying anyone again; then drop the temporary channel."""
	from raven.api.raven_channel import create_direct_message_channel

	peer = _peer(doc)
	dm_channel = create_direct_message_channel(peer)
	read = _up_to_date(dm_channel, (doc.user_a, doc.user_b))
	# A locking read, so none is missed: Raven deletes what is left in the channel along with it.
	message = frappe.qb.DocType("Raven Message")
	messages = (
		frappe.qb.from_(message)
		.select(message.name, message.creation)
		.where(message.channel_id == doc.raven_channel)
		.orderby(message.creation)
		.for_update()
		.run(as_dict=True)
	)
	names = [m.name for m in messages]
	if names:
		for doctype, field in (("Raven Message", "name"), ("Raven Message Reaction", "message")):
			if not frappe.db.table_exists(doctype):
				continue
			table = frappe.qb.DocType(doctype)
			frappe.qb.update(table).set(table.channel_id, dm_channel).where(table[field].isin(names)).run()
		latest = messages[-1].creation
		current = frappe.db.get_value("Raven Channel", dm_channel, "last_message_timestamp")
		if not current or get_datetime(current) < get_datetime(latest):
			frappe.db.set_value("Raven Channel", dm_channel, "last_message_timestamp", latest, update_modified=False)
		_reindex_messages(names)
	for member in read:
		frappe.db.set_value("Raven Channel Member", member, "last_visit", now_datetime(), update_modified=False)
	# The temporary channel is empty now; Raven's on_trash removes its members.
	if frappe.db.exists("Raven Channel", doc.raven_channel):
		_delete_permanently("Raven Channel", doc.raven_channel)
	_delete_permanently(ENCOUNTER_DOCTYPE, doc.name)
	for event in (EVENT_KEPT, EVENT_SAVED_OLD):
		_publish_both(doc, event, {"encounter": doc.name, "dm_channel": dm_channel})
	return dm_channel


def _postpone(doc, burn_at):
	"""Kept, but not moved yet: the scheduler tries at `burn_at`. An earlier "Burn" no longer counts,
	or the other person's "Burn" could still delete a chat that was decided to stay."""
	frappe.db.set_value(
		ENCOUNTER_DOCTYPE,
		doc.name,
		{"burn_at": burn_at, "burn_by_a": 0, "burn_by_b": 0},
		update_modified=False,
	)


def _keep_from_page(doc):
	"""Keep, asked by one of the two. If it can't be moved from their side (they lost the Raven
	role, a deadlock), it stays kept and the scheduler moves it within a minute, or logs why not."""
	frappe.db.savepoint("ophice_keep")
	try:
		return _keep(doc)
	except Exception as e:
		# After a deadlock MariaDB has undone the whole transaction, the savepoint too. The pair's
		# lock is still ours either way.
		if not isinstance(e, frappe.QueryDeadlockError):
			frappe.db.rollback(save_point="ophice_keep")
		frappe.clear_messages()
		_postpone(doc, now_datetime())
		return None


def _reindex_messages(names):
	"""Raven's search index stores the channel of each message: point it at the DM."""
	try:
		from raven.api.search import RavenSearch

		search = RavenSearch()
		for name in names:
			search.index_doc("Raven Message", name)
	except Exception:  # noqa: BLE001
		# No index on this site (or another Raven version): search catches up on its next
		# rebuild. Keeping the chat must not fail because of the search index.
		pass


def _by_pair(rows):
	"""Rows sorted by pair key. A request that locks several pairs (leaving the page, the
	scheduler) takes them in one order, so two of them don't wait for each other in a circle."""
	return sorted(rows, key=lambda r: _pair_key(r.user_a, r.user_b))


def _locked(doc):
	"""Take the pair's lock, then read the encounter again; None when it ended meanwhile (#2161).

	Both pages act on an encounter at the same moment: walking apart, closing the page, the
	countdown reaching zero; the scheduler too. Burning deletes the row without waiting for its
	lock ("being modified by another user"), so they go one after the other. The locking read
	sees what the first one committed while this one waited.
	"""
	_lock_pair(_pair_key(doc.user_a, doc.user_b))
	return frappe.db.get_value(ENCOUNTER_DOCTYPE, doc.name, ENCOUNTER_FIELDS, as_dict=True, for_update=True)


@frappe.whitelist(methods=["POST"])
def part_encounter(encounter):
	"""The two chips walked apart: start the countdown (both pages call this; once is enough)."""
	_require_user()
	doc = _locked(_require_party(encounter, ("Open", "Parting")))
	if not doc:
		# The other page parted first and the empty chat is gone.
		return None
	_start_parting(doc)
	if not frappe.db.exists(ENCOUNTER_DOCTYPE, doc.name):
		return None
	return _notice_for(frappe.db.get_value(ENCOUNTER_DOCTYPE, doc.name, ENCOUNTER_FIELDS, as_dict=True), frappe.session.user)


@frappe.whitelist(methods=["POST"])
def answer_burn(encounter, burn):
	"""Burn the chat I just had, or keep it. Burned only when both say so; one "Keep" settles it."""
	_require_user()
	# When both answer at the same moment, the second waits for the first and then sees its flag.
	# The pair's lock keeps the other page and the scheduler out meanwhile (#2161).
	_locked(_require_party(encounter, ("Parting",)))
	doc = _require_party(encounter, ("Parting",), for_update=True)
	if not frappe.utils.cint(burn):
		return {"state": "kept", "dm_channel": _keep_from_page(doc)}
	field = "burn_by_a" if frappe.session.user == doc.user_a else "burn_by_b"
	frappe.db.set_value(ENCOUNTER_DOCTYPE, doc.name, field, 1, update_modified=False)
	doc[field] = 1
	if doc.burn_by_a and doc.burn_by_b:
		_burn(doc)
		return {"state": "burned"}
	_publish_notice(doc, EVENT_BURN_VOTE)
	peer = _peer(doc)
	if peer in _dummy_users() and frappe.session.user not in _dummy_users():
		# A test dummy agrees, so burning can be tried alone.
		frappe.enqueue(
			"phamos.api.ophice.dummy_burn", queue="short", enqueue_after_commit=True, encounter=doc.name, dummy=peer
		)
	return {"state": "asked"}


def dummy_burn(encounter, dummy):
	"""Background job: a test dummy (site config only) also says Burn."""
	if dummy not in _dummy_users():
		return
	time.sleep(DUMMY_REPLY_DELAY)
	frappe.set_user(dummy)
	try:
		answer_burn(encounter, 1)
	except frappe.ValidationError:
		pass  # kept or met again meanwhile


@frappe.whitelist(methods=["POST"])
def finish_if_due(encounter):
	"""The countdown on the page reached zero: keep the chat now, unless they met again.

	`state` says what became of it ("kept" or "burned") when this call settled it. Without it the
	chat was settled before: the page then says nothing, it may have missed which way."""
	_require_user()
	doc = frappe.db.get_value(ENCOUNTER_DOCTYPE, encounter, ENCOUNTER_FIELDS, as_dict=True)
	if not doc or frappe.session.user not in (doc.user_a, doc.user_b):
		return {"done": True}
	# Both pages reach zero at the same moment: the second finds it gone (#2161).
	doc = _locked(doc)
	if not doc:
		return {"done": True}
	# One second of slack for the page's clock.
	if doc.status == "Parting" and get_datetime(doc.burn_at) <= add_to_date(now_datetime(), seconds=1):
		return {"done": True, "state": _finish(doc)}
	return {"done": False}


# Pages loaded before this change (#2057) still show "Save" and call these two until they are
# reloaded. Neither deletes a chat unless both answered "Burn". Remove them in a later release.


@frappe.whitelist(methods=["POST"])
def save_encounter(encounter):
	"""An old page's "Save": keep the chat."""
	return {"saved": True, "dm_channel": answer_burn(encounter, 0)["dm_channel"]}


@frappe.whitelist(methods=["POST"])
def burn_if_due(encounter):
	"""An old page's countdown reached zero."""
	return {"burned": finish_if_due(encounter).get("state") == "burned"}


def _finish(doc):
	"""The countdown is over: kept, unless both burned it (an answer that raced with the countdown)."""
	if doc.burn_by_a and doc.burn_by_b:
		_burn(doc)
		return "burned"
	if frappe.session.user in (doc.user_a, doc.user_b):
		_keep_from_page(doc)
		return "kept"
	# The scheduler: _keep works from one of the two people's side (their DM). Someone with the
	# role, because only they may make a new DM.
	user = frappe.session.user
	frappe.set_user(doc.user_a if "Raven User" in frappe.get_roles(doc.user_a) else doc.user_b)
	try:
		_keep(doc)
	finally:
		frappe.set_user(user)
	return "kept"


def _each(rows, step, what):
	"""Scheduler: one row at a time, each in its own transaction. A row that fails (deleted
	meanwhile, a concurrent save) is rolled back and logged; the other rows still get done. The
	commit after each row keeps the finished ones and lets go of their locks, so the job never
	holds many chats at once while pages want them (#2453)."""
	for row in rows:
		try:
			step(row)
		except frappe.QueryDeadlockError:
			# The next run, a minute later, does this row again. Only its name goes into the log: an
			# encounter row says who met whom.
			frappe.db.rollback()
			name = getattr(row, "name", row)
			frappe.logger("ophice").error(f"Scheduler: {what}: deadlock, trying again next run: {name}")
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"Ophice scheduler: {what}", reference_doctype=None)
		frappe.db.commit()


def burn_due_encounters():
	"""Scheduler, every minute: keep (or burn) what is overdue, and start the countdown for
	encounters whose other person has left (tab closed, connection gone) without anyone walking away."""
	from phamos.api.ophice_guest import purge_guests

	def finish_if_still_due(doc):
		# A page may have burned, kept or reopened it since the list was read (#2161).
		doc = _locked(doc)
		if not (doc and doc.status == "Parting" and get_datetime(doc.burn_at) <= now_datetime()):
			return
		try:
			_finish(doc)
		except frappe.QueryDeadlockError:
			raise
		except Exception:
			# It can't be moved (say, one of them lost Raven): never deleted for that, and not tried
			# again every minute. One that both burn is: it should be gone soon.
			frappe.db.rollback()
			frappe.log_error(title="Ophice scheduler: finish encounter", reference_doctype=None)
			# The rollback let go of the lock: they may have met again since.
			again = _locked(doc)
			if again and again.status == "Parting" and not (again.burn_by_a and again.burn_by_b):
				_postpone(again, add_to_date(now_datetime(), hours=KEEP_RETRY_HOURS))

	_each(
		_by_pair(
			frappe.get_all(
				ENCOUNTER_DOCTYPE,
				filters={"status": "Parting", "burn_at": ("<=", now_datetime())},
				fields=ENCOUNTER_FIELDS,
			)
		),
		finish_if_still_due,
		"finish encounter",
	)
	def part_if_alone(doc):
		if not (_position_of(doc.user_a) and _position_of(doc.user_b)):
			doc = _locked(doc)
			# Still open: the other page may have parted it while this one waited.
			if doc and doc.status == "Open":
				_start_parting(doc)

	_each(
		_by_pair(frappe.get_all(ENCOUNTER_DOCTYPE, filters={"status": "Open"}, fields=ENCOUNTER_FIELDS)),
		part_if_alone,
		"part encounter",
	)
	_settle_batches()
	# Guest visits that ended (tab closed, 12 hours up) leave nothing behind in Redis (#2080).
	purge_guests()
	frappe.db.commit()


def _my_notices(user):
	rows = frappe.get_all(
		ENCOUNTER_DOCTYPE,
		# Later than a countdown: kept already, waiting to be moved (_postpone). Nothing to decide.
		filters={"status": "Parting", "burn_at": ("<=", add_to_date(now_datetime(), seconds=BURN_SECONDS))},
		or_filters={"user_a": user, "user_b": user},
		fields=ENCOUNTER_FIELDS,
	)
	return [_notice_for(row, user) for row in rows]


def _part_all_mine(user):
	rows = frappe.get_all(
		ENCOUNTER_DOCTYPE, filters={"status": "Open"}, or_filters={"user_a": user, "user_b": user}, fields=ENCOUNTER_FIELDS
	)
	# Pair locks are held until the request ends: always taken in the same order (_by_pair).
	for doc in _by_pair(rows):
		# The other page notices that I left and parts at the same moment (#2161).
		doc = _locked(doc)
		# Still open: the other page may have parted it while this one waited.
		if doc and doc.status == "Open":
			_start_parting(doc)


# --- Meeting areas (#2060).


def _allowed_jitsi_domains():
	"""The Jitsi servers areas may point to. The page loads external_api.js from that server, so
	only servers the site trusts: the configured one plus an optional list."""
	domains = {_jitsi_domain()}
	extra = frappe.conf.get("ophice_jitsi_domains") or []
	if isinstance(extra, list):
		domains |= {str(d).strip().lower() for d in extra if d}
	return domains


def _parse_meeting_url(url):
	"""(domain, room) of https://<allowed Jitsi server>/<room>, or a clear error."""
	from urllib.parse import unquote, urlparse

	parsed = urlparse((url or "").strip())
	domain = (parsed.hostname or "").lower()
	if parsed.port:
		domain = f"{domain}:{parsed.port}"
	room = unquote(parsed.path.strip("/"))
	if parsed.scheme != "https" or not domain:
		frappe.throw(_("The meeting URL must start with https://, for example https://meet.systemli.org/OurStandup."))
	# An old meet.jit.si link (#2108): same room on the site's server; Jitsi rooms are just names.
	if domain in LEGACY_JITSI_DOMAINS and domain not in _allowed_jitsi_domains():
		domain = _jitsi_domain()
	if domain not in _allowed_jitsi_domains():
		frappe.throw(
			_("Only meetings on {0} can be used here.").format(", ".join(sorted(_allowed_jitsi_domains())))
		)
	# One path segment of letters, digits, - and _: what Jitsi accepts as a room name.
	if not re.fullmatch(r"[A-Za-z0-9_-]{3,128}", room):
		frappe.throw(_("The meeting URL needs a room name after the server, for example /OurStandup."))
	return domain, room


def _areas():
	"""The live areas: on today by their own dates and their space's (#2439). Everything on the
	map (chips, meetings, chats, the start spot) goes by these."""
	hidden = {s.name for s in ophice_spaces._space_rows() if not ophice_dates.is_live(s)}
	return [a for a in _all_areas() if ophice_dates.is_live(a) and a.space not in hidden]


def _land_areas():
	"""The areas that hold land: live and planned ones; ended areas free theirs (#2439). Dates are
	narrowed to their space's, so the areas of an ended space hold nothing either."""
	by_name = {s.name: s for s in ophice_spaces._space_rows()}
	result = []
	for area in _all_areas():
		area.update(ophice_dates.narrowed(area, by_name.get(area.space)))
		if not ophice_dates.is_ended(area):
			result.append(area)
	return result


def _all_areas():
	"""Every area, ended and planned ones too (#2439), dates as "YYYY-MM-DD" or ""."""
	areas = frappe.get_all(
		AREA_DOCTYPE,
		fields=[
			"name", "title", "x", "y", "width", "height", "meeting_url", "jitsi_domain", "jitsi_room",
			"color_hue", "chat_mode", "kind", "cockpit", "shape", "points", "raven_channel", "space",
			"start_date", "end_date", "who_may_enter",
		],
		order_by="creation asc",
		limit=MAX_AREAS,
	)
	# An area without a stored color (made before colors existed) gets a steady one from its
	# name: this runs on reads, which Frappe does not commit, so nothing random here.
	tiles = None
	for area in areas:
		area.start_date, area.end_date = ophice_dates.day(area.start_date), ophice_dates.day(area.end_date)
		area.chat_mode = area.chat_mode or "Saved"
		# Shapes (#2144): the points as a list for the page; a broken polygon falls back to its box.
		area.points = [list(p) for p in shapes.points_of(area)]
		area.shape = shapes.shape_of(area) if area.points or shapes.shape_of(area) != "Polygon" else "Rectangle"
		area.kind = area.kind or "Meeting"
		if area.cockpit:
			# The cockpit's app icon, shown on its space (#2076).
			tiles = tiles if tiles is not None else _cockpit_tiles()
			tile = tiles.get(area.cockpit) or {}
			area.cockpit_logo = tile.get("logo", "")
			area.cockpit_title = tile.get("title", "")
			# The tile colour of its icon: the map draws the icon from colour + symbol, so the tile
			# can be see-through while the symbol stays solid (PM, 2026-11-22).
			area.cockpit_color = COCKPIT_COLORS.get(area.cockpit, "")
		if area.color_hue is None or area.color_hue == "":
			area.color_hue = int(hashlib.md5(area.name.encode()).hexdigest(), 16) % 360
		area.who_may_enter = access.who_of(area)
	# Who may enter (#2442): the roles of "Selected roles" areas.
	return access.attach_roles(areas)


def _stored_access(name):
	"""The stored area with what access needs (who may enter, roles, space) and what someone
	outside it may not change; None for a new one."""
	if not name or not frappe.db.exists(AREA_DOCTYPE, name):
		return None
	row = frappe.db.get_value(
		AREA_DOCTYPE,
		name,
		["name", "space", "who_may_enter", "meeting_url", "chat_mode", "cockpit", "timesheet_project"],
		as_dict=True,
	)
	return access.attach_roles([row])[0]


def _random_hue(taken):
	"""A random hue at least AREA_HUE_GAP degrees from every taken one (if there is still room)."""
	taken = [int(h) % 360 for h in taken]
	free = [
		h for h in range(360) if all(min(abs(h - t), 360 - abs(h - t)) >= AREA_HUE_GAP for t in taken)
	]
	return random.choice(free or range(360))


def _half(value):
	"""Areas snap to half tiles (#2067): the grid for areas has double the resolution."""
	return round(frappe.utils.flt(value) / AREA_STEP) * AREA_STEP


def _clean_rect(x, y, width, height):
	"""A rectangle in half-tile steps inside the grid, at least half a tile each way."""
	x = max(0, min(_cols() - AREA_STEP, _half(x)))
	y = max(0, min(_rows() - AREA_STEP, _half(y)))
	width = max(AREA_STEP, min(_cols() - x, _half(width)))
	height = max(AREA_STEP, min(_rows() - y, _half(height)))
	return x, y, width, height


def _overlaps(name, candidate, land=None):
	"""The title of an area the candidate shares ground with (#2144: by shape, not by box), at the
	same time (#2439: ended areas free their land, planned ones hold it from their start)."""
	for area in _land_areas() if land is None else land:
		if area.name == name or not ophice_dates.meet(candidate, area):
			continue
		if shapes.overlaps(candidate, area):
			return area.title
	return None


@frappe.whitelist(methods=["POST"])
def save_area(
	title,
	meeting_url=None,
	x=0,
	y=0,
	width=1,
	height=1,
	name=None,
	chat_mode="Saved",
	kind="Meeting",
	cockpit="",
	shape="Rectangle",
	points=None,
	raven_channel=None,
	start_date=None,
	end_date=None,
	who_may_enter=None,
	enter_roles=None,
	timesheet_project=None,
):
	"""Create or change a space, for everyone (map editors only, #2071). A meeting space has a
	Jitsi meeting and a chat; the start space (#2072, only one) has neither; a cockpit space
	(#2076) belongs to a cockpit and may have a meeting. Shape (#2144): a rectangle, an ellipse
	filling the box, or a polygon whose corner points set the box. Map editors build anywhere;
	everyone else meeting areas inside the spaces they may build in (#2437).

	Who may enter (#2442): not sent, it stays; a new area is open to everyone. Only Map Editors and
	the owners of the area's space change it, and only they change an area closed to them; its
	meeting, chat, channel and project (which they never got) then stay as they are.

	Timesheet project (#2493): not sent, it stays; "" removes it."""
	_require_user()
	ophice_spaces.require_may_build(kind, area=name)
	stored_area = _stored_access(name)
	# Not sent (#2445: the dialog had no link to show yet): the meeting stays as it is.
	if meeting_url is None:
		meeting_url = (stored_area.meeting_url or "") if stored_area else ""
	if stored_area and not access.may_change_outside(stored_area):
		frappe.throw(_("Only Ophice map editors and the owners of this space can change an area you may not enter."), frappe.PermissionError)
	if stored_area and not access.may_enter(stored_area, frappe.session.user):
		meeting_url, chat_mode, raven_channel = stored_area.meeting_url or "", stored_area.chat_mode or "Saved", None
		timesheet_project = None
		if kind == "Cockpit":
			cockpit = stored_area.cockpit or ""
	# Raven channels stay with map editors (they pick from every channel of the site): nobody
	# else sets or clears one.
	if raven_channel is not None and not can_edit_map():
		frappe.throw(_("Only Ophice map editors can give an area a Raven channel."), frappe.PermissionError)
	if chat_mode not in CHAT_MODES:
		frappe.throw(_("Unknown chat mode."))
	if kind not in AREA_KINDS:
		frappe.throw(_("Unknown kind of space."))
	title = (title or "").strip()[:AREA_TITLE_LENGTH]
	if not title:
		frappe.throw(_("Give the area a name."))
	# Dates (#2439): not sent, they stay; "" removes one.
	stored = frappe.db.get_value(AREA_DOCTYPE, name, ["start_date", "end_date"], as_dict=True) if name else None
	start_date, end_date = ophice_dates.clean(
		stored.start_date if start_date is None and stored else start_date,
		stored.end_date if end_date is None and stored else end_date,
	)
	cockpit = (cockpit or "").strip() if kind == "Cockpit" else ""
	if kind == "Cockpit" and cockpit not in _cockpit_tiles():
		frappe.throw(_("Pick the cockpit this space belongs to."))
	# No meeting: the start space, Phriend's place (#2053), a cockpit or meeting space without a
	# link (a meeting space may just hold a Raven channel's chat).
	if kind in ("Start", "Phriend") or (kind in ("Cockpit", "Meeting") and not (meeting_url or "").strip()):
		domain = room = ""
	else:
		domain, room = _parse_meeting_url(meeting_url)
	shape = shape or "Rectangle"
	if shape not in shapes.SHAPES:
		frappe.throw(_("Unknown shape."))
	corners = shapes.clean_points(points, _cols(), _rows()) if shape == "Polygon" else []
	if corners:
		x, y, width, height = shapes.box_of(corners)
	else:
		x, y, width, height = _clean_rect(x, y, width, height)
	candidate = {
		"x": x, "y": y, "width": width, "height": height, "shape": shape, "points": corners,
		"start_date": start_date, "end_date": end_date,
	}
	# Every area lies inside a space (#2436). A site without any space gets "phamos office" over
	# the whole grid first, as the release patch does.
	space = ophice_spaces.space_for(candidate)
	if not space and can_edit_map() and ophice_spaces.ensure_office():
		space = ophice_spaces.space_for(candidate)
	# An ended area needs no free land (#2439); the area is on only while its space is.
	on = {**candidate, **ophice_dates.narrowed(candidate, space)}
	if kind in SINGLE_KINDS and not ophice_dates.is_ended(on):
		# Ended ones don't count (they are history), nor do those on the map at other dates (#2439).
		other = next(
			(a.title for a in _land_areas() if a.kind == kind and a.name != (name or "") and ophice_dates.meet(on, a)),
			None,
		)
		if other:
			if kind == "Start":
				frappe.throw(_("There is already a start space: {0}.").format(other))
			if kind == "Phriend":
				frappe.throw(_("Phriend already has a place on the map: {0}.").format(other))
			frappe.throw(_("There is already a guest area: {0}.").format(other))
	clash = None if ophice_dates.is_ended(on) else _overlaps(name, on)
	if clash:
		frappe.throw(_("This overlaps the area {0}.").format(clash))
	ophice_spaces.require_builder(space, kind, area=name)
	if not space:
		frappe.throw(_("Draw the area inside a space."))
	values = {
		"title": title,
		"kind": kind,
		"meeting_url": f"https://{domain}/{room}" if domain else "",
		"jitsi_domain": domain,
		"jitsi_room": room,
		"x": x,
		"y": y,
		"width": width,
		"height": height,
		"shape": shape,
		"points": json.dumps(corners, separators=(",", ":")) if corners else None,
		"chat_mode": chat_mode,
		"cockpit": cockpit,
		"space": space.name,
		"start_date": start_date,
		"end_date": end_date,
	}
	# Not sent (moving or resizing a space): the channel stays; "" removes it.
	if raven_channel is not None:
		current = frappe.db.get_value(AREA_DOCTYPE, name, "raven_channel") if name else None
		values["raven_channel"] = _clean_channel(raven_channel, keep=current)
	# A channel replaces the meeting's own chat; a "Not saved" or "Confidential" room must not end up
	# in a stored channel others can read (decision on #2415).
	channel_now = values["raven_channel"] if "raven_channel" in values else (
		frappe.db.get_value(AREA_DOCTYPE, name, "raven_channel") if name else ""
	)
	if channel_now and kind == "Meeting" and chat_mode != "Saved":
		frappe.throw(_("A Raven channel needs the chat to be \"Saved\". Switch the chat to Saved first."))
	# A meeting space without a link is there for a channel's chat; with neither it has no purpose.
	if kind == "Meeting" and not room:
		channel = values["raven_channel"] if "raven_channel" in values else (
			frappe.db.get_value(AREA_DOCTYPE, name, "raven_channel") if name else ""
		)
		if not channel:
			frappe.throw(_("Give this space a meeting link or a Raven channel."))
	if timesheet_project is not None:
		from phamos.api.ophice_timesheet import clean_project

		values["timesheet_project"] = clean_project(timesheet_project, stored_area.timesheet_project if stored_area else None)
	roles = None
	if who_may_enter is not None:
		who, roles = access.clean_access(who_may_enter, enter_roles)
		before = (access.who_of(stored_area), sorted(access.roles_of(stored_area))) if stored_area else (access.EVERYONE, [])
		# Owner of where it goes and of where it is now (moving it between spaces).
		spaces_touched = [{"space": space.name}] + ([stored_area] if stored_area else [])
		if (who, sorted(roles)) != before and not all(access.may_set_access(s) for s in spaces_touched):
			frappe.throw(
				_("Only Ophice map editors and the owners of this space can change who may enter."), frappe.PermissionError
			)
		values["who_may_enter"] = who
	if name:
		if not frappe.db.exists(AREA_DOCTYPE, name):
			frappe.throw(_("This area no longer exists."))
		doc = frappe.get_doc(AREA_DOCTYPE, name)
		doc.update(values)
		if roles is not None:
			doc.set(access.ROLE_FIELD, [{"role": r} for r in roles])
		doc.save(ignore_permissions=True)
	else:
		if frappe.db.count(AREA_DOCTYPE) >= MAX_AREAS:
			frappe.throw(_("Ophice has room for at most {0} meeting areas.").format(MAX_AREAS))
		values["color_hue"] = _random_hue([a.color_hue for a in _areas()])
		values.setdefault("who_may_enter", access.EVERYONE)
		if roles:
			values[access.ROLE_FIELD] = [{"role": r} for r in roles]
		doc = frappe.get_doc({"doctype": AREA_DOCTYPE, **values}).insert(ignore_permissions=True)
	_publish_areas()
	return doc.name


@frappe.whitelist(methods=["POST"])
def delete_area(name):
	"""Remove a meeting area, for everyone. Map editors, or who may build in its space (#2437)."""
	_require_user()
	if frappe.db.exists(AREA_DOCTYPE, name):
		kind = frappe.db.get_value(AREA_DOCTYPE, name, "kind") or "Meeting"
		space = frappe.db.get_value(AREA_DOCTYPE, name, "space")
		ophice_spaces.require_builder(ophice_spaces.with_owners(space) if space else None, kind, area=name)
		# Closed to me (#2442): only Map Editors and the space's owners remove it, chats inside and all.
		if not access.may_change_outside(_stored_access(name)):
			frappe.throw(_("Only Ophice map editors and the owners of this space can change an area you may not enter."), frappe.PermissionError)
		# Its chat goes with it: the batches only make sense inside the area.
		for batch in frappe.get_all(BATCH_DOCTYPE, filters={"area": name}, pluck="name"):
			_burn_batch(frappe.get_doc(BATCH_DOCTYPE, batch))
		frappe.delete_doc(AREA_DOCTYPE, name, ignore_permissions=True)
	_publish_areas()


# --- Area chat (#2062, #2066): every meeting area has a chat, for whoever stands in it.
#
# The chat comes in batches: one batch per meeting, from two people in the area until it is
# empty, each with its own private Raven channel. When the area empties, the batch waits
# BATCH_GRACE_MINUTES (a lost connection must not lose the chat); a participant who steps back in
# continues it. Then mode Saved keeps it, mode Not saved deletes it unless someone saved it.
# Confidential stores nothing: messages go over realtime to the people in the area right now.
# Save and Burn are a vote among the batch's participants; a tie keeps the batch.


def _inside_area(area, user):
	position = _position_of(user)
	if not position:
		return False
	return shapes.contains(area, position[0] + 0.5, position[1] + 0.5, AREA_SLACK)


# Being approached (#2292): the person approached joins with mic and camera on right away, unless
# they are on Be right back, or the Cockpit Settings toggle asks for a check-in and they are not
# checked in today. Away blocks the call before this. (Quiet spaces on the map: #2294.)
CHECKIN_TOGGLE = "ophice_on_when_approached_needs_checkin"


def _approached_muted(user):
	"""Whether `user` joins muted when someone walks up to them."""
	if (_status_of(user) or {}).get("kind") == "brb":
		return True
	if frappe.db.get_single_value("Cockpit Settings", CHECKIN_TOGGLE):
		return not _checked_in_today(user)
	return False


def _checked_in_today(user):
	"""The user's last Employee Checkin is an IN from today. No HR app or no Employee: not checked in."""
	if not personal_checkin.available():
		return False
	employee = _employee(user)
	if not employee:
		return False
	last = frappe.get_all(
		"Employee Checkin",
		filters={"employee": employee},
		fields=["log_type", "time"],
		order_by="time desc, creation desc",
		limit=1,
	)
	return bool(last and last[0].log_type == "IN" and getdate(last[0].time) == getdate(today()))


def _call_area_at(position):
	"""The meeting space with a call (Jitsi link) the spot lies in, or None. No encounters there:
	the space's own call and chat would collide with an encounter's. No slack: the page posts its
	latest spot before it asks, so this matches what the page shows."""
	cx, cy = position[0] + 0.5, position[1] + 0.5
	return next(
		(
			a
			for a in _areas()
			if (a.kind or "Meeting") in MEETING_KINDS
			and a.jitsi_room
			and a.x <= cx < a.x + a.width
			and a.y <= cy < a.y + a.height
		),
		None,
	)


def _people_in(area, exclude=None):
	"""The users standing in an area. Guests (#2080) are not users: they never join an employee
	meeting's chat batch or its Raven channel."""
	return [
		c["user"]
		for c in _online()
		if c["user"] != exclude
		and not c.get("guest")
		and _inside_area(area, c["user"])
		and access.may_enter(area, c["user"])
	]


def _public_areas(user=None):
	"""The areas as this user's map gets them: whether a space has a Raven channel, not which one
	(a private channel's name is not everyone's business; the chat comes from ophice_channel).
	An area closed to the user (#2442) comes only as outline, name and who may enter."""
	return access.view_for(_map_areas(), user or frappe.session.user)


def _map_areas():
	areas = _areas()
	for a in areas:
		a["has_channel"] = 1 if a.pop("raven_channel", None) else 0
	return areas


def _publish_areas(after_commit=False):
	"""The areas changed: every open map gets the whole list again, each as its user may see it
	(#2442: an area closed to someone comes without its insides)."""
	areas = _map_areas()
	names = access.space_names()
	for viewer in _viewers():
		frappe.publish_realtime(
			EVENT_AREAS, {"areas": access.view_for(areas, viewer, names)}, user=viewer, after_commit=after_commit
		)


def _clean_channel(channel, keep=None):
	"""A Raven channel for a space: an existing channel, not a DM, a thread or archived. The space's
	current channel (`keep`) stays as it is, even if archived since: saving the space again must
	not fail over it."""
	channel = (channel or "").strip()
	if not channel:
		return ""
	if keep and channel == keep:
		return channel
	row = frappe.db.get_value("Raven Channel", channel, ["is_direct_message", "is_thread", "is_archived"], as_dict=True)
	if not row or row.is_direct_message or row.is_thread or row.is_archived:
		frappe.throw(_("Pick a Raven channel."))
	return channel


def _area(name):
	if not name or not frappe.db.exists(AREA_DOCTYPE, name):
		frappe.throw(_("This area no longer exists."))
	area = frappe.get_doc(AREA_DOCTYPE, name)
	area.chat_mode = area.chat_mode or "Saved"
	return area


@frappe.whitelist(methods=["POST"])
def join_call(area, x=None, y=None):
	"""The call of the area I stand in (#2445): domain and room, only for someone inside who may
	enter (inside with the same slack as the area chat). The map itself never carries room names.
	`x`, `y`: where the page stands now, stored first as a move would (one request, so an older
	move still on its way cannot make this refuse)."""
	_require_user()
	if x is not None and y is not None:
		move(x, y)
	if area not in {a.name for a in _areas()}:
		frappe.throw(_("This area no longer exists."))
	doc = _area(area)
	if not access.may_enter(doc, frappe.session.user):
		frappe.throw(_("You may not enter this area."), frappe.PermissionError)
	if not doc.get("jitsi_room") or (doc.kind or "Meeting") not in MEETING_KINDS:
		frappe.throw(_("This space has no call."))
	if not _inside_area(doc, frappe.session.user):
		frappe.throw(_("Step into the area to join its call."), frappe.PermissionError)
	return {"area": doc.name, "jitsi_domain": doc.jitsi_domain, "jitsi_room": doc.jitsi_room}


@frappe.whitelist()
def area_meeting_url(area):
	"""The meeting link, for the area dialog of someone who may change the area (#2445)."""
	_require_user()
	doc = _area(area)
	ophice_spaces.require_may_build(doc.kind or "Meeting", area=doc.name)
	if not access.may_enter(doc, frappe.session.user):
		return ""
	return doc.get("meeting_url") or ""


def _require_inside(name):
	"""The area, if I stand in it: being there is the permission to read and write its chat."""
	area = _area(name)
	# A space with a Raven channel chats there (phamos.api.ophice_channel), not in meeting batches.
	if (
		(area.kind or "Meeting") not in AREA_CHAT_KINDS
		or not area.jitsi_room and (area.kind or "Meeting") in ("Cockpit", "Meeting")
		or area.get("raven_channel")
	):
		frappe.throw(_("This space has no chat."))
	if not access.may_enter(area, frappe.session.user):
		frappe.throw(_("You may not enter this area."), frappe.PermissionError)
	if not _inside_area(area, frappe.session.user):
		frappe.throw(_("Step into the area to use its chat."), frappe.PermissionError)
	# Ended or planned (#2439): no new messages; a kept chat stays readable in Raven.
	if name not in {a.name for a in _areas()}:
		frappe.throw(_("This area is not on the map today."))
	return area


def _clean_text(text):
	text = (text or "").strip()
	if not text:
		frappe.throw(_("Write something first."))
	if len(text) > MAX_MESSAGE_LENGTH:
		frappe.throw(_("A message can be at most {0} characters.").format(MAX_MESSAGE_LENGTH))
	return text


def _running_batch_name(area_name, for_update=False):
	if not for_update:
		return frappe.db.get_value(
			BATCH_DOCTYPE, {"area": area_name, "status": ("in", RUNNING)}, "name", order_by="creation desc"
		)
	# Lock this area's rows (and the index gap next to them) only (#2453). Sorted by creation, MariaDB walks the creation index and
	# locks the batches of the other areas on its way, which deadlocks with the scheduler. Without
	# the index hint it may scan the whole table. The index is called `area` or `area_index`,
	# depending on whether it came with the table or later.
	batch = frappe.qb.DocType(BATCH_DOCTYPE)
	query = (
		frappe.qb.from_(batch)
		.select(batch.name, batch.creation)
		.where((batch.area == area_name) & batch.status.isin(RUNNING))
		.for_update()
	)
	if index := frappe.db.get_column_index(f"tab{BATCH_DOCTYPE}", "area"):
		query = query.force_index(index.Key_name)
	rows = query.run(as_dict=True)
	return max(rows, key=lambda row: row.creation).name if rows else None


def _new_batch(area):
	"""A new batch with its own private Raven channel (no members yet)."""
	from phamos.api.issue_chat import _resolve_workspace

	channel = frappe.get_doc(
		{
			"doctype": "Raven Channel",
			"channel_name": f"ophice-area-{frappe.generate_hash(length=8)}",
			"channel_description": _("Ophice area chat: {0}").format(area.title),
			"type": "Private",
			"workspace": _resolve_workspace(),
		}
	)
	channel.flags.do_not_add_member = True
	channel.insert(ignore_permissions=True)
	return frappe.get_doc(
		{
			"doctype": BATCH_DOCTYPE,
			"area": area.name,
			"status": "Open",
			"raven_channel": channel.name,
			"started_at": now_datetime(),
		}
	).insert(ignore_permissions=True)


def _current_batch(area, create):
	"""The area's running batch, with everyone inside as a participant. A new one is made when
	`create` is set; an Ending one continues (somebody came back during the grace time)."""
	from phamos.api.issue_chat import _ensure_members

	name = _running_batch_name(area.name)
	if not name and not create:
		return None
	# Two people stepping in at once must not make two batches.
	_lock_pair(f"area:{area.name}")
	name = _running_batch_name(area.name, for_update=True)
	batch = frappe.get_doc(BATCH_DOCTYPE, name, for_update=True) if name else _new_batch(area)
	people = list(dict.fromkeys([frappe.session.user, *_people_in(area)]))
	known = {p.user for p in batch.participants}
	new = [user for user in people if user not in known]
	for user in new:
		batch.append("participants", {"user": user})
	changed = _sync_inside(batch, people) or batch.status == "Ending"
	if batch.status == "Ending":
		batch.status = "Open"
		batch.grace_until = None
	if changed:
		batch.save(ignore_permissions=True)
	if new:
		_ensure_members(frappe.get_doc("Raven Channel", batch.raven_channel), new, admin=frappe.session.user, silent=True)
	if changed:
		_notify_batch(batch)
	return batch


def _sync_inside(batch, people):
	"""Joined and Left events for the timeline: compare who stands in the area with who did.
	True when something changed (the caller saves)."""
	inside = set(people)
	changed = False
	for row in batch.participants:
		now_in = row.user in inside
		if bool(row.inside) == now_in:
			continue
		row.inside = 1 if now_in else 0
		batch.append("events", {"user": row.user, "event": "Joined" if now_in else "Left", "at": now_datetime()})
		changed = True
	return changed


def _seconds_until(value):
	"""Seconds from now (negative: past), so a browser in any time zone can count from its own clock."""
	return round((get_datetime(value) - now_datetime()).total_seconds()) if value else None


def _batch_row(batch, user, messages=True):
	votes = [p.vote for p in batch.participants]
	row = {
		"name": batch.name,
		"area": batch.area,
		"status": batch.status,
		"saved": bool(batch.saved),
		"started_at": str(batch.started_at),
		"grace_until": str(batch.grace_until) if batch.grace_until else None,
		"vote_until": str(batch.vote_until) if batch.vote_until else None,
		"started_in": _seconds_until(batch.started_at),
		"grace_in": _seconds_until(batch.grace_until),
		"vote_in": _seconds_until(batch.vote_until),
		"participants": [p.user for p in batch.participants],
		"names": {p.user: frappe.utils.get_fullname(p.user) for p in batch.participants},
		"mine": any(p.user == user for p in batch.participants),
		"my_vote": next((p.vote for p in batch.participants if p.user == user), "") or "",
		"keep_votes": votes.count("Keep"),
		"burn_votes": votes.count("Burn"),
	}
	if messages:
		rows = _messages(batch.raven_channel) if batch.raven_channel else []
		for message in rows:
			message["at_in"] = _seconds_until(message["creation"])
		row["messages"] = rows
		# Messages and who joined or left, in time order (#2066).
		events = [
			{
				"type": "event",
				"name": e.name,
				"user": e.user,
				"event": e.event,
				"creation": str(e.at),
				"at_in": _seconds_until(e.at),
			}
			for e in batch.events
		]
		row["timeline"] = sorted([{"type": "message", **m} for m in rows] + events, key=lambda r: get_datetime(r["creation"]))
	return row


def _area_batches(area):
	"""The area's batches, oldest first: what is kept plus the running one."""
	names = frappe.get_all(
		BATCH_DOCTYPE,
		filters={"area": area.name},
		pluck="name",
		order_by="started_at desc",
		limit=BATCHES_SHOWN,
	)
	return [frappe.get_doc(BATCH_DOCTYPE, name) for name in reversed(names)]


def _notify_batch(batch_or_area, extra=()):
	"""Tell the participants and the people in the area to reload: a batch changed."""
	if isinstance(batch_or_area, str):
		area_name, users = batch_or_area, set()
	else:
		area_name = batch_or_area.area
		users = {p.user for p in batch_or_area.participants}
	if frappe.db.exists(AREA_DOCTYPE, area_name):
		users |= set(_people_in(_area(area_name)))
	for user in users | set(extra):
		frappe.publish_realtime(EVENT_AREA_BATCHES, {"area": area_name}, user=user, after_commit=True)


@frappe.whitelist(methods=["POST"])
@_retry_deadlock
def get_area_chat(area):
	"""The chat of the area I stand in: its mode and its batches (kept ones and the running one)."""
	_require_user()
	doc = _require_inside(area)
	user = frappe.session.user
	if doc.chat_mode != "Confidential":
		# Two people inside: a meeting, so its batch starts (or continues).
		_current_batch(doc, create=len(set([user, *_people_in(doc)])) >= 2)
	return {
		"area": doc.name,
		"mode": doc.chat_mode,
		"batches": [_batch_row(b, user) for b in _area_batches(doc)],
	}


@frappe.whitelist(methods=["POST"])
@_retry_deadlock
def send_area_message(area, text):
	"""Write into the chat of the area I stand in; everyone in the area gets it right away."""
	_require_user()
	text = _clean_text(text)
	doc = _require_inside(area)
	user = frappe.session.user
	batch = None
	if doc.chat_mode == "Confidential":
		# Never written anywhere: only relayed to the people in the area now.
		row = {"name": frappe.generate_hash(length=12), "owner": user, "text": text, "creation": str(now_datetime())}
		after_commit = False
	else:
		batch = _current_batch(doc, create=True)
		# The last step that may take a lock: Raven sends its push and "message_created" event from
		# here without waiting for the commit, so a deadlock after it would send them twice.
		message = frappe.get_doc(
			{
				"doctype": "Raven Message",
				"channel_id": batch.raven_channel,
				"message_type": "Text",
				"text": "<p>{}</p>".format(escape_html(text).replace("\n", "<br>")),
			}
		).insert(ignore_permissions=True)
		row = _message_row(message)
		after_commit = True
	row["at_in"] = 0
	payload = {"area": doc.name, "batch": batch.name if batch else None, "message": row}
	for person in {user, *_people_in(doc)}:
		frappe.publish_realtime(EVENT_AREA_MESSAGE, payload, user=person, after_commit=after_commit)
	return {**row, "batch": payload["batch"]}


def _start_ending(batch):
	batch.status = "Ending"
	batch.grace_until = add_to_date(now_datetime(), minutes=BATCH_GRACE_MINUTES)
	batch.save(ignore_permissions=True)
	_notify_batch(batch)


@frappe.whitelist(methods=["POST"])
def leave_area(area):
	"""I walked out of an area: when nobody is left, its batch's grace time starts."""
	_require_user()
	if not area or not frappe.db.exists(AREA_DOCTYPE, area):
		return False
	doc = _area(area)
	name = _running_batch_name(doc.name)
	if not name:
		return False
	batch = frappe.get_doc(BATCH_DOCTYPE, name)
	still_inside = _people_in(doc, exclude=frappe.session.user)
	if _sync_inside(batch, still_inside):
		batch.save(ignore_permissions=True)
		_notify_batch(batch)
	if still_inside or batch.status != "Open":
		return False
	_start_ending(batch)
	return True


def _burn_batch(batch):
	"""Delete the batch, its messages, threads and channel for good."""
	_delete_channel(batch.raven_channel)
	_notify_batch(batch)
	_delete_permanently(BATCH_DOCTYPE, batch.name)


def _decide_vote(batch, timed_out=False):
	"""The majority of the votes cast decides; a tie (or no votes) keeps the batch.

	A kept chat (history of an earlier meeting) is burned at the end of the vote time only by a
	majority of everyone who was there: one person's Burn plus everyone else's silence keeps it
	(review of the release; no data loss by accident)."""
	votes = [p.vote for p in batch.participants]
	burn = votes.count("Burn") > votes.count("Keep")
	if burn and timed_out and batch.status == "Kept":
		burn = votes.count("Burn") * 2 > len(batch.participants)
	if burn:
		_burn_batch(batch)
		return "burned"
	batch.saved = 1
	batch.vote_until = None
	for p in batch.participants:
		p.vote = ""
	batch.save(ignore_permissions=True)
	_notify_batch(batch)
	return "kept"


@frappe.whitelist(methods=["POST"])
def vote_batch(batch, vote):
	"""Save (Keep) or Burn a batch I took part in. The first vote opens a vote for all participants;
	it is decided when everyone voted, or after BATCH_VOTE_HOURS by the votes cast."""
	_require_user()
	if vote not in ("Keep", "Burn"):
		frappe.throw(_("Vote Keep or Burn."))
	if not batch or not frappe.db.exists(BATCH_DOCTYPE, batch):
		frappe.throw(_("This chat no longer exists."))
	doc = frappe.get_doc(BATCH_DOCTYPE, batch, for_update=True)
	user = frappe.session.user
	mine = next((p for p in doc.participants if p.user == user), None)
	if not mine:
		frappe.throw(_("Only the people who were in this meeting can decide about its chat."), frappe.PermissionError)
	if not doc.vote_until:
		doc.vote_until = add_to_date(now_datetime(), hours=BATCH_VOTE_HOURS)
	mine.vote = vote
	if vote == "Keep":
		# Anyone can save: a saved batch survives the grace time of a Not saved area.
		doc.saved = 1
	if all(p.vote for p in doc.participants):
		return {"result": _decide_vote(doc)}
	doc.save(ignore_permissions=True)
	_notify_batch(doc)
	return {"result": "voting", "batch": _batch_row(doc, user, messages=False)}


@frappe.whitelist()
def get_batch_notices():
	"""Meeting chats that need me, wherever I am on the map (#2066, #2091): only when there is
	something to decide: messages that will be deleted unless someone saves them, or a Keep/Burn
	vote without my vote. A chat that is kept anyway, or has no messages, is not a notice."""
	_require_user()
	user = frappe.session.user
	mine = frappe.get_all(
		"Ophice Chat Batch Participant",
		filters={"user": user, "parenttype": BATCH_DOCTYPE},
		pluck="parent",
	)
	# Only those that can need me (grace time or a vote), not every kept chat I was ever in.
	names = (
		frappe.get_all(
			BATCH_DOCTYPE,
			filters={"name": ("in", list(set(mine)))},
			or_filters={"status": "Ending", "vote_until": ("is", "set")},
			pluck="name",
		)
		if mine
		else []
	)
	notices = []
	for name in names:
		batch = frappe.get_doc(BATCH_DOCTYPE, name)
		if not batch.raven_channel or not frappe.db.exists(
			"Raven Message", {"channel_id": batch.raven_channel, "message_type": ("!=", "System")}
		):
			continue
		row = _batch_row(batch, user, messages=False)
		mode = frappe.db.get_value(AREA_DOCTYPE, batch.area, "chat_mode") or "Saved"
		deleted_soon = batch.status == "Ending" and mode != "Saved" and not batch.saved
		my_vote_missing = bool(batch.vote_until) and not row["my_vote"]
		if deleted_soon or my_vote_missing:
			row["area_title"] = frappe.db.get_value(AREA_DOCTYPE, batch.area, "title")
			row["mode"] = mode
			notices.append(row)
	return sorted(notices, key=lambda r: r["started_at"])


def _settle_batches():
	"""Scheduler: start the grace time of meetings nobody is in any more (tabs closed), end grace
	times and decide votes that are due."""
	now = now_datetime()
	# An ended (or not yet started) area is empty for its chat (#2439): its batch ends as when the
	# room empties; a saved chat is kept and stays readable.
	live = {a.name for a in _areas()}

	def check_open(name):
		batch = frappe.get_doc(BATCH_DOCTYPE, name, for_update=True)
		if not frappe.db.exists(AREA_DOCTYPE, batch.area):
			_burn_batch(batch)
			return
		people = _people_in(_area(batch.area)) if batch.area in live else []
		if _sync_inside(batch, people):
			batch.save(ignore_permissions=True)
			_notify_batch(batch)
		if not people:
			_start_ending(batch)

	def end_grace(name):
		batch = frappe.get_doc(BATCH_DOCTYPE, name, for_update=True)
		area = _area(batch.area) if frappe.db.exists(AREA_DOCTYPE, batch.area) else None
		if area and batch.area in live and _people_in(area):
			return  # somebody is back; their page continues the batch
		if area and (area.chat_mode == "Saved" or batch.saved):
			batch.status = "Kept"
			batch.grace_until = None
			batch.save(ignore_permissions=True)
			_notify_batch(batch)
		else:
			_burn_batch(batch)

	def end_vote(name):
		if not frappe.db.exists(BATCH_DOCTYPE, name):
			return
		batch = frappe.get_doc(BATCH_DOCTYPE, name, for_update=True)
		if not batch.vote_until or get_datetime(batch.vote_until) > now:
			return  # decided meanwhile, perhaps with a new vote running
		if batch.status == "Ending" and batch.grace_until and get_datetime(batch.grace_until) <= now:
			# end_grace failed for it just now. It decides first whether the chat is kept, because a
			# kept chat needs more votes to be burned (_decide_vote). The next run does both.
			return
		_decide_vote(batch, timed_out=True)

	_each(frappe.get_all(BATCH_DOCTYPE, filters={"status": "Open"}, pluck="name"), check_open, "open batch")
	_each(
		frappe.get_all(BATCH_DOCTYPE, filters={"status": "Ending", "grace_until": ("<=", now)}, pluck="name"),
		end_grace,
		"end grace",
	)
	_each(frappe.get_all(BATCH_DOCTYPE, filters={"vote_until": ("<=", now)}, pluck="name"), end_vote, "end vote")


# --- People list (#2063): all Raven users, online first, with what they are doing.
#
# Live only: presence from the Redis cache, nothing is logged. "Hide my details" leaves only name,
# picture and online/offline; an encounter shows as "in a chat", never with whom.


def _hides_details(user):
	raw = frappe.db.get_value("DefaultValue", {"parent": user, "defkey": HIDE_KEY}, "defvalue")
	return raw == "1"


def _in_encounter(users):
	"""The users among `users` who are in an open encounter right now."""
	if not users:
		return set()
	rows = frappe.get_all(
		ENCOUNTER_DOCTYPE,
		filters={"status": "Open"},
		or_filters={"user_a": ("in", list(users)), "user_b": ("in", list(users))},
		fields=["user_a", "user_b"],
	)
	return {u for r in rows for u in (r.user_a, r.user_b)} & set(users)


@frappe.whitelist()
def get_people():
	"""The Raven users online in Ophice (and me), with their status (as far as they show it).

	Only those online (#2448): the people list is gone, their chips need the details. Anyone
	else is found by name with search_people, so no list of everyone goes to every page.
	"""
	_require_user()
	me = frappe.session.user
	online = {c["user"]: c for c in _online()}
	users = frappe.get_all(
		"Raven User",
		filters={"type": "User", "enabled": 1, "user": ("in", [*online, me])},
		fields=["user", "full_name", "user_image"],
		limit=500,
	)
	# Only meeting spaces say where someone is; standing in the start space is just "around".
	# Only areas I may enter (#2442): who stands in a closed one is not mine to know.
	areas = [a for a in _areas() if a.kind in MEETING_KINDS and access.may_enter(a, me)]
	working = _working_on([u.user for u in users if u.user == me or not _hides_details(u.user)])
	cockpits = _cockpits_now()
	chatting = _in_encounter([u.user for u in users if u.user in online])
	people = []
	for row in users:
		if not row.user or row.user == "Guest":
			continue
		hidden = _hides_details(row.user)
		chip = online.get(row.user)
		person = {
			"user": row.user,
			"full_name": row.full_name or row.user,
			"user_image": row.user_image or "",
			"online": bool(chip),
			"hidden": hidden,
			"status": _status_of(row.user),
			"area": "",
			"in_chat": False,
			# What they work on now (#2064): the Implementation, the issue only as a detail.
			"working_on": working.get(row.user),
			"cockpit": cockpits.get(row.user) if (row.user == me or not hidden) else None,
		}
		if chip and (not hidden or row.user == me):
			cx, cy = chip["x"] + 0.5, chip["y"] + 0.5
			area = next((a for a in areas if shapes.contains(a, cx, cy)), None)
			person["area"] = area.title if area else ""
			person["in_chat"] = row.user in chatting
		people.append(person)
	people.sort(key=lambda p: (not p["online"], p["user"] != me, (p["full_name"] or "").lower()))
	# Guests on the map (#2082): first, so nobody overlooks a visitor.
	from phamos.api.ophice_guest import online_guests

	return {"people": online_guests() + people, "hide_details": _hides_details(me)}


SEARCH_MIN_CHARS = 2
SEARCH_LIMIT = 8


@frappe.whitelist()
def search_people(query="", limit=SEARCH_LIMIT):
	"""Find a person by name (#2448): enabled System Users, online or not.

	Replaces the people list: nobody gets everyone up front, only the matches for what they typed.
	An online match carries its status (as far as they show it); anyone else is "offline". The
	session user is left out.

	#2432: an online match also carries where its chip stands (`x`, `y`), so the page can jump
	there even when that part of the map isn't loaded, and the place it stands in (`place`: the
	meeting space, else the space; not for people who hide their details).
	"""
	_require_user()
	query = (query or "").strip()
	if len(query) < SEARCH_MIN_CHARS:
		return []
	limit = max(1, min(frappe.utils.cint(limit) or SEARCH_LIMIT, 20))
	# `%` and `_` in a name are taken literally. Through frappe.qb, as get_all escapes the
	# backslash of a LIKE value once more and would turn `\_` into "a backslash, then any char".
	pattern = "%{}%".format(query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_"))
	online = {c["user"]: c for c in _online()}
	User = frappe.qb.DocType("User")
	matches = (
		frappe.qb.from_(User)
		.select(User.name, User.full_name, User.user_image)
		.where(User.enabled == 1)
		.where(User.user_type == "System User")
		.where(User.name.notin(["Guest", "Administrator", frappe.session.user]))
		.where(User.full_name.like(pattern))
		.orderby(User.full_name)
		.limit(limit)
	)
	# People online come first, also when more offline people match than the list holds: they are
	# asked for on their own, the rest fills up.
	users = matches.where(User.name.isin(list(online))).run(as_dict=True) if online else []
	if len(users) < limit:
		rest = matches.where(User.name.notin(list(online))) if online else matches
		users += rest.run(as_dict=True)[: limit - len(users)]
	places = None
	people = []
	for row in users:
		chip = online.get(row.name)
		hidden = bool(chip) and _hides_details(row.name)
		person = {
			"user": row.name,
			"full_name": row.full_name or row.name,
			"user_image": row.user_image or "",
			"presence": "online" if chip else "offline",
			"status": _status_of(row.name) if chip and not hidden else None,
		}
		if chip:
			person["x"], person["y"] = chip["x"], chip["y"]
			if not hidden:
				places = places if places is not None else _places()
				person["place"] = _place_at(places, chip["x"], chip["y"])
		people.append(person)
	# Online first, then by name.
	people.sort(key=lambda p: (p["presence"] != "online", (p["full_name"] or "").lower()))
	return people


def _places():
	"""Where people can be said to be (#2432): the meeting spaces, then the live spaces.

	Only a label: area and space land is on every map, so a spot already tells the place. Left
	out for people who hide their details, as in get_people."""
	return (
		[a for a in _areas() if a.kind in MEETING_KINDS],
		[s for s in ophice_spaces._space_rows() if ophice_dates.is_live(s)],
	)


def _place_at(places, x, y):
	"""The name of the meeting space the chip at x, y stands in, else of its space, else ""."""
	areas, spaces = places
	cx, cy = x + 0.5, y + 0.5
	area = next((a for a in areas if shapes.contains(a, cx, cy)), None)
	if area:
		return area.title
	space = next(
		(s for s in spaces if flt(s.x) <= cx < flt(s.x) + flt(s.width) and flt(s.y) <= cy < flt(s.y) + flt(s.height)),
		None,
	)
	return space.space_name if space else ""


@frappe.whitelist(methods=["POST"])
def set_auto_cockpit(on=1):
	"""Cockpit spaces (#2076): open the cockpit when I stop in its space, or not."""
	_require_user()
	if frappe.utils.cint(on):
		frappe.defaults.clear_user_default(AUTO_COCKPIT_KEY, frappe.session.user)
	else:
		frappe.defaults.set_user_default(AUTO_COCKPIT_KEY, "1", frappe.session.user)
	return bool(frappe.utils.cint(on))


def _auto_cockpit(user):
	return frappe.db.get_value("DefaultValue", {"parent": user, "defkey": AUTO_COCKPIT_KEY}, "defvalue") != "1"


@frappe.whitelist(methods=["POST"])
def set_timer_reminders(on=1):
	"""Remind me on the timer's menu to start, pause or stop my timer (#2494), or not. Only the switch
	is stored: which reminders I got or put away stays in my browser."""
	_require_user()
	if frappe.utils.cint(on):
		frappe.defaults.clear_user_default(TIMER_REMINDERS_KEY, frappe.session.user)
	else:
		frappe.defaults.set_user_default(TIMER_REMINDERS_KEY, "1", frappe.session.user)
	return bool(frappe.utils.cint(on))


def _timer_reminders(user):
	return frappe.db.get_value("DefaultValue", {"parent": user, "defkey": TIMER_REMINDERS_KEY}, "defvalue") != "1"


def _encounter_delay():
	"""Cockpit Settings → Ophice → Encounter delay (ms), kept within the range the form allows."""
	from phamos.cockpits.doctype.cockpit_settings.cockpit_settings import (
		DEFAULT_ENCOUNTER_DELAY,
		MAX_ENCOUNTER_DELAY,
	)

	# Not get_single_value: it reads a never-saved Int as 0 (encounters would open at once). A fresh
	# install marks the default patch as done without running it, so no row means the default (400) here.
	row = frappe.db.sql(
		"select value from `tabSingles` where doctype = 'Cockpit Settings' and field = 'ophice_encounter_delay'"
	)
	if not row or row[0][0] in (None, ""):
		return DEFAULT_ENCOUNTER_DELAY
	return min(MAX_ENCOUNTER_DELAY, max(0, frappe.utils.cint(row[0][0])))


@frappe.whitelist()
def cockpit_choices():
	"""Map editors: the cockpits a space can belong to (all of them, not only mine)."""
	_require_map_editor()
	return sorted(_cockpit_tiles().values(), key=lambda c: c["title"])


@frappe.whitelist()
def new_meeting_url():
	"""Map editors: a ready meeting URL for a new space (#2094), on the site's Jitsi server with an
	unguessable room like the encounters get. The space creator fills it in; it stays editable.
	Also for people who build in their own spaces (#2437)."""
	_require_user()
	if not can_edit_map() and not ophice_spaces.buildable():
		frappe.throw(_("Only Ophice map editors can change the map."), frappe.PermissionError)
	# The same domain save_area checks against, so the ready URL always passes.
	return f"https://{_jitsi_domain()}/{_new_jitsi_room()}"


@frappe.whitelist(methods=["POST"])
def set_hide_details(hide=0):
	"""Show or hide what I am doing (place, chat, work, cockpit) in the people list."""
	_require_user()
	hide = frappe.utils.cint(hide)
	if hide:
		frappe.defaults.set_user_default(HIDE_KEY, "1", frappe.session.user)
		frappe.cache.hdel(COCKPIT_CACHE_KEY, frappe.session.user)
	else:
		frappe.defaults.clear_user_default(HIDE_KEY, frappe.session.user)
	return bool(hide)


# --- Show my name to guests (#2443, #2418 Decision 5): employees are anonymous figures to guests
# unless they switch this on (status menu); off for everyone, revocable any time.

NAME_TO_GUESTS_KEY = "phamos_ophice_name_to_guests"


def names_shown_to_guests(users):
	"""The users among `users` who show their name and photo to guests (one query)."""
	if not users:
		return set()
	return set(
		frappe.get_all(
			"DefaultValue",
			filters={"parent": ("in", list(users)), "defkey": NAME_TO_GUESTS_KEY, "defvalue": "1"},
			pluck="parent",
		)
	)


@frappe.whitelist(methods=["POST"])
def set_name_to_guests(on=0):
	"""Show my name and photo to guests, or not (the default)."""
	_require_user()
	if frappe.utils.cint(on):
		frappe.defaults.set_user_default(NAME_TO_GUESTS_KEY, "1", frappe.session.user)
	else:
		frappe.defaults.clear_user_default(NAME_TO_GUESTS_KEY, frappe.session.user)
	return bool(frappe.utils.cint(on))


def _as_instant(value):
	"""A stored time (the site's system time zone, no zone attached) as an ISO instant with its
	offset, so the browser computes "5 minutes ago" right in any time zone (AI review of !1301)."""
	if not value:
		return ""
	moment = get_datetime(value)
	if moment.tzinfo is None:
		moment = moment.replace(tzinfo=ZoneInfo(frappe.utils.get_system_timezone()))
	return moment.isoformat()


@frappe.whitelist()
def get_chat_options(user):
	"""Where I can chat with `user`: our direct message (if any) and our latest shared channels."""
	from phamos.api.issue_chat import _raven_user, channel_url

	_require_user()
	me = frappe.session.user
	if not _raven_user(me):
		frappe.throw(_("You can't chat: no Raven access."))
	other = _raven_user(user)
	if not other or user == me:
		frappe.throw(_("{0} can't chat: no Raven access.").format(frappe.utils.get_fullname(user)))
	dm_1, dm_2 = (me, user) if me > user else (user, me)
	dm = frappe.db.get_value(
		"Raven Channel",
		{"is_direct_message": 1, "dm_user_1": dm_1, "dm_user_2": dm_2},
		["name", "last_message_timestamp"],
		as_dict=True,
	)
	# Channels we are both members of; not threads, not archived, not temporary encounters.
	member = frappe.qb.DocType("Raven Channel Member")
	other_member = frappe.qb.DocType("Raven Channel Member").as_("other_member")
	channel = frappe.qb.DocType("Raven Channel")
	rows = (
		frappe.qb.from_(member)
		.join(other_member)
		.on(other_member.channel_id == member.channel_id)
		.join(channel)
		.on(channel.name == member.channel_id)
		.select(
			channel.name, channel.channel_name, channel.channel_description, channel.workspace, channel.type,
			channel.last_message_timestamp,
		)
		.where(member.user_id == _raven_user(me))
		.where(other_member.user_id == other)
		.where(channel.is_direct_message == 0)
		.where(channel.is_thread == 0)
		.where(channel.is_archived == 0)
		.where(channel.channel_name.not_like("encounter-%"))
		.orderby(channel.last_message_timestamp, order=frappe.qb.desc)
		.limit(RECENT_CHATS)
		.run(as_dict=True)
	)
	chats = [
		{
			# Issue and area chats describe themselves ("ISS-…: subject"); others go by their name.
			"label": (r.channel_description or r.channel_name or "").strip()[:80],
			"channel": r.name,
			"type": r.type,
			"last_message_at": _as_instant(r.last_message_timestamp),
			"url": channel_url(r.workspace, r.name),
		}
		for r in rows
	]
	return {
		"dm": {
			"channel": dm.name,
			"url": f"/raven/dm-channel/{dm.name}",
			"last_message_at": _as_instant(dm.last_message_timestamp),
		}
		if dm
		else None,
		"chats": chats,
	}


@frappe.whitelist(methods=["POST"])
def start_direct_message(user):
	"""Our direct message channel (Raven makes it if it does not exist yet), as a link."""
	from raven.api.raven_channel import create_direct_message_channel

	_require_user()
	return {"url": f"/raven/dm-channel/{create_direct_message_channel(user)}"}


# --- What someone works on right now (#2064): the running timer's Implementation.
#
# PM: the specific task is not important, the Implementation is. So the card names the
# Implementation and its customer; the GitLab issue is a small link; goal and task text stay
# private. Only a timer that runs now counts (a paused one does not).


def _working_on(users):
	"""user → {implementation, customer_name, project_name, url, issue} for running timers."""
	if not users:
		return {}
	record = frappe.qb.DocType("Timesheet Record")
	item = frappe.qb.DocType("Timesheet Record Item")
	employee = frappe.qb.DocType("Employee")
	rows = (
		frappe.qb.from_(record)
		.join(item)
		.on((item.parent == record.name) & (item.parenttype == "Timesheet Record"))
		.join(employee)
		.on(employee.name == record.employee)
		.select(employee.user_id, record.project, record.gitlab_issue, item.from_time)
		.where(employee.user_id.isin(list(users)))
		.where(record.docstatus == 0)
		.where(item.to_time.isnull())
		.orderby(item.from_time, order=frappe.qb.desc)
		.run(as_dict=True)
	)
	result = {}
	for row in rows:
		if row.user_id in result or not row.project:
			continue
		project = frappe.db.get_value("Project", row.project, ["project_name", "custom_implementation"], as_dict=True)
		if not project:
			continue
		card = {
			"implementation": project.custom_implementation or "",
			"customer_name": "",
			"project_name": project.project_name or row.project,
			"url": "",
			"issue": None,
		}
		if project.custom_implementation:
			customer = frappe.db.get_value("Implementation", project.custom_implementation, "customer")
			card["customer_name"] = (frappe.db.get_value("Customer", customer, "customer_name") if customer else "") or ""
			card["url"] = "/app/implementation/" + quote(project.custom_implementation, safe="")
		if row.gitlab_issue:
			title, url = frappe.db.get_value("GitLab Issue", row.gitlab_issue, ["title", "issue_url"]) or ("", "")
			if url and str(url).startswith("https://"):
				card["issue"] = {"title": title or row.gitlab_issue, "url": url}
		result[row.user_id] = card
	return result


# --- The cockpit someone is in (#2065).
#
# Every cockpit page sends cockpit_heartbeat while its tab is visible; the Redis hash keeps the
# latest one per user for COCKPIT_TTL seconds. Nothing in the database, no history; users who
# hide their details are not recorded at all.


def _cockpit_tiles():
	"""route → {title, logo} from the Apps screen tiles."""
	from phamos.cockpits.settings import COCKPITS

	tiles = {}
	for tile in frappe.get_hooks("add_to_apps_screen", app_name="phamos"):
		route = tile.get("route")
		if route in COCKPITS:
			tiles[route] = {"route": route, "title": _(tile.get("title") or route), "logo": tile.get("logo") or ""}
	return tiles


@frappe.whitelist()
def get_cockpits():
	"""The cockpits I may open from Ophice's shortcut bar (#2073): the Apps screen's, with their
	icons, Personal Cockpit first."""
	_require_user()
	tiles = _cockpit_tiles()
	cockpits = [{**c, "title": _(c["title"]), "logo": tiles.get(c["route"], {}).get("logo", "")} for c in _user_cockpits()]
	return sorted(cockpits, key=lambda c: c["route"] != "/personal-cockpit")


def _user_cockpits():
	"""The cockpits the session user may open, in the order of the Apps screen: the tiles whose
	route is a cockpit and whose permission check passes. (On develop this is
	phamos.www.spa_boot.user_cockpits, from the cockpit switcher #1955, which version-15 does not
	have yet.)"""
	from phamos.cockpits.settings import COCKPITS

	cockpits = []
	for tile in frappe.get_hooks("add_to_apps_screen", app_name="phamos"):
		route = tile.get("route")
		if route not in COCKPITS:
			continue
		check = tile.get("has_permission")
		try:
			allowed = not check or frappe.get_attr(check)()
		except Exception:
			# a broken check must not take Ophice's bar down; that cockpit is just not offered
			allowed = False
		if allowed:
			cockpits.append({"route": route, "title": tile.get("title") or route})
	return cockpits


@frappe.whitelist(methods=["POST"])
def cockpit_heartbeat(route):
	"""I am looking at the cockpit at `route` (its base route, e.g. /sales-cockpit)."""
	if frappe.session.user == "Guest" or not check_app_permission():
		return False
	user = frappe.session.user
	if route not in _cockpit_tiles() or _hides_details(user):
		frappe.cache.hdel(COCKPIT_CACHE_KEY, user)
		return False
	frappe.cache.hset(COCKPIT_CACHE_KEY, user, {"route": route, "ts": time.time()})
	return True


def _cockpits_now():
	"""user → {route, title, logo} for cockpit tabs seen within COCKPIT_TTL."""
	tiles = _cockpit_tiles()
	now = time.time()
	result = {}
	for user, entry in (frappe.cache.hgetall(COCKPIT_CACHE_KEY) or {}).items():
		user = frappe.safe_decode(user)
		if not isinstance(entry, dict) or now - entry.get("ts", 0) > COCKPIT_TTL or entry.get("route") not in tiles:
			frappe.cache.hdel(COCKPIT_CACHE_KEY, user)
			continue
		result[user] = tiles[entry["route"]]
	return result
