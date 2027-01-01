# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from phamos.marketing.attribution import source_doctype, source_field
from phamos.www.spa_boot import get_spa_boot, theme_color
from phamos.api.sales_spa import check_app_permission

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/sales-cockpit"
		raise frappe.Redirect

	if not check_app_permission():
		frappe.throw(_("You do not have permission to access Sales"), frappe.PermissionError)

	csrf_token = frappe.sessions.get_csrf_token()
	frappe.db.commit()  # nosemgrep
	context = frappe._dict()
	context.csrf_token = csrf_token
	boot = get_boot()
	context.boot = frappe.as_json(boot)
	context.theme_color = theme_color(boot)
	context.site_name = frappe.local.site
	return context


@frappe.whitelist(methods=["POST"], allow_guest=True)
def get_context_for_dev():
	if not frappe.conf.developer_mode:
		frappe.throw(_("This method is only meant for developer mode"))
	return get_boot()


def get_boot():
	boot = get_spa_boot("/sales-cockpit")
	# The Lead's source is another field and DocType from ERPNext 16 on.
	boot["lead_source"] = {"fieldname": source_field(), "doctype": source_doctype()}
	return boot


