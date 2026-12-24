from frappe import _

from phamos.setup.employee_supplier import SUPPLIER_FIELD


def get_supplier_dashboard_data(data):
	"""Connections of the Supplier form: the Employees who invoice through this Supplier (#2296)."""
	data["non_standard_fieldnames"] = {
		**(data.get("non_standard_fieldnames") or {}),
		"Employee": SUPPLIER_FIELD,
	}
	data["transactions"].append({"label": _("Employees"), "items": ["Employee"]})
	return data
