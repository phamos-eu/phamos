# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Planned and ended areas and spaces, and reusing them (phamos/phamos#2439, #2422 Decision 4).

Nothing that ends is deleted: an ended area or space leaves the map and is listed here for its
owners (areas: whoever may build in its space) and Map Editors. Reuse gives it new dates; it
comes back as it was, at the same spot if the land is free then, else at a free spot nearby."""

import frappe
from frappe import _

from phamos.api import ophice_dates as dates
from phamos.api import ophice_spaces

def _ophice():
	from phamos.api import ophice

	return ophice


def _space_item(space):
	return {
		"kind": "space",
		"name": space.name,
		"title": space.space_name,
		"type": space.space_type,
		"start_date": space.start_date,
		"end_date": space.end_date,
		"status": dates.status(space),
	}


def _area_item(area, space):
	# Its dates within its space's: an area in an ended space has ended too.
	on = dates.narrowed(area, space)
	return {
		"kind": "area",
		"name": area.name,
		"title": area.title,
		"type": area.kind,
		"space": area.space or "",
		"space_name": space.space_name if space else "",
		"start_date": on["start_date"],
		"end_date": on["end_date"],
		"status": dates.status(on),
	}


def _may_reuse_space(space, user, editor):
	return editor or user in (space.owners or [])


def _may_reuse_area(area, space, builders, user, editor):
	if editor:
		return True
	return bool(space) and area.kind in ophice_spaces.BUILDER_KINDS and user in builders.get(space.name, ())


@frappe.whitelist()
def get_history():
	"""My planned and ended areas and spaces: planned by start date, ended newest first."""
	ophice = _ophice()
	ophice._require_user()
	user, editor = frappe.session.user, ophice.can_edit_map()
	all_spaces = ophice_spaces.spaces(include_all=True)
	by_name = {s.name: s for s in all_spaces}
	builders = {} if editor else ophice_spaces.builders_of(all_spaces)
	items = [_space_item(s) for s in all_spaces if not dates.is_live(s) and _may_reuse_space(s, user, editor)]
	for area in ophice._all_areas():
		space = by_name.get(area.space)
		item = _area_item(area, space)
		if item["status"] != "Live" and _may_reuse_area(area, space, builders, user, editor):
			items.append(item)
	planned = sorted((i for i in items if i["status"] == "Planned"), key=lambda i: (i["start_date"], i["title"]))
	ended = sorted((i for i in items if i["status"] == "Ended"), key=lambda i: (i["end_date"], i["title"]), reverse=True)
	return {"planned": planned, "ended": ended}


class LandTaken(frappe.ValidationError):
	"""The land is taken at the new dates: the page then offers a free spot (reuse_spot)."""


def _land_taken():
	frappe.throw(
		_("The land is taken at these dates. Reuse it at another free spot."), title=_("No room here"), exc=LandTaken
	)


def _load(kind, name):
	"""The document and whether I may reuse it, refused otherwise."""
	ophice = _ophice()
	ophice._require_user()
	user, editor = frappe.session.user, ophice.can_edit_map()
	if kind == "space":
		if not frappe.db.exists(ophice_spaces.SPACE_DOCTYPE, name):
			frappe.throw(_("This space no longer exists."))
		row = next((s for s in ophice_spaces.spaces(include_all=True) if s.name == name), None)
		if not _may_reuse_space(row, user, editor):
			frappe.throw(_("Only the space's owners can reuse it."), frappe.PermissionError)
		_require_not_live(row)
		return frappe.get_doc(ophice_spaces.SPACE_DOCTYPE, name)
	if kind == "area":
		if not frappe.db.exists(ophice.AREA_DOCTYPE, name):
			frappe.throw(_("This area no longer exists."))
		doc = frappe.get_doc(ophice.AREA_DOCTYPE, name)
		space = next((s for s in ophice_spaces.spaces(include_all=True) if s.name == doc.space), None)
		builders = {} if editor else ophice_spaces.builders_of([space] if space else [])
		if not _may_reuse_area(doc, space, builders, user, editor):
			frappe.throw(_("You can only build inside your own spaces."), frappe.PermissionError)
		if space and dates.is_ended(space):
			frappe.throw(_("The space {0} has ended. Reuse it first.").format(space.space_name))
		_require_not_live(dates.narrowed(doc, space))
		return doc
	frappe.throw(_("Unknown kind."))


def _require_not_live(row):
	"""Only ended and planned items get new dates here; a live one is changed in its dialog."""
	if dates.is_live(row):
		frappe.throw(_("It is on the map now. Change its dates in its dialog."))


def _new_dates(start_date, end_date):
	start, end = dates.clean(start_date, end_date)
	if end and end < dates.today():
		frappe.throw(_("Pick an end date from today on."))
	return start, end


def _area_candidate(doc, start, end, dx=0, dy=0):
	values = ophice_spaces.shifted(doc, dx, dy)
	candidate = {
		"x": values["x"], "y": values["y"], "width": doc.width, "height": doc.height,
		"shape": doc.shape or "Rectangle", "points": frappe.parse_json(values.get("points") or "[]"),
		"start_date": start, "end_date": end,
	}
	return candidate, values


def _area_fits(doc, candidate, space, land):
	"""Inside its space and on free land at its dates (land: _land_areas(), loaded once)."""
	if space and not ophice_spaces.inside(candidate, space):
		return False
	on = {**candidate, **dates.narrowed(candidate, space)}
	return not _ophice()._overlaps(doc.name, on, land=land)


def _area_space(doc):
	return next((s for s in ophice_spaces._space_rows() if s.name == doc.space), None)


def _offset(doc, x, y, snap):
	"""dx, dy from where it is to x, y (0 without them), snapped as the map snaps it."""
	if x is None or x == "" or y is None or y == "":
		return 0, 0
	return snap(x) - snap(doc.x), snap(y) - snap(doc.y)


def _require_single_kind_free(doc, on, land):
	"""`on`: its dates within its space's, as `land` has them."""
	ophice = _ophice()
	if (doc.kind or "Meeting") not in ophice.SINGLE_KINDS:
		return
	other = next(
		(a.title for a in land if a.kind == doc.kind and a.name != doc.name and dates.meet(on, a)),
		None,
	)
	if other:
		frappe.throw(_("There is already an area of this kind: {0}.").format(other))


@frappe.whitelist(methods=["POST"])
def reuse(kind, name, start_date=None, end_date=None, x=None, y=None):
	"""Bring an ended area or space back with new dates, as it was (a planned one: new dates).
	With x, y: at that spot (a space's areas move along). The land must be free at the new dates."""
	ophice = _ophice()
	doc = _load(kind, name)
	start, end = _new_dates(start_date, end_date)
	ophice_spaces._lock_land()
	if kind == "area":
		dx, dy = _offset(doc, x, y, ophice._half)
		land = ophice._land_areas()
		space = _area_space(doc)
		candidate, values = _area_candidate(doc, start, end, dx, dy)
		if not _area_fits(doc, candidate, space, land):
			_land_taken()
		_require_single_kind_free(doc, dates.narrowed(candidate, space), land)
		doc.update(values)
		doc.start_date, doc.end_date = start, end
		doc.save(ignore_permissions=True)
	else:
		dx, dy = _offset(doc, x, y, frappe.utils.cint)
		rect = {"x": int(doc.x) + dx, "y": int(doc.y) + dy, "width": doc.width, "height": doc.height}
		at = {"start_date": start, "end_date": end}
		cols, rows = ophice._grid()
		# Off the map (it was made smaller meanwhile) counts as taken: a free spot is offered.
		off_map = rect["x"] < 0 or rect["y"] < 0 or rect["x"] + rect["width"] > cols or rect["y"] + rect["height"] > rows
		if off_map or any(ophice_spaces.overlap(rect, s) and dates.meet(at, s) for s in ophice_spaces.land_spaces() if s.name != doc.name):
			_land_taken()
		doc.start_date, doc.end_date = start, end
		doc.x, doc.y = rect["x"], rect["y"]
		doc.flags.areas_move_along = bool(dx or dy)
		doc.save(ignore_permissions=True)
		if dx or dy:
			ophice_spaces.move_areas_along(doc.name, dx, dy)
	ophice._publish(ophice.EVENT_AREAS, {"areas": ophice._public_areas()})
	return doc.name


@frappe.whitelist()
def reuse_spot(kind, name, start_date=None, end_date=None):
	"""A free spot for reusing at these dates, nearest to where it was: {x, y}, or None."""
	doc = _load(kind, name)
	start, end = _new_dates(start_date, end_date)
	if kind == "space":
		width, height = int(doc.width), int(doc.height)
		cols, rows = _ophice()._grid()
		taken = [s for s in ophice_spaces.land_spaces() if s.name != doc.name and dates.meet({"start_date": start, "end_date": end}, s)]
		best = None
		for ty in range(0, int(rows - height) + 1):
			for tx in range(0, int(cols - width) + 1):
				rect = {"x": tx, "y": ty, "width": width, "height": height}
				if any(ophice_spaces.overlap(rect, s) for s in taken):
					continue
				key = (abs(tx - doc.x) + abs(ty - doc.y), ty, tx)
				if best is None or key < best[0]:
					best = (key, rect)
		return {"x": best[1]["x"], "y": best[1]["y"]} if best else None
	space = _area_space(doc)
	if not space:
		return None
	# Loaded once; only the areas that meet these dates in this space can be in the way.
	at = {"start_date": start, "end_date": end}
	land = [a for a in _ophice()._land_areas() if a.space == space.name and dates.meet(at, a)]
	best = None
	# Whole tiles inside its space; the nearest free one.
	for ty in range(int(space.y), int(space.y + space.height - doc.height) + 1):
		for tx in range(int(space.x), int(space.x + space.width - doc.width) + 1):
			candidate, _values = _area_candidate(doc, start, end, tx - doc.x, ty - doc.y)
			if not _area_fits(doc, candidate, space, land):
				continue
			key = (abs(tx - doc.x) + abs(ty - doc.y), ty, tx)
			if best is None or key < best[0]:
				best = (key, (tx, ty))
	return {"x": best[1][0], "y": best[1][1]} if best else None


def publish_day():
	"""Daily, just after midnight: planned areas and spaces turn up, ended ones leave, on every
	open map without a reload (hooks.py scheduler)."""
	ophice = _ophice()
	frappe.publish_realtime(ophice.EVENT_AREAS, {"areas": ophice._public_areas()}, after_commit=True)
	ophice_spaces.publish()
