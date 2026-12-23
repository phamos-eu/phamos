# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Fog of war on the Ophice map (phamos/phamos#2090): places a person has not been to stay covered.

The page draws the fog and clears it as the chip walks; it sends the newly cleared blocks here now
and then. The fog is only for looks: who may enter an area is decided by ophice_access.

Personal data (an indirect trace of where someone walked), so as little as possible:
- one row per person (Ophice Fog), which no role may read; a page only ever gets its own user's;
- coarse blocks of BLOCK x BLOCK tiles, without times or order;
- nothing is recorded while the fog is off (Ophice Settings) or lifted (per person);
- the row goes when the person leaves (user disabled or deleted).
"""

import json
import math

import frappe
from frappe import _

from phamos.api import ophice_spaces

FOG_DOCTYPE = "Ophice Fog"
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


# --- One person's fog


def _row(user, for_update=False):
	return frappe.db.get_value(
		FOG_DOCTYPE, {"user": user}, ["name", "cleared", "lifted"], as_dict=True, for_update=for_update
	)


def _first_row(user):
	"""The first time under the fog: only the ground around where the chip stood last is clear."""
	at = _ophice()._stored_position()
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


def for_page(spaces):
	"""The session user's fog for the map, or None while the fog is off. Call it before the chip's
	stored position changes: the first time, the ground around it is clear."""
	if not is_on():
		return None
	user = frappe.session.user
	row = _row(user) or _first_row(user)
	return {
		"cleared": encode(decode(row.cleared) | _home(user, spaces)),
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


# --- Someone leaves


def forget(user):
	frappe.db.delete(FOG_DOCTYPE, {"user": user})


def on_user_update(doc, method=None):
	if not doc.enabled and doc.has_value_changed("enabled"):
		forget(doc.name)


def on_user_trash(doc, method=None):
	# Before Frappe checks the links to the user: this row must not keep them from being deleted.
	forget(doc.name)
