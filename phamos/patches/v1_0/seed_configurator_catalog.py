"""Seed the configurator catalog in Implementation Module (phamos/phamos#2244).

Inserts only what is missing and never overwrites: the catalog is maintained in the Desk on
production. Kind, sort and "offered" are set only on modules that were never filled in (no short
description and not offered yet), because kind already has a default after the doctype sync. Short
descriptions and app fields are set only where empty, dependency rows only for modules that have
none. Module names that don't exist are skipped.
"""

import frappe

# module -> (kind, sort, app_name, publisher, repository_url, short_description_en, short_description_de)
MODULES = {
	"Sales": ("ERPNext module", 10, None, None, None,
		"Create quotations, sales orders and invoices for your customers.",
		"Angebote, Kundenaufträge und Rechnungen für Ihre Kunden erstellen."),
	"CRM": ("ERPNext module", 20, None, None, None,
		"Keep leads, opportunities and customer contacts in one place.",
		"Leads, Verkaufschancen und Kundenkontakte an einem Ort pflegen."),
	"Purchase": ("ERPNext module", 30, None, None, None,
		"Request quotations, order from suppliers and check incoming invoices.",
		"Angebote anfragen, bei Lieferanten bestellen und Eingangsrechnungen prüfen."),
	"Inventory": ("ERPNext module", 40, None, None, None,
		"Track stock, warehouses, deliveries and receipts.",
		"Bestände, Lager, Lieferungen und Wareneingänge verfolgen."),
	"Accounting": ("ERPNext module", 50, None, None, None,
		"Post invoices, payments and bank transactions and see your figures at any time.",
		"Rechnungen, Zahlungen und Bankbuchungen buchen und die Zahlen jederzeit im Blick haben."),
	"Manufacturing": ("ERPNext module", 60, None, None, None,
		"Plan production with bills of materials, work orders and job cards.",
		"Die Fertigung mit Stücklisten, Arbeitsaufträgen und Arbeitskarten planen."),
	"Projects": ("ERPNext module", 70, None, None, None,
		"Plan projects, tasks and timesheets and bill the hours.",
		"Projekte, Aufgaben und Zeiterfassung planen und die Stunden abrechnen."),
	"Quality Management": ("ERPNext module", 80, None, None, None,
		"Plan quality inspections, track non-conformances and record actions.",
		"Qualitätsprüfungen planen, Abweichungen verfolgen und Maßnahmen dokumentieren."),
	"HR & Payroll": ("Official app", 90, "hrms", "Frappe", "https://github.com/frappe/hrms",
		"Manage employees, leave, attendance and payroll.",
		"Mitarbeitende, Urlaub, Anwesenheit und Gehaltsabrechnung verwalten."),
	"Helpdesk": ("Official app", 100, "helpdesk", "Frappe", "https://github.com/frappe/helpdesk",
		"Answer customer tickets by email and portal, with response times in view.",
		"Kundentickets per E-Mail und Portal beantworten, mit Reaktionszeiten im Blick."),
	"ALYF E-Invoice": ("Community app", 110, "eu_einvoice", "ALYF", "https://github.com/alyf-de/eu_einvoice",
		"Create and read electronic invoices in the XRechnung and ZUGFeRD formats.",
		"Elektronische Rechnungen in den Formaten XRechnung und ZUGFeRD erstellen und einlesen."),
}

# Modules created when missing (the ten ERPNext modules and apps exist already).
NEW_MODULES = ("ALYF E-Invoice",)

# module -> [(depends on, strength, reason_en, reason_de)]; no cycles.
DEPENDENCIES = {
	"Sales": [
		("Accounting", "High", "Invoices from sales orders are posted in Accounting.",
			"Rechnungen aus Kundenaufträgen werden in der Buchhaltung gebucht."),
		("Inventory", "Medium", "Delivery notes for sold items reduce the stock in Inventory.",
			"Lieferscheine für verkaufte Artikel buchen den Bestand im Lager aus."),
	],
	"CRM": [
		("Sales", "Medium", "Won opportunities become quotations and sales orders in Sales.",
			"Gewonnene Verkaufschancen werden im Vertrieb zu Angeboten und Kundenaufträgen."),
	],
	"Purchase": [
		("Accounting", "High", "Supplier invoices and payments are posted in Accounting.",
			"Lieferantenrechnungen und Zahlungen werden in der Buchhaltung gebucht."),
		("Inventory", "Medium", "Purchase receipts add the ordered items to the stock in Inventory.",
			"Wareneingänge buchen die bestellten Artikel in den Lagerbestand ein."),
	],
	"Manufacturing": [
		("Inventory", "High", "Production takes raw materials from stock and puts finished goods into stock.",
			"Die Fertigung entnimmt Rohmaterial aus dem Lager und bucht fertige Erzeugnisse ein."),
		("Purchase", "Medium", "Missing raw materials are ordered from suppliers in Purchase.",
			"Fehlendes Rohmaterial wird im Einkauf bei Lieferanten bestellt."),
	],
	"Quality Management": [
		("Inventory", "Medium", "Quality inspections check goods when they are received, produced or delivered.",
			"Qualitätsprüfungen kontrollieren Ware bei Wareneingang, Fertigung oder Lieferung."),
	],
	"Projects": [
		("Accounting", "Low", "Project costs and billed hours show up in Accounting.",
			"Projektkosten und abgerechnete Stunden erscheinen in der Buchhaltung."),
	],
	"HR & Payroll": [
		("Accounting", "Medium", "Salaries and expense claims are posted in Accounting.",
			"Gehälter und Spesenabrechnungen werden in der Buchhaltung gebucht."),
	],
	"Helpdesk": [
		("CRM", "Low", "Tickets are linked to the customers and contacts kept in CRM.",
			"Tickets werden mit den Kunden und Kontakten aus dem CRM verknüpft."),
	],
	"ALYF E-Invoice": [
		("Accounting", "High", "E-invoices are created from the invoices in Accounting and read into them.",
			"E-Rechnungen werden aus den Rechnungen der Buchhaltung erzeugt und dort eingelesen."),
	],
}


def execute():
	# Runs in [post_model_sync]: the new fields and the child doctype exist already.
	for name in NEW_MODULES:
		if not frappe.db.exists("Implementation Module", name):
			frappe.get_doc({"doctype": "Implementation Module", "module_name": name, "is_standard": 0}).insert(
				ignore_permissions=True)

	for name, values in MODULES.items():
		if frappe.db.exists("Implementation Module", name):
			seed_module(frappe.get_doc("Implementation Module", name), values, DEPENDENCIES.get(name, []))


def seed_module(doc, values, dependencies):
	"""Fill what is missing on one module; save only when something changed."""
	kind, sort, app_name, publisher, repository_url, short_en, short_de = values
	changed = False

	def fill(field, value):
		nonlocal changed
		if value not in (None, "") and not doc.get(field):
			doc.set(field, value)
			changed = True

	if not (doc.short_description_en or doc.short_description_de or doc.offered_in_configurator):
		# Never filled in: kind only has its default, so the seed may set it.
		if kind and doc.kind != kind:
			doc.kind = kind
			changed = True
		doc.offered_in_configurator = 1
		fill("configurator_sort", sort)
		changed = True
	fill("app_name", app_name)
	fill("publisher", publisher)
	fill("repository_url", repository_url)
	fill("short_description_en", short_en)
	fill("short_description_de", short_de)

	if not doc.depends_on:
		for module, strength, reason_en, reason_de in dependencies:
			if not frappe.db.exists("Implementation Module", module) or _depends_on(module, doc.name):
				continue  # missing module, or the reverse row exists (would be a cycle)
			doc.append("depends_on", {"module": module, "strength": strength, "reason_en": reason_en, "reason_de": reason_de})
			changed = True

	if changed:
		doc.save(ignore_permissions=True)


def _depends_on(module, other):
	return frappe.db.exists("Implementation Module Dependency", {"parenttype": "Implementation Module",
		"parentfield": "depends_on", "parent": module, "module": other})
