# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Where "phamos" as the Default App leads to on Frappe 16: the first tile the user may open.

Frappe 15 does that by itself. Frappe 16 takes the route of the tile named like the app, without looking
at permissions, so that tile (hooks.add_to_apps_screen) points here.
"""

import frappe

from phamos.setup.start_screen import permitted_tiles

no_cache = 1


def get_context(context):
	tiles = [] if frappe.session.user == "Guest" else permitted_tiles()
	frappe.local.flags.redirect_location = tiles[0]["route"] if tiles else "/login" if frappe.session.user == "Guest" else "/app"
	raise frappe.Redirect
