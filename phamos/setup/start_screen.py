# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The app's tiles on the start screen of Frappe 16.

Frappe 15 shows every `add_to_apps_screen` entry of an app. Frappe 16 shows only the first one of each
app, so all cockpits but one would be missing. It also treats the whole app as closed to the user when
the check of that first entry says no, which for us only means that Ophice is not the start page.
"""

import frappe

APP = "phamos"


def boot_session(bootinfo):
	"""One tile for each cockpit the user may open. Does nothing on Frappe 15."""
	app_data = bootinfo.get("app_data")
	own = next((i for i, app in enumerate(app_data or []) if app.get("app_name") in _names()), None)
	if own is None or "dock" not in app_data[own]:
		return

	from frappe.desk.doctype.dock.dock import get_app_entry_set

	# the app itself: no tile, but its Desk modules in the navigation
	app_data[own] = {
		**app_data[own],
		"app_name": APP,
		"app_title": frappe.get_hooks("app_title", app_name=APP)[0],
		"on_apps_screen": False,
		"app_route": "",
		"dock": get_app_entry_set(APP),
	}
	app_data[own + 1 : own + 1] = [
		{
			"on_apps_screen": True,
			"sequence_id": app_data[own]["sequence_id"],
			"app_name": tile["name"],
			"app_title": frappe._(tile["title"]),
			"app_route": tile["route"],
			"desk_route": "",
			"app_logo_url": tile["logo"],
			"dock": [],
		}
		for tile in permitted_tiles()
	]


def _names():
	"""What Frappe calls the app in the list: the name of its first tile."""
	return {APP, frappe.get_hooks("add_to_apps_screen", app_name=APP)[0]["name"]}


def never():
	"""Permission check of the tile that only holds the route for the Default App (hooks.py)."""
	return False


def permitted_tiles():
	tiles = []
	for tile in frappe.get_hooks("add_to_apps_screen", app_name=APP):
		try:
			if frappe.get_attr(tile["has_permission"])():
				tiles.append(tile)
		except Exception:
			# a broken check must not stop the whole Desk from loading; that tile is just not offered
			frappe.log_error(f"Start screen: check of {tile['name']} failed")
	return tiles
