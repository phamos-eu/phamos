# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""One KR per OKR type, such as "Company KR", instead of one KR per key result (#2309).

Each key result row of a typed OKR moves to the KR of its type. An empty KR Title gets the old KR name,
so no description is lost. Child OKRs keep pointing at the same row. KRs nothing links to any more go.
OKRs without a type, or with a type that is not in OKR Setting, keep their KRs.
"""

import frappe

from phamos.okr_addon.doctype.okr.okr import (
	ensure_type_kr,
	move_child_parent_krs,
	parent_kra_values_by_row,
	parse_parent_kra,
)


def execute():
	type_krs = {
		ensure_type_kr(okr_type)
		for okr_type in frappe.get_all("OKR Type", filters={"parent": "OKR Setting"}, pluck="okr_type")
	}
	type_krs.discard(None)
	for okr in frappe.get_all("OKR", filters={"okr_type": ["is", "set"]}, fields=["name", "okr_type"]):
		kr = ensure_type_kr(okr.okr_type)
		if kr:
			move_rows_to_type_kr(okr.name, kr)
	delete_unused_krs(keep=type_krs)


def move_rows_to_type_kr(okr_name, kr):
	doc = frappe.get_doc("OKR", okr_name)
	old_values = parent_kra_values_by_row(doc)
	for row in doc.measurables:
		if row.metric_name == kr:
			continue
		if row.metric_name and not (row.kr_title or "").strip():
			row.kr_title = row.metric_name
		row.metric_name = kr
		frappe.db.set_value(
			"Measurable", row.name, {"metric_name": kr, "kr_title": row.kr_title}, update_modified=False
		)
	move_child_parent_krs(okr_name, old_values, parent_kra_values_by_row(doc))


def delete_unused_krs(keep):
	used = set(keep) | set(
		frappe.get_all(
			"Measurable", filters={"metric_name": ["is", "set"]}, pluck="metric_name", distinct=True
		)
	)
	for parent_kra in frappe.get_all("OKR", filters={"parent_kra": ["is", "set"]}, pluck="parent_kra"):
		used.add(parse_parent_kra(parent_kra)[0])
	for name in frappe.get_all("KR", pluck="name"):
		if name in used:
			continue
		try:
			frappe.delete_doc("KR", name, ignore_permissions=True)
		except frappe.LinkExistsError:
			pass  # still linked from elsewhere: keep it
