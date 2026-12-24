# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Spaces on the Ophice map (phamos/phamos#2422, #2436).

A space is a rectangle of land with owners. Every area lies inside one space. Team and
Implementation spaces take their owners from the linked record (team lead and co-lead, account
manager) and follow it; Department, Personal and Office spaces have Manual owners set by Map
Editors. A space without owners shows "No owner" and only Map Editors can change it.

This child (A) lets Map Editors draw spaces; claiming personal spaces and building inside them
as an owner come with #2437.
"""

import json

import frappe
from frappe import _

from phamos.api import ophice_dates as dates

SPACE_DOCTYPE = "Ophice Space"
OWNER_DOCTYPE = "Ophice Space Owner"
SETTINGS_DOCTYPE = "Ophice Settings"
SPACE_TYPES = ("Personal", "Team", "Department", "Implementation", "Office")
# The record a space of this type links to.
LINKED_TYPES = {"Team": "Team", "Department": "Department", "Implementation": "Implementation"}
OFFICE_NAME = "phamos office"
EVENT_SPACES = "ophice_spaces"
SPACE_NAME_LENGTH = 60
MAX_SPACES = 500
# Float slack when comparing rectangles (they are stored as floats).
EPS = 1e-9
# Default sizes (Ophice Settings), per type: (width, height) in tiles.
DEFAULT_SIZES = {
	"Personal": (10, 8),
	"Implementation": (16, 12),
	"Team": (20, 15),
	"Department": (40, 25),
}


def _ophice():
	# Imported late: phamos.api.ophice imports this module.
	from phamos.api import ophice

	return ophice


# --- Geometry


def box(record):
	return (
		frappe.utils.flt(record.get("x")),
		frappe.utils.flt(record.get("y")),
		frappe.utils.flt(record.get("width")),
		frappe.utils.flt(record.get("height")),
	)


def inside(inner, outer):
	"""Whether rectangle `inner` lies within rectangle `outer` (both dict-like with x/y/width/height)."""
	ix, iy, iw, ih = box(inner)
	ox, oy, ow, oh = box(outer)
	return ix >= ox - EPS and iy >= oy - EPS and ix + iw <= ox + ow + EPS and iy + ih <= oy + oh + EPS


def overlap(a, b):
	"""Whether two rectangles share ground (touching edges do not)."""
	ax, ay, aw, ah = box(a)
	bx, by, bw, bh = box(b)
	return ax < bx + bw - EPS and bx < ax + aw - EPS and ay < by + bh - EPS and by < ay + ah - EPS


# --- Reading


def _space_rows():
	"""Every space, ended and planned ones too (#2439), dates as "YYYY-MM-DD" or ""."""
	rows = frappe.get_all(
		SPACE_DOCTYPE,
		fields=[
			"name", "space_name", "space_type", "link_doctype", "link_name", "x", "y", "width", "height",
			"start_date", "end_date", "background_image",
		],
		order_by="creation asc",
		limit=MAX_SPACES,
	)
	for row in rows:
		row.start_date, row.end_date = dates.day(row.start_date), dates.day(row.end_date)
	return rows


def land_spaces():
	"""The spaces that hold land: live and planned ones. Ended spaces free their land (#2439)."""
	return [s for s in _space_rows() if not dates.is_ended(s)]


def land_at(x, y):
	"""The live space a chip at x, y stands in, or None. Not the Office, which is the whole old map."""
	cx, cy = x + 0.5, y + 0.5
	for row in _space_rows():
		if (
			row.space_type != "Office"
			and dates.is_live(row)
			and row.x <= cx < row.x + row.width
			and row.y <= cy < row.y + row.height
		):
			return row
	return None


def spaces(include_all=False):
	"""The live spaces with their owners, oldest first: `owners` (user ids, each once) and
	`owner_rows` ({user, full_name, source}). Disabled users (people who left) are no owners any
	more. `include_all`: planned and ended spaces too (#2439)."""
	rows = _space_rows()
	if not include_all:
		rows = [r for r in rows if dates.is_live(r)]
	owners = {}
	names = {}
	if rows:
		owner_rows = frappe.get_all(
			OWNER_DOCTYPE,
			filters={"parenttype": SPACE_DOCTYPE, "parent": ("in", [r.name for r in rows])},
			fields=["parent", "user", "source"],
			order_by="idx asc",
		)
		users = list({o.user for o in owner_rows})
		if users:
			names = dict(
				frappe.get_all("User", filters={"name": ("in", users), "enabled": 1}, fields=["name", "full_name"], as_list=True)
			)
		for row in owner_rows:
			if row.user in names:
				owners.setdefault(row.parent, []).append(row)
	for row in rows:
		row.owners = []
		row.owner_rows = []
		for o in owners.get(row.name, []):
			if o.user not in row.owners:
				row.owners.append(o.user)
			row.owner_rows.append({"user": o.user, "full_name": names.get(o.user) or o.user, "source": o.source or "Manual"})
	return rows


def public_spaces():
	"""The spaces as every map gets them: land, type, name and who owns them (name shown)."""
	result = []
	for row in spaces():
		result.append(
			{
				"name": row.name,
				"space_name": row.space_name,
				"space_type": row.space_type,
				"link_doctype": row.link_doctype or "",
				"link_name": row.link_name or "",
				"x": row.x,
				"y": row.y,
				"width": row.width,
				"height": row.height,
				"owners": row.owner_rows,
				"no_owner": 0 if row.owners else 1,
				"start_date": row.start_date,
				"end_date": row.end_date,
				"background_image": row.background_image or "",
			}
		)
	return result


def office():
	"""The Office space (the first one): it shows the map's own background (#2433)."""
	return frappe.db.get_value(SPACE_DOCTYPE, {"space_type": "Office"}, "name", order_by="creation asc")


@frappe.whitelist()
def far_summary():
	"""The far level (#2433): one small summary per live space, no areas or chips. People are
	counted where their chips stand now."""
	ophice = _ophice()
	ophice._require_user()
	rows = spaces()
	me = frappe.session.user
	chips = ophice._online() + ophice._dummies(me)
	mine = frappe.cache.hget(ophice.PRESENCE_CACHE_KEY, me)
	if isinstance(mine, dict) and not any(c.get("user") == me for c in chips):
		chips.append(mine)
	result = []
	for row in rows:
		people = sum(
			1 for c in chips
			if row.x <= frappe.utils.flt(c.get("x")) < row.x + row.width and row.y <= frappe.utils.flt(c.get("y")) < row.y + row.height
		)
		result.append(
			{
				"name": row.name,
				"space_name": row.space_name,
				"space_type": row.space_type,
				"x": row.x, "y": row.y, "width": row.width, "height": row.height,
				"owners": [o["full_name"] for o in row.owner_rows],
				"people": people,
			}
		)
	return result


def _require_may_dress(space):
	"""Owners and Map Editors set a space's background (#2433)."""
	_ophice()._require_user()
	if not frappe.db.exists(SPACE_DOCTYPE, space):
		frappe.throw(_("This space no longer exists."))
	if space not in movable():
		frappe.throw(_("Only the space's owners can change its background."), frappe.PermissionError)


def _set_space_background(space, url, keep=None):
	"""The space's image, and away with its earlier Files: only those attached to this space's
	field, never another File with the same URL (Frappe shares content between Files)."""
	frappe.db.set_value(SPACE_DOCTYPE, space, "background_image", url or None)
	for name in frappe.get_all(
		"File",
		filters={"attached_to_doctype": SPACE_DOCTYPE, "attached_to_name": space, "attached_to_field": "background_image"},
		pluck="name",
	):
		if name != keep:
			frappe.delete_doc("File", name, ignore_permissions=True, delete_permanently=True)
	publish()


@frappe.whitelist(methods=["POST"])
def upload_space_background(space):
	"""An image (multipart field "file") that fills this space on the map. The Office space has the
	map's own background, placed by Map Editors (upload_background)."""
	ophice = _ophice()
	_require_may_dress(space)
	if frappe.db.get_value(SPACE_DOCTYPE, space, "space_type") == "Office":
		frappe.throw(_("The office shows the map's background. Change it under \"Background\"."))
	upload = frappe.request.files.get("file") if frappe.request else None
	if not upload:
		frappe.throw(_("Choose an image first."))
	content = upload.stream.read(ophice.BACKGROUND_MAX_BYTES + 1)
	attach = {"attached_to_doctype": SPACE_DOCTYPE, "attached_to_name": space, "attached_to_field": "background_image"}
	file_doc, _size = ophice._image_file(content, upload.filename, attach=attach)
	_set_space_background(space, file_doc.file_url, keep=file_doc.name)
	return {"url": file_doc.file_url}


@frappe.whitelist(methods=["POST"])
def remove_space_background(space):
	_require_may_dress(space)
	if frappe.db.get_value(SPACE_DOCTYPE, space, "space_type") == "Office":
		frappe.throw(_("The office shows the map's background. Change it under \"Background\"."))
	_set_space_background(space, None)


def _full_name(user):
	return frappe.get_cached_value("User", user, "full_name") or user


def space_for(candidate):
	"""The space that holds the whole candidate rectangle at its dates, or None. Ended spaces hold
	nothing (#2439)."""
	found = [s for s in land_spaces() if dates.meet(candidate, s) and inside(candidate, s)]
	# Land used by two spaces at different times: the live one first, then the one that starts first.
	return min(found, key=lambda s: (not dates.is_live(s), s.start_date or ""), default=None)


def default_sizes():
	"""{type: [width, height]} from Ophice Settings; a missing or zero value uses the default."""
	# One query, uncached (a cache would outlive test rollbacks).
	stored = frappe.db.get_singles_dict(SETTINGS_DOCTYPE, cast=True)
	result = {}
	for kind, (width, height) in DEFAULT_SIZES.items():
		field = kind.lower()
		w = frappe.utils.cint(stored.get(f"{field}_width")) or width
		h = frappe.utils.cint(stored.get(f"{field}_height")) or height
		result[kind] = [w, h]
	return result


# --- Owners from the linked record


def _employee_user(employee):
	return frappe.db.get_value("Employee", employee, "user_id") if employee else None


def record_owners(space_type, link_name):
	"""The users who own a space of this type because of its linked record, in order."""
	if not link_name:
		return []
	users = []
	if space_type == "Team":
		lead, co_lead = frappe.db.get_value("Team", link_name, ["team_lead", "co_team_lead"]) or (None, None)
		users = [_employee_user(lead), _employee_user(co_lead)]
	elif space_type == "Implementation":
		users = [frappe.db.get_value("Implementation", link_name, "account_manager")]
	# Department has no lead field: its owners are set by Map Editors (Manual).
	result = []
	for user in users:
		if user and user not in result and frappe.db.get_value("User", user, "enabled"):
			result.append(user)
	return result


def sync_owner_rows(doc):
	"""Replace the space's Record rows by the linked record's owners; Manual rows stay."""
	wanted = record_owners(doc.space_type, doc.link_name) if doc.space_type in LINKED_TYPES else []
	# Manual rows stay, also for someone who is a record owner too: set by hand, they outlast
	# the record (a lead who steps down stays owner if an editor named them).
	manual = [row for row in doc.get("owners") or [] if row.source != "Record"]
	doc.set("owners", [])
	for user in wanted:
		doc.append("owners", {"user": user, "source": "Record"})
	seen = set()
	for row in manual:
		if row.user and row.user not in seen:
			seen.add(row.user)
			doc.append("owners", {"user": row.user, "source": "Manual"})


def on_record_update(doc, method=None):
	"""doc_event on Team and Implementation: the spaces linked to the record follow its people."""
	space_type = {"Team": "Team", "Implementation": "Implementation"}.get(doc.doctype)
	if not space_type:
		return
	names = frappe.get_all(
		SPACE_DOCTYPE, filters={"space_type": space_type, "link_name": doc.name}, pluck="name"
	)
	for name in names:
		space = frappe.get_doc(SPACE_DOCTYPE, name)
		before = [(r.user, r.source) for r in space.owners]
		sync_owner_rows(space)
		if [(r.user, r.source) for r in space.owners] != before:
			# Only the owners change: a space with broken land (say after a Desk fix) must not stop
			# the Team or Implementation from saving.
			space.flags.owners_only = True
			space.save(ignore_permissions=True)


# --- Validation (Ophice Space controller)


def validate_space(doc):
	if doc.flags.owners_only:
		sync_owner_rows(doc)
		return
	doc.space_name = (doc.space_name or "").strip()[:SPACE_NAME_LENGTH]
	if not doc.space_name:
		frappe.throw(_("Give the space a name."))
	# Only a public file of this site (#2433): an outside link would tell a stranger who opens the map.
	if doc.background_image and not str(doc.background_image).startswith("/files/"):
		frappe.throw(_("The background image must be an uploaded public file."))
	if doc.space_type not in SPACE_TYPES:
		frappe.throw(_("Unknown type of space."))
	doc.link_doctype = LINKED_TYPES.get(doc.space_type)
	if doc.link_doctype:
		if not doc.link_name:
			frappe.throw(_("Pick the {0} this space belongs to.").format(_(doc.link_doctype)))
		if not frappe.db.exists(doc.link_doctype, doc.link_name):
			frappe.throw(_("{0} {1} does not exist.").format(_(doc.link_doctype), doc.link_name))
	else:
		doc.link_name = None
	# Whole tiles: the default sizes are whole tiles, and spaces snap to them.
	doc.x, doc.y = round(frappe.utils.flt(doc.x)), round(frappe.utils.flt(doc.y))
	doc.width, doc.height = round(frappe.utils.flt(doc.width)), round(frappe.utils.flt(doc.height))
	cols, rows = _ophice()._grid()
	if doc.width < 1 or doc.height < 1:
		frappe.throw(_("A space is at least one tile wide and high."))
	if doc.x < 0 or doc.y < 0 or doc.x + doc.width > cols + EPS or doc.y + doc.height > rows + EPS:
		frappe.throw(_("The space must lie on the map ({0} × {1} tiles).").format(cols, rows))
	doc.start_date, doc.end_date = dates.clean(doc.start_date, doc.end_date)
	# Only land held at the same time: an ended space frees its land, a planned one holds it from
	# its start (#2439). An ended space itself needs no free land.
	if not dates.is_ended(doc):
		for other in land_spaces():
			if other.name != doc.name and dates.meet(doc, other) and overlap(doc, other):
				frappe.throw(_("This overlaps the space {0}.").format(other.space_name))
	if not doc.is_new() and not doc.flags.areas_move_along:
		for area in frappe.get_all(
			"Ophice Area", filters={"space": doc.name}, fields=["title", "x", "y", "width", "height"]
		):
			if not inside(area, doc):
				frappe.throw(_("The area {0} would end up outside the space. Move it first.").format(area.title))
	sync_owner_rows(doc)


def validate_area(doc):
	"""Ophice Area controller: an area lies inside its space. Without one (made in the Desk), the
	space it lies in is set; a site without any space gets "phamos office" first."""
	doc.start_date, doc.end_date = dates.clean(doc.start_date, doc.end_date)
	if not doc.space:
		found = space_for(doc) or (ensure_office() and space_for(doc))
		if not found:
			frappe.throw(_("Draw the area inside a space."))
		doc.space = found.name
		return
	space = frappe.db.get_value(
		SPACE_DOCTYPE, doc.space, ["space_name", "x", "y", "width", "height", "end_date"], as_dict=True
	)
	if not space:
		frappe.throw(_("The space {0} no longer exists.").format(doc.space))
	# An area that is on (or comes back) needs its space on too (#2439).
	if dates.is_ended(space) and not dates.is_ended(doc):
		frappe.throw(_("The space {0} has ended. Reuse it first.").format(space.space_name))
	if not inside(doc, space):
		frappe.throw(_("The area {0} must lie inside its space {1}.").format(doc.title, space.space_name))


# --- Office space (patch, and the first area on a site without spaces)


def map_editors():
	"""Enabled users with the Ophice Map Editor role (Administrator and Guest left out), by name."""
	editors = frappe.get_all(
		"Has Role",
		filters={"role": _ophice().MAP_EDITOR_ROLE, "parenttype": "User"},
		pluck="parent",
		distinct=True,
		order_by="parent asc",
	)
	return [u for u in editors if u not in ("Administrator", "Guest") and frappe.db.get_value("User", u, "enabled")]


def ensure_office():
	"""Create "phamos office" over the whole grid when the site has no space yet, owned by every
	Map Editor, and put every area without a space into it. Returns its name (or None if the site
	already had spaces)."""
	if frappe.db.count(SPACE_DOCTYPE):
		return None
	cols, rows = _ophice()._grid()
	editors = map_editors()
	doc = frappe.get_doc(
		{
			"doctype": SPACE_DOCTYPE,
			"space_name": OFFICE_NAME,
			"space_type": "Office",
			"x": 0,
			"y": 0,
			"width": cols,
			"height": rows,
			"owners": [{"user": u, "source": "Manual"} for u in editors],
			# The map's background is the office's (#2433).
			"background_image": _ophice()._background().get("url") or None,
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value("Ophice Area", {"space": ("is", "not set")}, "space", doc.name, update_modified=False)
	return doc.name


# --- Map API (Map Editors)


def publish():
	"""Send the spaces to every map, once the change is committed. OphiceSpace.on_update and
	after_delete call it, so map, Desk and record syncs are all covered."""
	frappe.publish_realtime(EVENT_SPACES, {"spaces": public_spaces()}, after_commit=True)


def _clean_users(users):
	if isinstance(users, str):
		try:
			users = json.loads(users or "[]")
		except ValueError:
			frappe.throw(_("Owners must be a list of users."))
	result = []
	for user in users or []:
		user = (user or "").strip() if isinstance(user, str) else ""
		if not user or user in result:
			continue
		if frappe.db.get_value("User", {"name": user, "enabled": 1}, "user_type") != "System User":
			frappe.throw(_("{0} cannot own a space.").format(user))
		result.append(user)
	return result


@frappe.whitelist(methods=["POST"])
def save_space(
	space_name, space_type, x=0, y=0, width=None, height=None, link_name=None, owners=None, name=None,
	start_date=None, end_date=None,
):
	"""Create or change a space (Map Editors only, #2436). `owners`: the Manual owners (a JSON list
	of users); owners from the linked record are added by the space itself."""
	ophice = _ophice()
	ophice._require_map_editor()
	if space_type not in SPACE_TYPES:
		frappe.throw(_("Unknown type of space."))
	size = default_sizes().get(space_type) or [1, 1]
	values = {
		"space_name": space_name,
		"space_type": space_type,
		"link_doctype": LINKED_TYPES.get(space_type),
		"link_name": (link_name or None) if space_type in LINKED_TYPES else None,
		"x": x,
		"y": y,
		"width": width if frappe.utils.flt(width) > 0 else size[0],
		"height": height if frappe.utils.flt(height) > 0 else size[1],
	}
	# Not sent: the dates stay; "" removes one (#2439).
	if start_date is not None:
		values["start_date"] = dates.day(start_date) or None
	if end_date is not None:
		values["end_date"] = dates.day(end_date) or None
	manual = _clean_users(owners) if owners is not None else None
	if name:
		if not frappe.db.exists(SPACE_DOCTYPE, name):
			frappe.throw(_("This space no longer exists."))
		doc = frappe.get_doc(SPACE_DOCTYPE, name)
		doc.update(values)
	else:
		if frappe.db.count(SPACE_DOCTYPE) >= MAX_SPACES:
			frappe.throw(_("Ophice has room for at most {0} spaces.").format(MAX_SPACES))
		doc = frappe.get_doc({"doctype": SPACE_DOCTYPE, **values})
	if manual is not None:
		record = [r for r in doc.get("owners") or [] if r.source == "Record"]
		doc.set("owners", [])
		for row in record:
			doc.append("owners", {"user": row.user, "source": "Record"})
		for user in manual:
			doc.append("owners", {"user": user, "source": "Manual"})
	doc.save(ignore_permissions=True) if name else doc.insert(ignore_permissions=True)
	return doc.name


@frappe.whitelist(methods=["POST"])
def delete_space(name):
	"""Remove an empty space (Map Editors only). A space with areas keeps them: they go first."""
	_ophice()._require_map_editor()
	if not frappe.db.exists(SPACE_DOCTYPE, name):
		return
	if frappe.db.exists("Ophice Area", {"space": name}):
		frappe.throw(_("Move or delete the areas of this space first."))
	frappe.delete_doc(SPACE_DOCTYPE, name, ignore_permissions=True)


@frappe.whitelist()
def space_choices(space_type):
	"""What a Map Editor picks from in the space dialog: the records of a type, and the users."""
	_ophice()._require_map_editor()
	doctype = LINKED_TYPES.get(space_type)
	records = []
	if doctype:
		title = {"Team": "team_name", "Department": "department_name"}.get(doctype)
		fields = ["name", f"{title} as title"] if title else ["name", "customer as title"]
		records = frappe.get_all(doctype, fields=fields, order_by="name asc", limit=500)
	users = frappe.get_all(
		"User",
		filters={"enabled": 1, "user_type": "System User", "name": ("not in", ("Administrator", "Guest"))},
		fields=["name", "full_name"],
		order_by="full_name asc",
		limit=1000,
	)
	return {"records": records, "users": users}


@frappe.whitelist()
def get_spaces(mine=0):
	"""The spaces as the map shows them (also sent as the ophice_spaces event). With `mine`: also
	where I may build and what I may move, and the grid (claiming may have grown it, #2437)."""
	ophice = _ophice()
	ophice._require_user()
	if not frappe.utils.cint(mine):
		return public_spaces()
	cols, rows = ophice._grid()
	space_rows = spaces()
	return {
		"spaces": public_spaces(),
		"buildable": buildable(rows=space_rows),
		"movable": movable(rows=space_rows),
		"cols": cols,
		"rows": rows,
	}


# --- Building in your own space (#2437)

# Kinds of area people build in their own spaces; the single kinds (start, guest area, Phriend)
# and cockpit spaces stay with Map Editors.
BUILDER_KINDS = ("Meeting",)
# A suggested spot farther than this from the related spaces (in tiles) is not "next to" them:
# the map grows at its edge instead.
NEAR_TILES = 6


def with_owners(space):
	"""A space row (name or dict) with its owners, as `spaces()` gives them."""
	name = space if isinstance(space, str) else space.name
	return next((s for s in open_spaces() if s.name == name), None)


def open_spaces():
	"""Live and planned spaces with their owners: owners prepare a planned space (#2439)."""
	return [s for s in spaces(include_all=True) if not dates.is_ended(s)]


def builders_of(rows):
	"""{space name: users who may build there besides Map Editors}: its owners and the linked
	record's people (the team's lead, co-lead and members; the department's employees). Personal
	and Office spaces: only their owners. A few bulk queries, however many spaces."""
	teams = {s.link_name for s in rows if s.space_type == "Team" and s.link_name}
	departments = {s.link_name for s in rows if s.space_type == "Department" and s.link_name}
	team_employees = {team: set() for team in teams}
	if teams:
		for row in frappe.get_all(
			"Team Members", filters={"parenttype": "Team", "parent": ("in", list(teams))}, fields=["parent", "employee"]
		):
			team_employees[row.parent].add(row.employee)
		for row in frappe.get_all(
			"Team", filters={"name": ("in", list(teams))}, fields=["name", "team_lead", "co_team_lead"]
		):
			team_employees[row.name].update(e for e in (row.team_lead, row.co_team_lead) if e)
	employees = set().union(*team_employees.values()) if team_employees else set()
	user_of, department_users = {}, {d: set() for d in departments}
	if employees or departments:
		filters = [["status", "=", "Active"]]
		or_filters = []
		if employees:
			or_filters.append(["name", "in", list(employees)])
		if departments:
			or_filters.append(["department", "in", list(departments)])
		for row in frappe.get_all(
			"Employee", filters=filters, or_filters=or_filters, fields=["name", "user_id", "department"]
		):
			user_of[row.name] = row.user_id
			if row.department in department_users:
				department_users[row.department].add(row.user_id)
	result = {}
	for s in rows:
		users = set(s.owners or [])
		if s.space_type == "Team" and s.link_name:
			users.update(user_of.get(e) for e in team_employees.get(s.link_name, ()))
		if s.space_type == "Department" and s.link_name:
			users.update(department_users.get(s.link_name, ()))
		users.discard(None)
		users.discard("")
		result[s.name] = users
	return result


def builders(space):
	"""Who may build in one space besides Map Editors (see `builders_of`)."""
	return builders_of([space])[space.name]


def buildable(user=None, rows=None):
	"""Names of the spaces this user may build in (every space for Map Editors)."""
	user = user or frappe.session.user
	rows = open_spaces() if rows is None else rows
	if _ophice().can_edit_map(user):
		return [s.name for s in rows]
	allowed = builders_of(rows)
	return [s.name for s in rows if user in allowed[s.name]]


def movable(user=None, rows=None):
	"""Names of the spaces this user may move: their own (owner), every space for Map Editors."""
	user = user or frappe.session.user
	rows = open_spaces() if rows is None else rows
	if _ophice().can_edit_map(user):
		return [s.name for s in rows]
	return [s.name for s in rows if user in (s.owners or [])]


def require_may_build(kind, area=None):
	"""Before anything else in save_area: refuse people who may not build at all. Map editors
	may; everyone else only meeting areas (also the area as it is now: a start, guest or cockpit
	area stays with map editors), with a space to build in, and the area's own space."""
	if _ophice().can_edit_map():
		return
	stored = frappe.db.get_value("Ophice Area", area, ["kind", "space"], as_dict=True) if area else None
	if kind not in BUILDER_KINDS or (stored and (stored.kind or "Meeting") not in BUILDER_KINDS):
		frappe.throw(_("Only Ophice map editors can place this kind of area."), frappe.PermissionError)
	if stored:
		row = with_owners(stored.space) if stored.space else None
		allowed = bool(row) and frappe.session.user in builders(row)
	else:
		allowed = bool(buildable())
	if not allowed:
		frappe.throw(_("You can only build inside your own spaces."), frappe.PermissionError)


def require_builder(space, kind, area=None):
	"""Refuse an area change unless the user may build there: in `space` (where the area goes)
	and in the space the area is in now. Map Editors may build everywhere."""
	ophice = _ophice()
	if ophice.can_edit_map():
		return
	user = frappe.session.user
	if kind not in BUILDER_KINDS:
		frappe.throw(_("Only Ophice map editors can place this kind of area."), frappe.PermissionError)
	targets = {space.name if space else None}
	if area:
		targets.add(frappe.db.get_value("Ophice Area", area, "space"))
	rows = [with_owners(name) if name else None for name in targets]
	if not all(rows):
		frappe.throw(_("You can only build inside your own spaces."), frappe.PermissionError)
	allowed = builders_of(rows)
	if any(user not in allowed[row.name] for row in rows):
		frappe.throw(_("You can only build inside your own spaces."), frappe.PermissionError)


def _lock_land():
	"""Claims and moves take land one at a time: lock the grid's row, so two people can't both
	find the same free spot before either has saved (#2437)."""
	ophice = _ophice()
	frappe.db.sql(
		"select name from `tabDefaultValue` where parent='__default' and defkey=%s for update", ophice.GRID_KEY
	)


# --- Claim a personal space


def personal_space_of(user=None):
	"""The personal space this user owns, if any."""
	user = user or frappe.session.user
	rows = frappe.get_all(
		SPACE_DOCTYPE,
		filters=[["space_type", "=", "Personal"], [OWNER_DOCTYPE, "user", "=", user]],
		pluck="name",
		limit=1,
	)
	return rows[0] if rows else None


def _teams_of(user):
	"""The teams a user is in or leads (names, a set)."""
	employee = frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "name")
	if not employee:
		return set()
	teams = set(
		frappe.get_all("Team Members", filters={"parenttype": "Team", "employee": employee}, pluck="parent")
	)
	teams.update(frappe.get_all("Team", filters={"team_lead": employee}, pluck="name"))
	teams.update(frappe.get_all("Team", filters={"co_team_lead": employee}, pluck="name"))
	return teams


def users_of_team(team):
	"""The users who are in this team or lead it (a set); the other way round of _teams_of."""
	doc = frappe.db.get_value("Team", team, ["team_lead", "co_team_lead"], as_dict=True) if team else None
	if not doc:
		return set()
	employees = set(frappe.get_all("Team Members", filters={"parenttype": "Team", "parent": team}, pluck="employee"))
	employees |= {doc.team_lead, doc.co_team_lead}
	employees = [employee for employee in employees if employee]
	filters = {"name": ("in", employees), "status": "Active", "user_id": ("is", "set")}
	return set(frappe.get_all("Employee", filters=filters, pluck="user_id")) if employees else set()


def _team_spaces_of(user):
	teams = _teams_of(user)
	if not teams:
		return []
	return frappe.get_all(
		SPACE_DOCTYPE,
		filters={"space_type": "Team", "link_name": ("in", list(teams))},
		fields=["name", "x", "y", "width", "height"],
	)


def _gap(a, b):
	"""Tiles of free land between two rectangles (0 when they touch or overlap)."""
	ax, ay, aw, ah = box(a)
	bx, by, bw, bh = box(b)
	dx = max(bx - (ax + aw), ax - (bx + bw), 0)
	dy = max(by - (ay + ah), ay - (by + bh), 0)
	return max(dx, dy)


def suggest_spot(width, height, anchors, near=NEAR_TILES):
	"""Free land of width × height next to the anchors (rectangles), nearest first.

	Returns (rect, grid): the rectangle, and the (cols, rows) the grid must have for it, which is
	bigger than today's when no free land lies within `near` tiles of an anchor: then the map grows
	at its right or bottom edge, just enough (#2422 Decision 6)."""
	ophice = _ophice()
	cols, rows = ophice._grid()
	taken = land_spaces()
	anchors = anchors or taken
	best = None
	for y in range(0, int(rows - height) + 1):
		for x in range(0, int(cols - width) + 1):
			rect = {"x": x, "y": y, "width": width, "height": height}
			if any(overlap(rect, t) for t in taken):
				continue
			gap = min((_gap(rect, a) for a in anchors), default=0)
			# Nearest to the anchors; then top-left, so the answer is stable.
			key = (gap, y, x)
			if best is None or key < best[0]:
				best = (key, rect)
	if best and best[0][0] <= near:
		return best[1], (cols, rows)
	# Grow at the edge: to the right of everything, level with the first anchor; or below.
	(_cmin, cmax), (_rmin, rmax) = ophice.GRID_LIMITS
	anchor = anchors[0] if anchors else {"x": 0, "y": 0, "width": 0, "height": 0}
	right = max([int(cols)] + [int(s.x + s.width) for s in taken])
	ay = int(max(0, min(frappe.utils.flt(anchor.get("y")), rows - height)))
	if right + width <= cmax and height <= rows:
		return {"x": right, "y": ay, "width": width, "height": height}, (right + width, rows)
	bottom = max([int(rows)] + [int(s.y + s.height) for s in taken])
	ax = int(max(0, min(frappe.utils.flt(anchor.get("x")), cols - width)))
	if bottom + height <= rmax and width <= cols:
		return {"x": ax, "y": bottom, "width": width, "height": height}, (cols, bottom + height)
	if best:
		return best[1], (cols, rows)
	frappe.throw(_("There is no free land left on the map. Ask a map editor."))


def _personal_anchors(user):
	"""Where a personal space should go: next to my team's space, else the other personal spaces."""
	return _team_spaces_of(user) or frappe.get_all(
		SPACE_DOCTYPE, filters={"space_type": "Personal"}, fields=["name", "x", "y", "width", "height"]
	)


@frappe.whitelist()
def suggest_personal_space():
	"""The spot my personal space would get, to show on the map before I confirm."""
	ophice = _ophice()
	ophice._require_user()
	if personal_space_of():
		frappe.throw(_("You already have a personal space."))
	width, height = default_sizes()["Personal"]
	rect, (cols, rows) = suggest_spot(width, height, _personal_anchors(frappe.session.user))
	return {**rect, "cols": cols, "rows": rows}


def _grow_grid(cols, rows):
	ophice = _ophice()
	now_cols, now_rows = ophice._grid()
	if cols > now_cols or rows > now_rows:
		ophice._store_grid(max(cols, now_cols), max(rows, now_rows), after_commit=True)


@frappe.whitelist(methods=["POST"])
def claim_space(x, y):
	"""Claim my personal space at the suggested spot (#2437): one per user, no Map Editor needed.
	A spot beyond today's edge grows the map just enough."""
	ophice = _ophice()
	ophice._require_user()
	user = frappe.session.user
	# One per user, also when two tabs confirm at once.
	frappe.db.get_value("User", user, "name", for_update=True)
	if personal_space_of(user):
		frappe.throw(_("You already have a personal space."))
	_lock_land()
	width, height = default_sizes()["Personal"]
	# Only the spot the system suggests (shown on the map before confirming): nobody grows the
	# map for everyone by picking a far corner. Someone else may have taken it in between.
	rect, (cols, rows) = suggest_spot(width, height, _personal_anchors(user))
	if (rect["x"], rect["y"]) != (frappe.utils.cint(x), frappe.utils.cint(y)):
		frappe.throw(_("This spot is no longer free. Look at the new suggestion."))
	_grow_grid(cols, rows)
	doc = frappe.get_doc(
		{
			"doctype": SPACE_DOCTYPE,
			"space_name": _full_name(user),
			"space_type": "Personal",
			**rect,
			"owners": [{"user": user, "source": "Manual"}],
		}
	).insert(ignore_permissions=True)
	return doc.name


# --- Move a space


@frappe.whitelist(methods=["POST"])
def move_space(name, x, y):
	"""Move a space to other free land; its areas move along (#2437). Owners move their own
	spaces, Map Editors any space. Never onto another space."""
	ophice = _ophice()
	ophice._require_user()
	if not frappe.db.exists(SPACE_DOCTYPE, name):
		frappe.throw(_("This space no longer exists."))
	if name not in movable():
		frappe.throw(_("Only the space's owners can move it."), frappe.PermissionError)
	_lock_land()
	doc = frappe.get_doc(SPACE_DOCTYPE, name)
	dx = frappe.utils.cint(x) - frappe.utils.cint(doc.x)
	dy = frappe.utils.cint(y) - frappe.utils.cint(doc.y)
	if not dx and not dy:
		return name
	doc.x, doc.y = doc.x + dx, doc.y + dy
	# Its areas are checked once they have moved too (below).
	doc.flags.areas_move_along = True
	doc.save(ignore_permissions=True)
	move_areas_along(name, dx, dy)
	ophice._publish_areas()
	return name


def shifted(area, dx, dy):
	"""x, y and polygon points of an area moved by dx, dy (a dict of the changed values)."""
	values = {"x": frappe.utils.flt(area.x) + dx, "y": frappe.utils.flt(area.y) + dy}
	points = area.points
	if points:
		try:
			points = json.loads(points) if isinstance(points, str) else points
			values["points"] = json.dumps([[p[0] + dx, p[1] + dy] for p in points], separators=(",", ":"))
		except (TypeError, ValueError, IndexError):
			# Moving the box without its corners would tear the area apart.
			frappe.throw(_("The area {0} has broken corner points. Ask a map editor.").format(area.name))
	return values


def move_areas_along(space, dx, dy):
	"""Every area of a space moves with it (#2437; also on reuse at another spot, #2439)."""
	for area in frappe.get_all("Ophice Area", filters={"space": space}, fields=["name", "x", "y", "points"]):
		frappe.db.set_value("Ophice Area", area.name, shifted(area, dx, dy))
