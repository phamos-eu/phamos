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
	return frappe.get_all(
		SPACE_DOCTYPE,
		fields=["name", "space_name", "space_type", "link_doctype", "link_name", "x", "y", "width", "height"],
		order_by="creation asc",
		limit=MAX_SPACES,
	)


def spaces():
	"""Every space with its owners, oldest first: `owners` (user ids, each once) and `owner_rows`
	({user, full_name, source}). Disabled users (people who left) are no owners any more."""
	rows = _space_rows()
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
			}
		)
	return result


def _full_name(user):
	return frappe.get_cached_value("User", user, "full_name") or user


def space_for(candidate):
	"""The space that holds the whole candidate rectangle, or None."""
	return next((s for s in _space_rows() if inside(candidate, s)), None)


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
	for other in _space_rows():
		if other.name != doc.name and overlap(doc, other):
			frappe.throw(_("This overlaps the space {0}.").format(other.space_name))
	if not doc.is_new():
		for area in frappe.get_all(
			"Ophice Area", filters={"space": doc.name}, fields=["title", "x", "y", "width", "height"]
		):
			if not inside(area, doc):
				frappe.throw(_("The area {0} would end up outside the space. Move it first.").format(area.title))
	sync_owner_rows(doc)


def validate_area(doc):
	"""Ophice Area controller: an area lies inside its space. Without one (made in the Desk), the
	space it lies in is set; a site without any space gets "phamos office" first."""
	if not doc.space:
		found = space_for(doc) or (ensure_office() and space_for(doc))
		if not found:
			frappe.throw(_("Draw the area inside a space."))
		doc.space = found.name
		return
	space = frappe.db.get_value(SPACE_DOCTYPE, doc.space, ["space_name", "x", "y", "width", "height"], as_dict=True)
	if not space:
		frappe.throw(_("The space {0} no longer exists.").format(doc.space))
	if not inside(doc, space):
		frappe.throw(_("The area {0} must lie inside its space {1}.").format(doc.title, space.space_name))


# --- Office space (patch, and the first area on a site without spaces)


def ensure_office():
	"""Create "phamos office" over the whole grid when the site has no space yet, owned by every
	Map Editor, and put every area without a space into it. Returns its name (or None if the site
	already had spaces)."""
	if frappe.db.count(SPACE_DOCTYPE):
		return None
	cols, rows = _ophice()._grid()
	editors = frappe.get_all(
		"Has Role",
		filters={"role": _ophice().MAP_EDITOR_ROLE, "parenttype": "User"},
		pluck="parent",
		distinct=True,
		order_by="parent asc",
	)
	editors = [u for u in editors if u not in ("Administrator", "Guest") and frappe.db.get_value("User", u, "enabled")]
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
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value("Ophice Area", {"space": ("is", "not set")}, "space", doc.name, update_modified=False)
	return doc.name


# --- Map API (Map Editors)


def publish():
	"""Send the spaces to every map, once the change is committed. OphiceSpace.on_update and
	on_trash call it, so map, Desk and record syncs are all covered."""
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
def save_space(space_name, space_type, x=0, y=0, width=None, height=None, link_name=None, owners=None, name=None):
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
def get_spaces():
	"""The spaces as the map shows them (also sent as the ophice_spaces event)."""
	_ophice()._require_user()
	return public_spaces()
