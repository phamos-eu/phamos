# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Custom fields that were made in the UI, are really used and now belong to the app (#2523).

A site that has a field keeps it as it is: only an empty module is filled in. Label, default,
required, position and options stay what the site made of them. A site without the field gets it
from the definition here. Nothing is removed. Called from after_migrate. Idempotent.

The fields stay out of the Custom Field fixture (see the filter in hooks.py): a fixture overwrites
the site's settings, and its export would carry the site's DATEV address into the repository.

Project is the exception for the definitions: they stay in phamos/custom/project.json, which every
migrate writes over the site's records before this runs. The module is set there too; without it,
each migrate would empty the module again.
"""

import json

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


MODULE = "Phamos"

PROJECT_FIELDS = (
	"contact_email",
	"contact_person",
	"custom_active_phase",
	"custom_gitlab_project_url",
	"custom_implementation",
	"custom_project_phases",
	"percent_billable",
	"planned_hours",
	"project_owner",
	"task_in_timesheet_record",
)

# What a record in project.json has besides the field's definition.
RECORD_KEYS = ("name", "dt", "owner", "creation", "modified", "modified_by", "docstatus", "idx")

# The positions are for new sites. Where the original one is a layout break or a field that is not
# in the app, the field follows a standard field or another carried one.
CARRIED_FIELDS = {
	"Customer": [
		{
			"fieldname": "invoice_to",
			"label": "Invoice to",
			"fieldtype": "Data",
			"options": "Email",
			"insert_after": "territory",
		},
	],
	"Lead": [
		{
			"fieldname": "customer_group",
			"label": "Customer Group",
			"fieldtype": "Link",
			"options": "Customer Group",
			"insert_after": "industry",
		},
		{
			"fieldname": "tax_category",
			"label": "Tax Category",
			"fieldtype": "Link",
			"options": "Tax Category",
			"insert_after": "customer_group",
		},
	],
	"Opportunity": [
		{
			"fieldname": "custom_implementation",
			"label": "Implementation",
			"fieldtype": "Link",
			"options": "Implementation",
			"insert_after": "opportunity_type",
		},
	],
	"Quotation": [
		{
			"fieldname": "custom_implementation",
			"label": "Implementation",
			"fieldtype": "Link",
			"options": "Implementation",
			"insert_after": "order_type",
			"allow_on_submit": 1,
		},
		{
			"fieldname": "project",
			"label": "Project",
			"fieldtype": "Link",
			"options": "Project",
			"insert_after": "custom_implementation",
			"allow_on_submit": 1,
		},
	],
	"Quotation Item": [
		{
			"fieldname": "positionsart",
			"label": "Positionsart",
			"fieldtype": "Select",
			"options": "Standard\nOptional",
			"insert_after": "customer_item_code",
			"translatable": 1,
		},
	],
	"Sales Invoice": [
		{
			"fieldname": "custom_no_remarks",
			"label": "No Remarks",
			"fieldtype": "Check",
			"insert_after": "custom_phamos",
			"allow_on_submit": 1,
		},
		{
			"fieldname": "invoice_to",
			"label": "Invoice To",
			"fieldtype": "Data",
			"options": "Email",
			"insert_after": "custom_no_remarks",
			"fetch_from": "customer.invoice_to",
			"fetch_if_empty": 1,
			"allow_on_submit": 1,
		},
		{
			"fieldname": "sent_to_customer",
			"label": "Sent to customer",
			"fieldtype": "Check",
			"insert_after": "invoice_to",
			"allow_on_submit": 1,
		},
		{
			"fieldname": "an_datev_übertragen",
			"label": "An DATEV übertragen",
			"fieldtype": "Check",
			"insert_after": "sent_to_customer",
			"no_copy": 1,
			"allow_on_submit": 1,
		},
		{
			# No default on purpose: the upload address is confidential and differs per site, so it
			# is set on the site.
			"fieldname": "datev_email",
			"label": "DATEV Email",
			"fieldtype": "Data",
			"options": "Email",
			"insert_after": "an_datev_übertragen",
			"allow_on_submit": 1,
			"translatable": 1,
		},
		{
			"fieldname": "custom_performance_period",
			"label": "Performance Period",
			"fieldtype": "Data",
			"default": "Das Leistungsdatum entspricht dem Rechnungsdatum",
			"insert_after": "datev_email",
			"translatable": 1,
		},
	],
	"Sales Order": [
		{
			"fieldname": "service_start",
			"label": "Service Start",
			"fieldtype": "Date",
			"insert_after": "custom_phamos",
		},
		{
			"fieldname": "service_end",
			"label": "Service End",
			"fieldtype": "Date",
			"insert_after": "service_start",
		},
		{
			# Required on production, except for webshop orders. Not required here: on a new site,
			# orders made by standard flows would fail until someone fills it.
			"fieldname": "verantwortung_bei",
			"label": "Verantwortung bei",
			"fieldtype": "Link",
			"options": "User",
			"insert_after": "order_type",
			"allow_on_submit": 1,
		},
		{
			"fieldname": "wird_erledigt_durch",
			"label": "Wird erledigt durch",
			"fieldtype": "Link",
			"options": "User",
			"insert_after": "verantwortung_bei",
		},
	],
	"Timesheet": [
		{
			"fieldname": "project_owner",
			"label": "Project Owner",
			"fieldtype": "Link",
			"options": "User",
			"insert_after": "amended_from",
			"fetch_from": "parent_project.project_owner",
			"fetch_if_empty": 1,
			"allow_on_submit": 1,
		},
	],
}


def ensure_carried_fields():
	missing = {}
	for doctype, fields in get_carried_fields().items():
		existing = {
			field.fieldname: field
			for field in frappe.get_all(
				"Custom Field", filters={"dt": doctype}, fields=["name", "fieldname", "module"]
			)
		}
		meta = frappe.get_meta(doctype)
		for definition in fields:
			field = existing.get(definition["fieldname"])
			if field:
				if not field.module:
					frappe.db.set_value("Custom Field", field.name, "module", MODULE, update_modified=False)
			elif not meta.has_field(definition["fieldname"]):  # a later ERPNext may bring its own
				missing.setdefault(doctype, []).append({**definition, "module": MODULE})
	if missing:
		create_custom_fields(missing, update=False)


def get_carried_fields():
	return {**CARRIED_FIELDS, "Project": _project_definitions()}


def _project_definitions():
	with open(frappe.get_app_path("phamos", "phamos", "custom", "project.json")) as file:
		records = json.load(file)["custom_fields"]
	return [
		{key: value for key, value in record.items() if key not in RECORD_KEYS and value is not None}
		for record in records
		if record["fieldname"] in PROJECT_FIELDS
	]
