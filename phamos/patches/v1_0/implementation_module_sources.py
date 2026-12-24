# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Implementation Modules get their source for Fetch doctypes (#2267).

Adds the modules "ERPNext Setup" and "Frappe" (not offered in the configurator) and fills the repository link of
the ERPNext modules where it is empty; HR & Payroll moves from hrms' default branch to version-15. Other links are
kept. Runs twice without changes.
"""

import frappe

ERPNEXT = "https://github.com/frappe/erpnext/tree/version-15/erpnext/"

# module: folder in erpnext
ERPNEXT_FOLDERS = {
	"Sales": "selling",
	"Purchase": "buying",
	"Inventory": "stock",
	"Accounting": "accounts",
	"CRM": "crm",
	"Projects": "projects",
	"Manufacturing": "manufacturing",
	"Quality Management": "quality_management",
}

NEW_MODULES = [
	{
		"module_name": "ERPNext Setup",
		"kind": "ERPNext module",
		"app_name": "erpnext",
		"publisher": "Frappe Technologies",
		"repository_url": ERPNEXT + "setup",
		"short_description_en": "Company, item groups, units, currencies, terms and the other basics every ERPNext system needs.",
		"short_description_de": "Unternehmen, Artikelgruppen, Einheiten, Währungen, Bedingungen und die anderen Grundlagen jedes ERPNext-Systems.",
	},
	{
		"module_name": "Frappe",
		"kind": "Official app",
		"app_name": "frappe",
		"publisher": "Frappe Technologies",
		"repository_url": "https://github.com/frappe/frappe/tree/version-15/frappe",
		"short_description_en": "The framework under ERPNext: users, roles, contacts, addresses, data import, e-mail, print and workflows.",
		"short_description_de": "Das Framework unter ERPNext: Benutzer, Rollen, Kontakte, Adressen, Datenimport, E-Mail, Druck und Workflows.",
	},
]


# Links the catalog seed (#2244) set without branch, moved to the version our customers run.
VERSION_15 = {
	"https://github.com/frappe/hrms": "https://github.com/frappe/hrms/tree/version-15",
}


def execute():
	frappe.reload_doc("phamos", "doctype", "implementation_module")
	frappe.reload_doc("phamos", "doctype", "implementation_doctype")
	for values in NEW_MODULES:
		if not frappe.db.exists("Implementation Module", values["module_name"]):
			frappe.get_doc({"doctype": "Implementation Module", "offered_in_configurator": 0, **values}).insert(
				ignore_permissions=True)
	for module, folder in ERPNEXT_FOLDERS.items():
		if frappe.db.exists("Implementation Module", module) and not frappe.db.get_value(
				"Implementation Module", module, "repository_url"):
			frappe.db.set_value("Implementation Module", module, "repository_url", ERPNEXT + folder,
				update_modified=False)
	for old, new in VERSION_15.items():
		for module in frappe.get_all("Implementation Module", filters={"repository_url": old}, pluck="name"):
			frappe.db.set_value("Implementation Module", module, "repository_url", new, update_modified=False)
