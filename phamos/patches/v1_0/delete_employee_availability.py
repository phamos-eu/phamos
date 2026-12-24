"""Employee Availability and the Desk pages "mailcow-calander" and "employee-appointment-1" are
replaced by the calendars in the ophice and My Calendar (phamos/phamos#2481). They existed on
develop only. Frappe keeps the records of removed pages, and the table of a removed DocType, so
both are deleted here, with the appointments that were saved in it. Does nothing on a site that never
had them, and may run again: its line in patches.txt was changed, because the first version looked for
the pages under the names of their folders and left them behind.
"""

import frappe


def execute():
	frappe.delete_doc("DocType", "Employee Availability", ignore_missing=True, force=True)
	frappe.db.sql_ddl("drop table if exists `tabEmployee Availability`")
	for page in ("mailcow-calander", "employee-appointment-1"):
		frappe.delete_doc("Page", page, ignore_missing=True, force=True)
