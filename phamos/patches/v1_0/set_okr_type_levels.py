# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Give each OKR Type in OKR Setting a level, so a parent OKR can be checked against it (#2309).

Company 1, Department 2, Team 3, User 4. Another type gets its row position. A level already set stays.
"""

import frappe


KNOWN_LEVELS = {"Company": 1, "Department": 2, "Team": 3, "User": 4}


def execute():
	rows = frappe.get_all(
		"OKR Type",
		filters={"parenttype": "OKR Setting", "parent": "OKR Setting"},
		fields=["name", "okr_type", "idx", "level"],
	)
	for row in rows:
		if row.level:
			continue
		level = KNOWN_LEVELS.get(row.okr_type, row.idx)
		frappe.db.set_value("OKR Type", row.name, "level", level, update_modified=False)
