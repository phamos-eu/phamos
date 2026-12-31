# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Fog of war on the Ophice map (phamos/phamos#2090): places a person has not been to stay covered,
and people they have not met yet stay hidden (#2485).

The page draws the fog and clears it as the chip walks; it sends the newly cleared blocks here now
and then. The fog is only for looks: who may enter an area is decided by ophice_access.

Personal data (an indirect trace of where someone walked), so as little as possible:
- one row per person (Ophice Fog), which no role may read; a page only ever gets its own user's;
- coarse blocks of BLOCK x BLOCK tiles and the names of who they met, without times or order;
- nothing is recorded while the fog is off (Ophice Settings) or lifted (per person);
- the row, and their name in the others' rows, goes when the person leaves (user disabled or
  deleted).
"""

import json
import math

import frappe
from frappe import _

from phamos.api import ophice_dates as dates
from phamos.api import ophice_spaces

FOG_DOCTYPE = "Ophice Fog"
EVENT_FOG = "ophice_fog"
# The map in blocks, for the biggest grid there can be (GRID_LIMITS in ophice.py: 120 x 80 tiles), so
# a growing grid never moves a bit. The same numbers are in ophice_frontend/src/utils/fog.js.
BLOCK = 2
BLOCK_COLS = 60
BLOCK_ROWS = 40
BLOCKS = BLOCK_COLS * BLOCK_ROWS
RADIUS_DEFAULT = 5
# At least a bit more than the distance at which people meet (2 tiles).
RADIUS_LIMITS = (3, 20)


def _ophice():
	# Imported late: phamos.api.ophice imports this module.
	from phamos.api import ophice

	return ophice


# --- Settings


def is_on():
	return bool(frappe.db.get_single_value(ophice_spaces.SETTINGS_DOCTYPE, "fog"))


def radius():
	"""How far around the chip the fog clears, in tiles."""
	stored = frappe.utils.cint(frappe.db.get_single_value(ophice_spaces.SETTINGS_DOCTYPE, "fog_radius"))
	low, high = RADIUS_LIMITS
	return max(low, min(high, stored or RADIUS_DEFAULT))


# --- Blocks: a set of blocks is one int, bit = row * BLOCK_COLS + column


def decode(text):
	try:
		return int(text or "0", 16) & ((1 << BLOCKS) - 1)
	except ValueError:
		return 0


def encode(bits):
	return f"{bits:x}"


def _bit(col, row):
	return 1 << (row * BLOCK_COLS + col)


def circle(x, y, r):
	"""The blocks whose middle lies within r tiles of a chip at x, y (its middle), and its own."""
	cx, cy = x + 0.5, y + 0.5
	bits = 0
	for row in range(max(0, int((cy - r) // BLOCK)), min(BLOCK_ROWS - 1, int((cy + r) // BLOCK)) + 1):
		for col in range(max(0, int((cx - r) // BLOCK)), min(BLOCK_COLS - 1, int((cx + r) // BLOCK)) + 1):
			if math.hypot((col + 0.5) * BLOCK - cx, (row + 0.5) * BLOCK - cy) <= r:
				bits |= _bit(col, row)
	return bits | _bit(min(BLOCK_COLS - 1, int(cx // BLOCK)), min(BLOCK_ROWS - 1, int(cy // BLOCK)))


def land(record):
	"""The blocks a rectangle (space or area) touches."""
	x, y, width, height = ophice_spaces.box(record)
	bits = 0
	for row in range(max(0, int(y // BLOCK)), min(BLOCK_ROWS, math.ceil((y + height) / BLOCK))):
		for col in range(max(0, int(x // BLOCK)), min(BLOCK_COLS, math.ceil((x + width) / BLOCK))):
			bits |= _bit(col, row)
	return bits


def inside(record):
	"""The blocks that lie wholly inside a rectangle: what a new space covers, so the ground beside it
	stays clear. A space too small for that: the blocks it touches."""
	x, y, width, height = ophice_spaces.box(record)
	bits = 0
	for row in range(max(0, math.ceil(y / BLOCK)), min(BLOCK_ROWS, int((y + height) // BLOCK))):
		for col in range(max(0, math.ceil(x / BLOCK)), min(BLOCK_COLS, int((x + width) // BLOCK))):
			bits |= _bit(col, row)
	return bits or land(record)


# --- One person's fog


def _row(user, for_update=False):
	return frappe.db.get_value(
		FOG_DOCTYPE, {"user": user}, ["name", "cleared", "met", "lifted"], as_dict=True, for_update=for_update
	)


def _first_row(user):
	"""The first time under the fog: only the ground around where the chip stood last is clear, and
	nobody is met (earlier encounters do not count, #2090)."""
	at = _ophice()._stored_position() if user == frappe.session.user else None
	doc = {"doctype": FOG_DOCTYPE, "user": user, "cleared": encode(circle(at["x"], at["y"], radius()) if at else 0)}
	frappe.db.savepoint("ophice_fog")
	try:
		frappe.get_doc(doc).insert(ignore_permissions=True)  # no role may write it: the map does
	except (frappe.UniqueValidationError, frappe.DuplicateEntryError):
		# Another tab of the same person was faster.
		frappe.db.rollback(save_point="ophice_fog")
		frappe.clear_last_message()
	# A locking read sees that tab's row; a plain one still looks at the moment before it.
	return _row(user, for_update=True)


def _home(user, spaces):
	"""Always clear, never stored: my own spaces and my team's. Not the Office, which is the whole
	old map."""
	bits = 0
	for space in spaces:
		if space.space_type != "Office" and user in (space.owners or []):
			bits |= land(space)
	# `spaces` holds the ones on the map now: a team space that is only planned stays a surprise.
	live = {space.name for space in spaces}
	for space in ophice_spaces._team_spaces_of(user):
		if space.name in live:
			bits |= land(space)
	return bits


def _met(row):
	try:
		met = json.loads(row.met or "[]")
	except ValueError:
		met = []
	return set(met) if isinstance(met, list) else set()


def _colleagues(user):
	"""My own team counts as met from the start; looked up each time, so it follows the teams."""
	teams = ophice_spaces._teams_of(user)
	if not teams:
		return set()
	employees = set(
		frappe.get_all("Team Members", filters={"parenttype": "Team", "parent": ("in", list(teams))}, pluck="employee")
	)
	for team in frappe.get_all("Team", filters={"name": ("in", list(teams))}, fields=["team_lead", "co_team_lead"]):
		employees.update((team.team_lead, team.co_team_lead))
	employees.discard(None)
	if not employees:
		return set()
	users = frappe.get_all(
		"Employee", filters={"name": ("in", list(employees)), "status": "Active", "user_id": ("is", "set")}, pluck="user_id"
	)
	return set(users) - {user}


def known_people():
	"""Who the session user may see anywhere on the map, or None when that is everyone (no fog, or
	lifted). For the search."""
	if not is_on():
		return None
	user = frappe.session.user
	row = _row(user)
	if row and row.lifted:
		return None
	return (_met(row) if row else set()) | _colleagues(user) | {user}


def meet(*users):
	"""These people stand together and their chat opened: from now on they see each other's chip,
	flag and edge marker."""
	if not is_on():
		return
	# Always in the same order, so two pages opening the same chat never wait for each other.
	for user in sorted(users):
		others = set(users) - {user}
		row = _row(user) or _first_row(user)
		if row.lifted or others <= _met(row):
			continue
		row = _row(user, for_update=True)
		frappe.db.set_value(
			FOG_DOCTYPE, row.name, "met", json.dumps(sorted(_met(row) | others)), update_modified=False
		)


def for_guest(x, y):
	"""The fog for a guest at x, y (#2486), or None while it is off. What a guest has cleared and whom
	they met stays in their page and ends with the visit; nothing about it is stored here. `land`: the
	space they stand in (its box only), which clears as a whole."""
	if not is_on():
		return None
	space = ophice_spaces.land_at(x, y)
	return {"radius": radius(), "land": dict(zip(("x", "y", "width", "height"), ophice_spaces.box(space))) if space else None}


def for_page(spaces):
	"""The session user's fog for the map, or None while the fog is off. Call it before the chip's
	stored position changes: the first time, the ground around it is clear."""
	if not is_on():
		return None
	user = frappe.session.user
	row = _row(user) or _first_row(user)
	return {
		"cleared": encode(decode(row.cleared) | _home(user, spaces)),
		"met": sorted(_met(row) | _colleagues(user)),
		"lifted": bool(row.lifted),
		"radius": radius(),
	}


def _blocks(blocks):
	if isinstance(blocks, str):
		try:
			blocks = json.loads(blocks)
		except ValueError:
			blocks = None
	if not isinstance(blocks, list) or len(blocks) > BLOCKS:
		frappe.throw(_("Invalid request."))
	bits = 0
	for block in blocks:
		if isinstance(block, int) and 0 <= block < BLOCKS:
			bits |= 1 << block
	return bits


@frappe.whitelist(methods=["POST"])
def clear_fog(blocks):
	"""The page cleared these blocks (a list of their numbers): keep them for this user."""
	_ophice()._require_user()
	bits = _blocks(blocks)
	row = _row(frappe.session.user, for_update=True) if is_on() else None
	if not row or row.lifted:
		return False
	known = decode(row.cleared)
	if bits | known != known:
		# Not even "last changed" is kept.
		frappe.db.set_value(FOG_DOCTYPE, row.name, "cleared", encode(known | bits), update_modified=False)
	return True


@frappe.whitelist(methods=["POST"])
def set_fog_lifted(lifted):
	"""See the whole map ("Lift the fog"), or go back under the fog as it was."""
	_ophice()._require_user()
	if not is_on():
		return False
	user = frappe.session.user
	row = _row(user) or _first_row(user)
	lifted = 1 if frappe.utils.cint(lifted) else 0
	frappe.db.set_value(FOG_DOCTYPE, row.name, "lifted", lifted, update_modified=False)
	return bool(lifted)


# --- A new space starts in fog (#2487), also on ground people had cleared: something new to discover


def on_space_saved(space):
	"""OphiceSpace.on_update. New on the map (created, reused, its start date came): fog for everyone
	but its owners. Moved: whoever had cleared it keeps it clear in its new spot, the others see fog.
	Another size, name or content brings no fog back; nor does the Office, the whole old map."""
	if space.space_type == "Office" or not dates.is_live(space):
		return
	before = space.get_doc_before_save()
	if not before or not dates.is_live(before):
		cover(space)
		return
	old, new = ophice_spaces.box(before), ophice_spaces.box(space)
	# A border dragged left or up changes the corner too: moved means the same size, or other ground.
	if old[:2] != new[:2] and (old[2:] == new[2:] or not ophice_spaces.overlap(before, space)):
		cover(space, moved_from=before)


def _covered_key():
	return f"ophice_fog_covered:{dates.today()}"


def _remember_covered():
	frappe.cache.set_value(_covered_key(), 1, expires_in_sec=2 * 24 * 60 * 60)


def cover_starting_today():
	"""Daily (hooks.py scheduler): the spaces whose start date is today turn up under fog. Once a day
	only: run again, it would take the ground from people who have been there since."""
	if frappe.cache.get_value(_covered_key(), expires=True):
		return
	# Only once it is stored: a run that failed may be repeated.
	frappe.db.after_commit.add(_remember_covered)
	for space in ophice_spaces.spaces():
		if space.start_date == dates.today() and space.space_type != "Office":
			cover(space)


def cover(space, moved_from=None):
	owners = {o if isinstance(o, str) else o.user for o in (space.get("owners") or [])}
	# Always clear for the team too (_home): nothing to store, but an open map does not know it yet.
	team = ophice_spaces.users_of_team(space.link_name) if space.space_type == "Team" else set()
	x, y, width, height = ophice_spaces.box(space)
	message = {"x": x, "y": y, "width": width, "height": height}
	ground = inside(space)
	was = inside(moved_from) if moved_from else 0
	# Off, the stored fog still follows (it may be switched on again); open maps show none.
	tell = is_on()
	# Always by user, like meet(): two requests never wait for each other.
	for user in frappe.get_all(FOG_DOCTYPE, pluck="user", order_by="user asc"):
		if user in owners:
			continue
		if user in team:
			if tell:
				frappe.publish_realtime(EVENT_FOG, {**message, "clear": True, "home": True}, user=user, after_commit=True)
			continue
		row = _row(user, for_update=True)
		if not row:
			continue
		cleared = decode(row.cleared)
		keeps = bool(was) and cleared & was == was
		after = cleared | ground if keeps else cleared & ~ground
		if after == cleared:
			continue
		frappe.db.set_value(FOG_DOCTYPE, row.name, "cleared", encode(after), update_modified=False)
		if not tell:
			continue
		# An open map follows at once.
		frappe.publish_realtime(EVENT_FOG, {**message, "clear": keeps}, user=user, after_commit=True)


# --- Someone leaves


def forget(user):
	frappe.db.delete(FOG_DOCTYPE, {"user": user})
	# And their name in what the others keep. A rough filter first (`_` matches any character), then
	# the real check.
	for name in frappe.get_all(FOG_DOCTYPE, filters={"met": ("like", f"%{user}%")}, pluck="name"):
		row = frappe.db.get_value(FOG_DOCTYPE, name, ["name", "met"], as_dict=True, for_update=True)
		met = _met(row) if row else set()
		if user in met:
			frappe.db.set_value(FOG_DOCTYPE, name, "met", json.dumps(sorted(met - {user})), update_modified=False)


def on_user_update(doc, method=None):
	if not doc.enabled and doc.has_value_changed("enabled"):
		forget(doc.name)


def on_user_trash(doc, method=None):
	# Before Frappe checks the links to the user: this row must not keep them from being deleted.
	forget(doc.name)
