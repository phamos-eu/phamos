# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""The Supplier an Employee invoices through (#2295, slice #2296).

Freelancers and subcontractors hand in invoices as Accounting Receipts. The Supplier is a field on
Employee, not the other way round, so several people can share one Supplier. Called from
after_migrate and from the patch phamos.patches.v1_0.add_employee_supplier. Idempotent.
"""

from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


MODULE = "Phamos"
SECTION = "custom_implementation_specific"
SUPPLIER_FIELD = "custom_supplier"

# Employee starts with a Tab Break, so the section goes right after it. The next standard field is
# a Section Break, so no standard field is swallowed and no closing section is needed.
EMPLOYEE_FIELDS = [
	{
		"fieldname": SECTION,
		"label": "Implementation Specific",
		"fieldtype": "Section Break",
		"insert_after": "basic_details_tab",
		"collapsible": 0,
		"module": MODULE,
	},
	{
		"fieldname": SUPPLIER_FIELD,
		"label": "Supplier",
		"fieldtype": "Link",
		"options": "Supplier",
		"insert_after": SECTION,
		"module": MODULE,
		"description": "Supplier this person invoices through (freelancers, subcontractors)",
	},
]


def ensure_employee_supplier_field():
	create_custom_fields({"Employee": EMPLOYEE_FIELDS}, update=True)
