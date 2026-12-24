# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""New call rooms (phamos/phamos#2445, #2418 Decision 6): every area with a call gets a new random
room, so room names saved or shared before the release no longer reach the ophice's calls. Calls
running at deploy time end: deploy outside working hours.
"""

import frappe

from phamos.api.ophice import _jitsi_domain, _new_jitsi_room


def execute():
	for area in frappe.get_all(
		"Ophice Area", filters={"jitsi_room": ("is", "set")}, fields=["name", "jitsi_domain"]
	):
		domain = area.jitsi_domain or _jitsi_domain()
		room = _new_jitsi_room()
		frappe.db.set_value(
			"Ophice Area",
			area.name,
			{"jitsi_domain": domain, "jitsi_room": room, "meeting_url": f"https://{domain}/{room}"},
			update_modified=False,
		)
