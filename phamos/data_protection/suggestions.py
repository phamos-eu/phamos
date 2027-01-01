# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Suggestions for the data protection register (#2539): kinds of data and systems that an app proposes for its site.

The module itself suggests nothing, so it can move into an app of its own. An app names a function in its hooks::

    data_protection_suggestions = ["my_app.setup.data_protection_suggestions.suggestions"]

The function returns ``{"systems": [...], "kinds_of_data": [...]}`` as `add` describes it. A person who may create
kinds of data adds them with one click. What already exists under the same name is never touched, so the click
can be repeated.

A suggestion is a draft. It never carries a legal basis, a period, what happens at the end, a responsible person
or an approval: only the fields named in `SYSTEM_FIELDS`, `KIND_FIELDS` and `ROW_FIELDS` are read, whatever an app
supplies. Those decisions belong to people, and the register shows them as open until then.
"""

import frappe
from frappe import _

from phamos.data_protection.doctype.data_protection_category.data_protection_category import field_options


HOOK = "data_protection_suggestions"
CATEGORY = "Data Protection Category"
SYSTEM = "Data Protection System"

SYSTEM_FIELDS = ("operator", "location_details", "purpose")
KIND_FIELDS = (
	"purpose",
	"data_subjects",
	"special_categories",
	"files_from_outside",
	"processed_for_customer",
)
ROW_FIELDS = ("note",)


def collect():
	"""The systems and kinds of data that the installed apps suggest. Of two with the same name the first counts."""
	systems, kinds = {}, {}
	for path in frappe.get_hooks(HOOK):
		content = frappe.get_attr(path)() or {}
		for system in content.get("systems") or []:
			systems.setdefault(system["system_name"], system)
		for kind in content.get("kinds_of_data") or []:
			kinds.setdefault(kind["category_name"], kind)
	return list(systems.values()), list(kinds.values())


def missing():
	"""The suggestions this site does not have yet, by name."""
	systems, kinds = collect()
	return (
		[system for system in systems if not frappe.db.exists(SYSTEM, system["system_name"])],
		[kind for kind in kinds if not frappe.db.exists(CATEGORY, kind["category_name"])],
	)


def may_add():
	return frappe.has_permission(CATEGORY, "create") and frappe.has_permission(SYSTEM, "create")


@frappe.whitelist()
def preview():
	"""The names that `add` would create, for the question before the click. Empty for people who may not add."""
	if not may_add():
		return {"systems": [], "kinds_of_data": []}
	systems, kinds = missing()
	return {
		"systems": [system["system_name"] for system in systems],
		"kinds_of_data": [kind["category_name"] for kind in kinds],
	}


@frappe.whitelist(methods=["POST"])
def add():
	"""Create the suggested systems and kinds of data that this site does not have yet.

	A system: ``{"system_name", "operator", "located_in", "location_details", "purpose"}``.
	A kind of data: ``{"category_name", "purpose", "data_subjects", the three flags, "doctypes": [{"document_type",
	"fields": [...], "note"}], "systems": [{"system", "what_it_gets"}]}``.

	Doctypes and fields that this site does not have are left out. The records are created as the person who
	clicked, through the normal permission checks. Returns what was added and which doctypes were left out."""
	frappe.has_permission(CATEGORY, "create", throw=True)
	frappe.has_permission(SYSTEM, "create", throw=True)

	systems, kinds = missing()
	added = {"systems": [], "kinds_of_data": [], "left_out": {}}
	draft = _("Added as a suggestion. It is a draft: check it before you rely on it.")

	for system in systems:
		doc = frappe.new_doc(SYSTEM)
		doc.system_name = system["system_name"]
		for fieldname in SYSTEM_FIELDS:
			doc.set(fieldname, system.get(fieldname))
		if system.get("located_in") and frappe.db.exists("Country", system["located_in"]):
			doc.located_in = system["located_in"]
		doc.insert()
		doc.add_comment("Info", draft)
		added["systems"].append(doc.name)

	for kind in kinds:
		doc = frappe.new_doc(CATEGORY)
		doc.category_name = kind["category_name"]
		for fieldname in KIND_FIELDS:
			doc.set(fieldname, kind.get(fieldname))
		for row in kind.get("doctypes") or []:
			document_type = row["document_type"]
			if not frappe.db.exists("DocType", document_type) or frappe.get_meta(document_type).istable:
				added["left_out"].setdefault(doc.category_name, []).append(document_type)
				continue
			known = {option["value"] for option in field_options(document_type)}
			doc.append(
				"doctypes",
				{
					"document_type": document_type,
					"personal_fields": "\n".join(name for name in row.get("fields") or [] if name in known),
					**{fieldname: row.get(fieldname) for fieldname in ROW_FIELDS},
				},
			)
		for row in kind.get("systems") or []:
			if frappe.db.exists(SYSTEM, row["system"]):
				doc.append("systems", {"system": row["system"], "what_it_gets": row.get("what_it_gets")})
		doc.insert()
		doc.add_comment("Info", draft)
		added["kinds_of_data"].append(doc.name)

	return added
