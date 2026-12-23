# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Who may enter (phamos/phamos#2442): release day keeps today's access (#2418 Decision 4).

The guest area stays open to everyone; every other existing area is for employees only. Today's
invite still lets the invited guest into a customer meeting (phamos.api.ophice_guest). Only areas
created after the release start open to everyone.
"""

import frappe


def execute():
	frappe.db.sql(
		"""update `tabOphice Area` set who_may_enter = if(kind = 'Guest', 'Everyone', 'Employees only')"""
	)
