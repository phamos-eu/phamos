# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""What phamos adds to the bookstack app, which copies BookStack into this site.

- the rules for a book on the website (doc_events of Bookstack Book)
- fresh documentation pages after a sync (hook bookstack_content_changed)
- the links to Customer and Employee
"""

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from phamos.web_profile import docs, sections


CUSTOM_FIELDS = {
	"Bookstack Configuration": [
		{
			"fieldname": "customer",
			"fieldtype": "Link",
			"label": "Customer",
			"options": "Customer",
			"insert_after": "enabled",
			"description": "The customer this BookStack belongs to. Empty: our own.",
			"module": "Phamos",
		},
	],
	"Bookstack User": [
		{
			"fieldname": "employee",
			"fieldtype": "Link",
			"label": "Employee",
			"options": "Employee",
			"insert_after": "user",
			"read_only": 1,
			"description": "The employee with the same user. Filled by the sync.",
			"module": "Phamos",
		},
	],
}


def before_migrate():
	"""The BookStack DocTypes moved to the bookstack app. Without it on the site, this migration would
	delete them as orphans, so it stops before anything is changed."""
	if "bookstack" not in frappe.get_installed_apps():
		frappe.throw(
			"phamos needs the app bookstack. Install it on this site first, then migrate: "
			f"bench --site {frappe.local.site} install-app bookstack"
		)


def after_migrate():
	create_custom_fields(CUSTOM_FIELDS, update=True)


def on_content_changed(instance):
	"""Hook bookstack_content_changed: after every sync and every change of the sync selection."""
	link_employees(instance)
	# After the commit: a request between clearing and committing would cache the old rows again.
	frappe.db.after_commit.add(docs.clear_cache)


def link_employees(instance):
	users = frappe.get_all(
		"Bookstack User", filters={"instance": instance}, fields=["name", "user", "employee"]
	)
	employees = dict(
		frappe.get_all(
			"Employee",
			filters={"user_id": ["in", [u.user for u in users if u.user] or [""]]},
			fields=["user_id", "name"],
			as_list=True,
		)
	)
	for user in users:
		employee = employees.get(user.user)
		if user.employee != employee:
			frappe.db.set_value("Bookstack User", user.name, "employee", employee, update_modified=False)


# --- doc_events of Bookstack Book -----------------------------------------------------------------


def validate_book(doc, method=None):
	"""Two published books with one slug would share /de/dokumentation/<slug>; only one could be shown,
	and links of the other instance would lead to the wrong book (review S9)."""
	# Only when someone publishes: the sync saves published books too, and a slug BookStack renamed
	# into a clash must not make every sync fail (the website shows one of the two anyway).
	if not (doc.publish_on_website and doc.slug and doc.has_value_changed("publish_on_website")):
		return
	if doc.slug in docs.SEARCH_SLUGS.values():
		# /de/dokumentation/suche and /en/documentation/search are the search pages (#2046)
		frappe.throw(
			_(
				"The web address /de/dokumentation/{0} is reserved for the search. Rename the book in BookStack first."
			).format(doc.slug)
		)
	if frappe.db.exists(
		"Bookstack Book", {"publish_on_website": 1, "slug": doc.slug, "name": ["!=", doc.name]}
	):
		frappe.throw(
			_("Another published book already uses the web address /de/dokumentation/{0}.").format(doc.slug)
		)


def on_book_update(doc, method=None):
	frappe.db.after_commit.add(docs.clear_cache)


def on_book_trash(doc, method=None):
	# The sync deletes with force=True, which skips link checks: module profiles would keep a row
	# pointing to the missing book and fail on their next save (review S4, #2006).
	frappe.db.delete("Web Profile Book", {"book": doc.name})
	frappe.db.after_commit.add(sections.clear_items)
	frappe.db.after_commit.add(docs.clear_cache)
