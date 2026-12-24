# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Ophice's search: one field finds everything on the map by name.

People (online or not, #2448) and guests, spaces, areas, flags and my meeting points. The page only
has the regions around its view (#2432), so the server looks through the whole map.
"""

import re
import unicodedata

import frappe
from frappe import _
from frappe.utils import flt

from phamos.api import ophice, ophice_fog, ophice_spaces
from phamos.api import ophice_access as access

# Rows per kind; people have their own limit (ophice.SEARCH_LIMIT).
KIND_LIMIT = 6


@frappe.whitelist()
def search_map(query=""):
	"""What is on the map and matches `query`: people first, then spaces, areas, flags and meeting
	points. Each row says what it is (`type`), `title`, `detail` and, when it has a place I may
	know, where it lies (`x`, `y`, `width`, `height` in tiles).

	Every word typed must be in the row's name or in what it is, so "cockpit" lists the cockpit
	areas and an owner's name finds their space.
	"""
	ophice._require_user()
	query = (query or "").strip()
	if len(query) < ophice.SEARCH_MIN_CHARS:
		return []
	words = _plain(query).split()
	known = ophice_fog.known_people()
	return _people(query, words, known) + _spaces(words) + _areas(words) + _flags(words, known) + _pins(words)


def _plain(text):
	"""Lower case without accents, as the database compares names: "Büro" is found by "buro"."""
	decomposed = unicodedata.normalize("NFKD", str(text or "").casefold())
	return "".join(c for c in decomposed if not unicodedata.combining(c))


def _rank(words, title, *more):
	"""How well a row matches, lower is better: the title starts with it, a word of the title does,
	it is somewhere in the title, or only in `more`. None: no match."""
	title = _plain(title)
	everything = " ".join([title, *(_plain(m) for m in more if m)])
	if not all(word in everything for word in words):
		return None
	if title.startswith(words[0]):
		return 0
	if any(part.startswith(words[0]) for part in re.split(r"\W+", title)):
		return 1
	return 2 if words[0] in title else 3


def _best(ranked):
	"""The rows of (rank, row) pairs that match, best first, then by title."""
	found = [(rank, _plain(row["title"]), i, row) for i, (rank, row) in enumerate(ranked) if rank is not None]
	return [row for *_rest, row in sorted(found, key=lambda f: f[:3])][:KIND_LIMIT]


def _people(query, words, known=None):
	"""`known` (#2485): the people I have met, None for everyone. Anyone else is found by name, so I
	can write to them, but not where they are: `met` 0."""
	me = frappe.session.user
	closed = access.closed_areas()
	people = []
	for person in ophice.search_people(query):
		# Who is inside an area closed to me is not mine to know (#2442): found, but not where.
		unmet = known is not None and person["user"] not in known
		if unmet or ("x" in person and not access.sees_spot(person["x"], person["y"], me, closed)):
			for key in ("x", "y", "place"):
				person.pop(key, None)
		if unmet:
			person["met"] = 0
		people.append({**person, "type": "person", "title": person["full_name"]})
	guests = []
	for chip in ophice._online():
		if chip.get("guest") and access.sees_spot(chip["x"], chip["y"], me, closed):
			guest = {
				"type": "guest",
				"guest": True,
				"user": chip["user"],
				"title": chip["full_name"],
				"full_name": chip["full_name"],
				"user_image": "",
				"presence": "online",
				"status": None,
			}
			# Whom of the guests I met only my page knows (nothing about a visit is stored).
			if known is None:
				guest.update({"x": chip["x"], "y": chip["y"]})
			guests.append((_rank(words, chip["full_name"], _("Guest")), guest))
	return people + _best(guests)


def _box(row):
	return {key: flt(row.get(key)) for key in ("x", "y", "width", "height")}


def _spaces(words):
	ranked = []
	for space in ophice_spaces.public_spaces():
		kind = _(space["space_type"])
		owners = list(dict.fromkeys(o["full_name"] for o in space["owners"]))
		ranked.append(
			(
				_rank(words, space["space_name"], space["link_name"], kind, *owners),
				{
					"type": "space",
					"name": space["name"],
					"kind": space["space_type"],
					"title": space["space_name"],
					"detail": " · ".join([kind, *([", ".join(owners)] if owners else [])]),
					**_box(space),
				},
			)
		)
	return _best(ranked)


def _areas(words):
	names = access.space_names()
	ranked = []
	# As my map gets them: an area closed to me comes as outline and name only (#2442).
	for area in ophice._public_areas():
		# The map draws a lock there, not what the area is for: the search doesn't tell either.
		kind = "" if area.closed else _(area.kind)
		lines = [kind, names.get(area.space), area.get("enter_label") if area.closed else None]
		ranked.append(
			(
				_rank(words, area.title, *([] if area.closed else [kind, area.get("cockpit_title")])),
				{
					"type": "area",
					"name": area.name,
					"kind": "" if area.closed else area.kind,
					"title": area.title or kind,
					"detail": " · ".join(line for line in lines if line),
					"closed": area.closed,
					"color_hue": area.color_hue,
					"shape": area.shape or "Rectangle",
					**_box(area),
				},
			)
		)
	return _best(ranked)


def _flags(words, known=None):
	ranked = []
	for flag in ophice._flags():
		if known is not None and flag["user"] not in known:
			continue
		mine = flag["user"] == frappe.session.user
		title = _("Your flag") if mine else _("Flag of {0}").format(flag["full_name"])
		row = {
			"type": "flag",
			"name": flag["user"],
			"title": title,
			"detail": "",
			"color": flag["color"],
			"pattern": flag["pattern"],
			"x": flag["x"],
			"y": flag["y"],
			"width": 1,
			"height": 1,
		}
		ranked.append((_rank(words, flag["full_name"], title), row))
	return _best(ranked)


def _pins(words):
	"""The meeting points set by me or for me."""
	ranked = []
	for pin in ophice._my_pins(frappe.session.user):
		title = _("Meeting point")
		row = {
			"type": "pin",
			"name": pin["by"],
			"title": title,
			"detail": pin["by_name"],
			"x": pin["x"],
			"y": pin["y"],
			"width": 1,
			"height": 1,
		}
		ranked.append((_rank(words, title, pin["by_name"]), row))
	return _best(ranked)
