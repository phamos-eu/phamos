"""Employee Availability and the Desk pages "mailcow_calander" and "employee_appointment_1" are
replaced by the calendars in the ophice and My Calendar (phamos/phamos#2481). They existed on
develop only. Frappe keeps the records of removed pages, and the table of a removed DocType, so
both are deleted here, with the appointments that were saved in it.
"""

import frappe


def execute():
	frappe.delete_doc("DocType", "Employee Availability", ignore_missing=True, force=True)
	frappe.db.sql_ddl("drop table if exists `tabEmployee Availability`")
	for page in ("mailcow_calander", "employee_appointment_1"):
		frappe.delete_doc("Page", page, ignore_missing=True, force=True)
