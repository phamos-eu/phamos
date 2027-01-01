# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The scan of the data protection register (#2538).

It reads the definitions of all doctypes of the site, custom fields included, and lists those that look like they
hold personal data. It reads field names, field types and link targets only, never a record. It is meant to find
too much rather than too little: a person decides what each doctype is.

A child table is not listed on its own. Its fields count for the doctype whose table they fill, written as
``table.field``, the way a processing activity stores them.

The module must be able to move into an app of its own, so it links to nothing that only this app has.
"""

import re
from collections import defaultdict

import frappe
from frappe import _
from frappe.model import no_value_fields, table_fields
from frappe.utils import cint


RESULT = "Data Protection Scan Result"
SETTINGS = "Data Protection Settings"
ACTIVITY = "Processing Activity"
ACTIVITY_ROW = "Processing Activity DocType"

NOT_ASSIGNED = "Not Assigned"
ASSIGNED = "In a Processing Activity"
NO_PERSONAL_DATA = "No Personal Data"

# Why a doctype is listed, strongest reason first.
PERSONAL_FIELDS = "Personal Fields"
LINKS_TO_PEOPLE = "Links to People"
DELETE_MY_DATA = "Download / Delete My Data"
PROCESSING_ACTIVITY = "Processing Activity"

# What the scan looks for while the settings say nothing else.
DEFAULT_PERSON_DOCTYPES = ("User", "Employee", "Contact", "Address", "Lead", "Job Applicant")
DEFAULT_FIELD_NAME_HINTS = (
	"email",
	"e_mail",
	"phone",
	"mobile",
	"fax",
	"first_name",
	"middle_name",
	"last_name",
	"full_name",
	"maiden_name",
	"salutation",
	"gender",
	"birth",
	"nationality",
	"marital",
	"passport",
	"iban",
	"bank_ac",
	"tax_id",
	"salary",
	"ctc",
	"blood",
	"health",
	"emergency",
	"signature",
	"ip_address",
)

PERSONAL_FIELD_TYPES = ("Phone", "Signature")
PERSONAL_DATA_OPTIONS = ("Email", "Phone", "Name", "IBAN")
FILE_FIELD_TYPES = ("Attach", "Attach Image")

# What a scan writes into a result. Everything else in a result belongs to the person who decides.
SCANNED = (
	"app",
	"module",
	"is_single",
	"found_by",
	"personal_fields",
	"personal_fields_display",
	"people_links",
	"people_links_display",
	"in_delete_my_data",
	"can_hold_files",
)


def lines(text):
	"""The entries of a text, one per line, each only once."""
	entries = []
	for entry in (text or "").split("\n"):
		entry = entry.strip()
		if entry and entry not in entries:
			entries.append(entry)
	return entries


def words(text):
	"""The words of a text, separated by commas or lines, in lower case and each only once."""
	entries = []
	for entry in re.split(r"[,\n]", text or ""):
		entry = entry.strip().lower()
		if entry and entry not in entries:
			entries.append(entry)
	return entries


def person_doctypes():
	"""The doctypes that stand for a person: what the settings say, else the built-in list."""
	return lines(frappe.db.get_single_value(SETTINGS, "person_doctypes", cache=False)) or list(
		DEFAULT_PERSON_DOCTYPES
	)


def field_name_hints():
	"""The words to look for in field names: what the settings say, else the built-in list."""
	return words(frappe.db.get_single_value(SETTINGS, "field_name_hints", cache=False)) or list(
		DEFAULT_FIELD_NAME_HINTS
	)


def read_definitions():
	"""The doctypes of the site with their fields, custom fields included. Definitions only, no records.

	Read without the user's permissions: the people who keep the register need no rights on the doctypes they
	describe. Who may start a scan is checked where it is called."""
	doctypes = {
		doctype.name: doctype
		for doctype in frappe.get_all("DocType", fields=["name", "module", "istable", "issingle"])
	}
	apps = {
		module.name: module.app_name for module in frappe.get_all("Module Def", fields=["name", "app_name"])
	}
	fields = defaultdict(list)
	for df in frappe.get_all(
		"DocField",
		filters={"parenttype": "DocType"},
		fields=["parent", "fieldname", "label", "fieldtype", "options"],
		order_by="parent asc, idx asc",
	):
		fields[df.parent].append(df)
	for df in frappe.get_all(
		"Custom Field",
		fields=["dt as parent", "fieldname", "label", "fieldtype", "options"],
		order_by="dt asc, creation asc",
	):
		fields[df.parent].append(df)
	return frappe._dict(doctypes=doctypes, apps=apps, fields=fields)


def find_personal_data(definitions, person_doctypes, field_name_hints):
	"""What each doctype of `definitions` has that points at a person. Child tables count for their parent.

	Returns ``{doctype: hit}``, a hit for every doctype that is not a child table, also when nothing was found."""
	pattern = _hint_pattern(field_name_hints)
	people = set(person_doctypes)
	hits = {}
	for name, doctype in definitions.doctypes.items():
		if cint(doctype.istable):
			continue
		hit = frappe._dict(
			document_type=name,
			module=doctype.module,
			app=definitions.apps.get(doctype.module),
			is_single=cint(doctype.issingle),
			personal_fields=[],
			people_links=[],
			can_hold_files=0,
		)
		for df in definitions.fields.get(name, []):
			if df.fieldtype in table_fields:
				for child_df in definitions.fields.get(df.options, []):
					_look_at(hit, child_df, pattern, people, table=df)
			else:
				_look_at(hit, df, pattern, people)
		hits[name] = hit
	return hits


def _hint_pattern(field_name_hints):
	"""A word counts when a field name starts with it or has it after an underscore."""
	hints = [re.escape(word) for word in field_name_hints if word]
	return re.compile(r"(?:^|_)(?:{})".format("|".join(hints)), re.IGNORECASE) if hints else None


def _look_at(hit, df, pattern, people, table=None):
	if df.fieldtype in no_value_fields:
		return
	name = df.fieldname
	label = df.label or df.fieldname
	if table:
		name = f"{table.fieldname}.{name}"
		label = f"{table.label or table.fieldname}: {label}"

	if df.fieldtype in FILE_FIELD_TYPES:
		hit.can_hold_files = 1
	if df.fieldtype == "Link" and df.options in people:
		hit.people_links.append(frappe._dict(name=name, label=label, target=df.options))
	elif _looks_personal(df, pattern):
		hit.personal_fields.append(frappe._dict(name=name, label=label))


def _looks_personal(df, pattern):
	if df.fieldtype == "Check":
		return False  # a tick box says something about a person at most, it holds no name or number
	if df.fieldtype in PERSONAL_FIELD_TYPES:
		return True
	if df.fieldtype == "Data" and df.options in PERSONAL_DATA_OPTIONS:
		return True
	return bool(pattern and pattern.search(df.fieldname or ""))


def assigned_doctypes():
	"""The doctypes that a processing activity names."""
	return set(
		frappe.get_all(
			ACTIVITY_ROW,
			filters={"parenttype": ACTIVITY, "parentfield": "doctypes"},
			pluck="document_type",
		)
	)


def processing_activities(document_type):
	"""The names of the processing activities that name the doctype."""
	return sorted(
		set(
			frappe.get_all(
				ACTIVITY_ROW,
				filters={"document_type": document_type, "parenttype": ACTIVITY, "parentfield": "doctypes"},
				pluck="parent",
			)
		)
	)


def status_of(assigned, no_personal_data):
	if assigned:
		return ASSIGNED
	return NO_PERSONAL_DATA if cint(no_personal_data) else NOT_ASSIGNED


def run():
	"""Scan the site and bring the stored results in line with it. Returns the counts for the message.

	A doctype gets a result when it has personal fields or links to people, when Frappe's "download / delete my
	data" covers it, or when a processing activity names it. A result that nothing points at any more is removed, unless
	a person has decided on it and the doctype still exists: then the decision stays on record."""
	hits = find_personal_data(read_definitions(), person_doctypes(), field_name_hints())
	delete_my_data = {entry.get("doctype") for entry in frappe.get_hooks("user_data_fields")}
	assigned = assigned_doctypes()
	stored = {
		row.document_type: row
		for row in frappe.get_all(
			RESULT, fields=["name", "document_type", "status", "no_personal_data", *SCANNED]
		)
	}

	new = removed = 0
	for document_type, hit in hits.items():
		hit.in_delete_my_data = cint(document_type in delete_my_data)
		hit.found_by = _found_by(hit, document_type in assigned)
		row = stored.get(document_type)
		if not hit.found_by and not (row and cint(row.no_personal_data)):
			continue  # nothing to list; a result left over from an earlier scan is removed below
		values = _values(hit)
		if not row:
			doc = frappe.new_doc(RESULT)
			doc.document_type = document_type
			doc.update(values)
			# No role may create a result by hand: results are made by the scan only, whoever starts it.
			doc.insert(ignore_permissions=True)
			new += 1
			continue
		values["status"] = status_of(document_type in assigned, row.no_personal_data)
		if any((row.get(key) or "") != (value or "") for key, value in values.items()):
			# What the scan saw is not a decision of a person, so it is written without a version entry.
			frappe.db.set_value(RESULT, row.name, values)

	for document_type, row in stored.items():
		hit = hits.get(document_type)
		if hit and hit.found_by:
			continue
		if hit and cint(row.no_personal_data):
			continue  # the doctype is still there and a person has decided on it: the decision stays on record
		# Results belong to the scan: whoever may start it does not need the right to delete them by hand.
		frappe.delete_doc(RESULT, row.name, ignore_permissions=True, force=True)
		removed += 1

	return {
		"found": frappe.db.count(RESULT),
		"new": new,
		"removed": removed,
		"not_assigned": frappe.db.count(RESULT, {"status": NOT_ASSIGNED}),
	}


def _found_by(hit, assigned):
	if hit.personal_fields:
		return PERSONAL_FIELDS
	if hit.people_links:
		return LINKS_TO_PEOPLE
	if hit.in_delete_my_data:
		return DELETE_MY_DATA
	if assigned:
		return PROCESSING_ACTIVITY
	return None


def _values(hit):
	return {
		"app": hit.app,
		"module": hit.module,
		"is_single": hit.is_single,
		"found_by": hit.found_by,
		"personal_fields": "\n".join(field.name for field in hit.personal_fields),
		"personal_fields_display": ", ".join(field.label for field in hit.personal_fields),
		"people_links": "\n".join(field.name for field in hit.people_links),
		"people_links_display": ", ".join(f"{field.label} ({field.target})" for field in hit.people_links),
		"in_delete_my_data": hit.in_delete_my_data,
		"can_hold_files": hit.can_hold_files,
	}


def sync_status(document_types):
	"""The results of these doctypes follow the register. Called when a processing activity was saved or deleted."""
	document_types = sorted({document_type for document_type in document_types if document_type})
	if not document_types:
		return
	for row in frappe.get_all(
		RESULT,
		filters={"document_type": ["in", document_types]},
		fields=["name", "document_type", "status", "no_personal_data"],
	):
		assigned = bool(processing_activities(row.document_type))
		if assigned and cint(row.no_personal_data):
			# A processing activity now names the doctype, so the mark "no personal data" no longer holds. The person who
			# changed the processing activity decided that; the result's history keeps the mark and its reason.
			doc = frappe.get_doc(RESULT, row.name)
			doc.no_personal_data = 0
			# The right to change the processing activity is what counts here, and it was checked when that was saved.
			doc.save(ignore_permissions=True)
			frappe.msgprint(
				_("{0} was marked as holding no personal data. The mark was removed.").format(
					frappe.bold(row.document_type)
				),
				alert=True,
			)
			continue
		status = status_of(assigned, row.no_personal_data)
		if status != row.status:
			frappe.db.set_value(RESULT, row.name, "status", status)


def scan_after_update(app_name=None):
	"""After an update or a new app, new doctypes appear in the scan results. Behind a switch that is off at first.

	A scan that fails must not stop an update: the error is written to the Error Log and the update goes on."""
	if not frappe.db.exists("DocType", SETTINGS) or not frappe.db.exists("DocType", RESULT):
		return
	if not cint(frappe.db.get_single_value(SETTINGS, "scan_after_update", cache=False)):
		return
	frappe.db.savepoint("data_protection_scan")
	try:
		run()
	except Exception:
		frappe.db.rollback(save_point="data_protection_scan")
		frappe.log_error(title="Data protection scan after an update")
