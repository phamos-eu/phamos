# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Who may enter an area of the Ophice map (phamos/phamos#2442, #2418 A).

One setting per area, `who_may_enter`, for three audiences:
- Guest: anonymous visitors through the public link (chip id "guest:<id>", or "Guest");
- Customer: a logged-in Website User (in the model now, not offered on the map yet);
- Employee: a System User.

Entering gives everything inside: the chips, the chat, the call and the channel. A closed area
is sent to everyone else as its outline, name and who may enter; the server stops chips at its
edge and sends nothing of what happens inside. Everything here runs on the server: the page only
draws what it gets.
"""

import hashlib
import hmac
import math

import frappe
from frappe import _

from phamos.api import ophice_dates as dates
from phamos.api import ophice_shapes as shapes

EVERYONE = "Everyone"
EMPLOYEES = "Employees only"
SPACE_PEOPLE = "This space's people"
ROLES = "Selected roles"
WHO_MAY_ENTER = (EVERYONE, EMPLOYEES, SPACE_PEOPLE, ROLES)

GUEST_PREFIX = "guest:"
AREA_DOCTYPE = "Ophice Area"
ROLE_FIELD = "enter_roles"
# Roles nobody picks for a room: everyone has them, or they mean nothing on the map.
HIDDEN_ROLES = ("Administrator", "Guest", "All", "Desk User")
# Someone else's meeting with a customer: closed to guests who were not invited (#2443).
CUSTOMER_MEETING = "Customer meeting"
# How far (in tiles) a chip found inside a closed area looks for a spot outside it.
PUSH_OUT_RADIUS = 25


def is_guest(user):
	return not user or user == "Guest" or user.startswith(GUEST_PREFIX)


def who_of(area):
	who = area.get("who_may_enter") or EVERYONE
	return who if who in WHO_MAY_ENTER else EMPLOYEES


def is_closed(area):
	"""Closed to someone at all: anything but Everyone."""
	return who_of(area) != EVERYONE


def _cache():
	"""Per request: the people of every space (a few bulk queries) and each user's roles."""
	local = frappe.local
	if not hasattr(local, "ophice_access"):
		local.ophice_access = {}
	return local.ophice_access


def clear_cache():
	"""After a change to spaces, owners or areas within the same request (and between tests)."""
	if hasattr(frappe.local, "ophice_access"):
		del frappe.local.ophice_access


def _spaces():
	"""Every space with its owners, once per request."""
	cache = _cache()
	if "spaces" not in cache:
		from phamos.api import ophice_spaces

		cache["spaces"] = ophice_spaces.spaces(include_all=True)
	return cache["spaces"]


def _space_people():
	"""{space: users}: the space's owners and the linked record's people (#2436). The same people
	who may build there."""
	cache = _cache()
	if "people" not in cache:
		from phamos.api import ophice_spaces

		rows = _spaces()
		cache["people"] = ophice_spaces.builders_of(rows) if rows else {}
	return cache["people"]


def space_names():
	return {s.name: s.space_name for s in _spaces()}


def _profile(user):
	"""(user type, roles) of a user, once per request; (None, {}) for an unknown or disabled one."""
	cache = _cache().setdefault("users", {})
	if user not in cache:
		row = frappe.db.get_value("User", user, ["user_type", "enabled"], as_dict=True, cache=True)
		enabled = bool(row and row.enabled)
		cache[user] = (row.user_type if enabled else None, set(frappe.get_roles(user)) if enabled else set())
	return cache[user]


def audience(user):
	"""Guest, Customer or Employee (#2418 Decision 1); None for an unknown or disabled user."""
	if is_guest(user):
		return "Guest"
	user_type, _roles = _profile(user)
	if user_type == "System User":
		return "Employee"
	if user_type == "Website User":
		return "Customer"
	return None


def roles_of(area):
	roles = area.get(ROLE_FIELD) or []
	return [r if isinstance(r, str) else r.get("role") for r in roles if r]


def may_enter(area, user):
	"""May this user (or guest, "guest:<id>") stand in the area and get what is inside it?
	A guest goes into a customer meeting only when invited (#2443): callers exempt that one."""
	if area.get("kind") == CUSTOMER_MEETING and is_guest(user):
		return False
	who = who_of(area)
	if who == EVERYONE:
		return True
	kind = audience(user)
	if kind in (None, "Guest"):
		return False
	if who == EMPLOYEES:
		return kind == "Employee"
	if who == SPACE_PEOPLE:
		space = area.get("space")
		return bool(space) and user in _space_people().get(space, ())
	if who == ROLES:
		return bool(set(roles_of(area)) & _profile(user)[1])
	return False


def label(area, names=None):
	"""Who may enter, for the hover text of a closed area: "Employees only", "Team Accounting only"."""
	who = who_of(area)
	if who == EVERYONE:
		return _("Everyone")
	if who == EMPLOYEES:
		return _("Employees only")
	if who == SPACE_PEOPLE:
		name = (names or {}).get(area.get("space")) or frappe.db.get_value(
			"Ophice Space", area.get("space"), "space_name"
		)
		return _("{0} only").format(name) if name else _("This space's people")
	roles = roles_of(area)
	return _("{0} only").format(", ".join(_(r) for r in roles)) if roles else _("Nobody")


def attach_roles(areas):
	"""Each area row gets its `enter_roles` as a list of role names (one bulk query)."""
	names = [a.name for a in areas if who_of(a) == ROLES]
	by_area = {}
	if names:
		for row in frappe.get_all(
			"Has Role",
			filters={"parenttype": AREA_DOCTYPE, "parentfield": ROLE_FIELD, "parent": ("in", names)},
			fields=["parent", "role"],
			order_by="idx asc",
		):
			by_area.setdefault(row.parent, []).append(row.role)
	for area in areas:
		area[ROLE_FIELD] = by_area.get(area.name, [])
	return areas


# --- Closed areas on the map


def closed_areas():
	"""The live areas that are closed to someone, with what the checks need. Read on every move
	and heartbeat: once per request."""
	cache = _cache()
	if "closed" not in cache:
		cache["closed"] = _read_closed_areas()
	return cache["closed"]


def _read_closed_areas():
	# Customer meetings too: closed to guests unless invited (#2443).
	rows = frappe.get_all(
		AREA_DOCTYPE,
		or_filters={"who_may_enter": ("!=", EVERYONE), "kind": CUSTOMER_MEETING},
		fields=["name", "title", "kind", "x", "y", "width", "height", "shape", "points", "space", "who_may_enter", "start_date", "end_date"],
	)
	if not rows:
		return []
	space_dates = {
		s.name: s
		for s in frappe.get_all("Ophice Space", fields=["name", "start_date", "end_date"])
	}
	live = []
	for row in rows:
		row.start_date, row.end_date = dates.day(row.start_date), dates.day(row.end_date)
		space = space_dates.get(row.space)
		if space and not dates.is_live({"start_date": dates.day(space.start_date), "end_date": dates.day(space.end_date)}):
			continue
		if dates.is_live(row):
			live.append(row)
	return attach_roles(live)


def _centre_in(area, x, y):
	"""The chip at x, y (its top-left tile corner) stands in the area: its centre lies inside."""
	return shapes.contains(area, x + 0.5, y + 0.5)


def walls_at(x, y, user, closed=None, exempt=()):
	"""The closed areas at this spot that this user may not enter. `exempt`: names of areas this
	user may stand in anyway (a guest's invited customer meeting, #2443)."""
	closed = closed_areas() if closed is None else closed
	return [a for a in closed if a.name not in exempt and _centre_in(a, x, y) and not may_enter(a, user)]


def sees_spot(x, y, user, closed):
	"""What happens at this spot may reach this user: not inside an area closed to them."""
	return not any(_centre_in(a, x, y) and not may_enter(a, user) for a in closed)


def stop_at_edge(user, old, new, cols, rows, closed=None, exempt=()):
	"""Where a chip that wants to go from `old` to `new` may stand (#2442): `new` unless that lies in
	an area closed to the user; then `old` (it stops at the edge); and when `old` is inside one too
	(the area closed while they stood in it, a stored spot), the nearest spot outside."""
	closed = closed_areas() if closed is None else closed
	if not closed or not walls_at(new[0], new[1], user, closed, exempt):
		return new
	if old and not walls_at(old[0], old[1], user, closed, exempt):
		return old
	return push_out(user, new, cols, rows, closed, exempt)


def push_out(user, spot, cols, rows, closed, exempt=()):
	"""The nearest whole-tile spot around `spot` outside every area closed to the user."""
	x0, y0 = spot
	for radius in range(1, PUSH_OUT_RADIUS + 1):
		ring = [
			(dx, dy)
			for dx in range(-radius, radius + 1)
			for dy in range(-radius, radius + 1)
			if max(abs(dx), abs(dy)) == radius
		]
		for dx, dy in sorted(ring, key=lambda d: math.hypot(*d)):
			x, y = round(x0) + dx, round(y0) + dy
			if 0 <= x <= cols - 1 and 0 <= y <= rows - 1 and not walls_at(x, y, user, closed, exempt):
				return (float(x), float(y))
	# Nowhere near: the start spot, else the first free tile from the top-left corner.
	from phamos.api import ophice

	start = ophice._start_spot(user)
	if not walls_at(start["x"], start["y"], user, closed, exempt):
		return (start["x"], start["y"])
	for y in range(rows):
		for x in range(cols):
			if not walls_at(x, y, user, closed, exempt):
				return (float(x), float(y))
	return (0.0, 0.0)


def may_set_access(area, user=None):
	"""Map Editors, and the owners of the area's space (#2442)."""
	from phamos.api import ophice

	user = user or frappe.session.user
	if is_guest(user):
		return False
	if ophice.can_edit_map(user):
		return True
	space = area.get("space")
	row = next((s for s in _spaces() if s.name == space), None) if space else None
	return bool(row) and user in (row.owners or [])


def check_roles(roles):
	"""Roles an area can be opened to: existing, enabled, not one everyone has."""
	for role in roles:
		if role in HIDDEN_ROLES or not frappe.db.exists("Role", {"name": role, "disabled": 0}):
			frappe.throw(_("Unknown role: {0}").format(role))


def may_change_outside(area, user=None):
	"""Delete, move or reshape an area closed to me: only Map Editors and its space's owners
	(#2442 review). Builders of the space who may not enter it would otherwise push the people
	inside out into view, or burn their kept chats."""
	user = user or frappe.session.user
	return may_enter(area, user) or may_set_access(area, user)


def clean_access(who, roles):
	"""(who_may_enter, [roles]) from what the page sent."""
	who = who or EVERYONE
	if who not in WHO_MAY_ENTER:
		frappe.throw(_("Unknown choice for who may enter."))
	if isinstance(roles, str):
		try:
			roles = frappe.parse_json(roles) if roles.strip() else []
		except ValueError:
			roles = []
	roles = [r for r in (roles or []) if isinstance(r, str)]
	if who != ROLES:
		return who, []
	clean = list(dict.fromkeys(roles))
	check_roles(clean)
	if not clean:
		frappe.throw(_("Pick at least one role that may enter."))
	return who, clean


@frappe.whitelist()
def role_choices():
	"""Roles a room can be opened to (for "Selected roles"): desk roles, not the automatic ones."""
	from phamos.api import ophice

	ophice._require_user()
	return frappe.get_all(
		"Role",
		filters={"disabled": 0, "desk_access": 1, "name": ("not in", HIDDEN_ROLES)},
		pluck="name",
		order_by="name asc",
		limit=500,
	)


# Fields of a closed area everybody gets: where it is, what it is called, who may enter. Nothing
# of what is inside (call, chat, channel, cockpit link).
OUTSIDE_FIELDS = (
	"name", "title", "x", "y", "width", "height", "shape", "points", "color_hue", "kind", "space",
	"start_date", "end_date", "who_may_enter",
)


def _hide_room(row):
	"""The call's room name stays on the server (#2445): the page asks join_call for it when it
	steps in. `call_id` tells the page the room changed, without naming it."""
	room = row.pop("jitsi_room", None)
	row.pop("meeting_url", None)
	row["has_call"] = 1 if room else 0
	# Keyed with a secret: a hand-typed room ("teamstandup") cannot be guessed back from it.
	row["call_id"] = _call_id(row.get("jitsi_domain"), room) if room else ""


CALL_ID_PURPOSE = b"phamos.ophice.call_id"


def _call_id_key():
	"""A key for call ids only, derived from the site's secret (never the secret itself, so a
	call id says nothing about keys used elsewhere)."""
	from frappe.utils.password import get_encryption_key

	return hmac.new(get_encryption_key().encode(), CALL_ID_PURPOSE, hashlib.sha256).digest()


def _call_id(domain, room):
	return hmac.new(_call_id_key(), f"{domain}/{room}".encode(), hashlib.sha256).hexdigest()[:12]


def view_for(areas, user, names=None):
	"""The areas as this user gets them: whole if they may enter, else only from outside. Each says
	whether this user may change who may enter it."""
	from phamos.api import ophice

	names = space_names() if names is None else names
	editor = not is_guest(user) and ophice.can_edit_map(user)
	owners = {s.name: set(s.owners or []) for s in _spaces()} if not editor else {}
	result = []
	for area in areas:
		if may_enter(area, user):
			row = dict(area)
			row["closed"] = 0
			_hide_room(row)
		else:
			row = {k: area.get(k) for k in OUTSIDE_FIELDS}
			row["closed"] = 1
		if is_closed(area):
			row["enter_label"] = label(area, names)
		# The roles are in the hover text anyway; the dialog needs them to keep them.
		row[ROLE_FIELD] = roles_of(area)
		row["can_set_access"] = 1 if editor or user in owners.get(area.get("space"), ()) else 0
		result.append(frappe._dict(row))
	return result
