"""Add the Supplier field on Employee and fill it from a Link to Supplier that someone made by hand
(phamos/phamos#2296). Only empty values are filled, and the old field stays. Safe to run again."""

import frappe

from phamos.setup.employee_supplier import SUPPLIER_FIELD, ensure_employee_supplier_field


def execute():
	ensure_employee_supplier_field()

	old_fields = frappe.get_all(
		"Custom Field",
		filters={
			"dt": "Employee",
			"fieldtype": "Link",
			"options": "Supplier",
			"fieldname": ["!=", SUPPLIER_FIELD],
			"is_virtual": 0,
		},
		order_by="creation",
		pluck="fieldname",
	)
	for old_field in old_fields:
		employees = frappe.get_all(
			"Employee",
			filters={old_field: ["is", "set"], SUPPLIER_FIELD: ["is", "not set"]},
			fields=["name", f"{old_field} as supplier"],
		)
		for employee in employees:
			# A Link to a deleted Supplier would block every later save of the Employee.
			if frappe.db.exists("Supplier", employee.supplier):
				frappe.db.set_value(
					"Employee", employee.name, SUPPLIER_FIELD, employee.supplier, update_modified=False
				)
