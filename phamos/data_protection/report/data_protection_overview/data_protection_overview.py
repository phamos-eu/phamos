# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""Data Protection Overview (#2540): what each processing activity still lacks, and how far the register is.

One row per processing activity the user may read. On top: how many are approved, how many still have open points, and
how many doctypes the scan found that are in no processing activity yet. It reads the register only.
"""

import frappe
from frappe import _

from phamos.data_protection import scan
from phamos.data_protection.doctype.processing_activity.processing_activity import (
	APPROVED,
	TO_CHECK,
)
from phamos.data_protection.doctype.processing_activity.processing_activity import (
	DOCTYPE as ACTIVITY,
)


def execute(filters=None):
	rows = get_rows()
	return get_columns(), rows, None, None, get_summary(rows)


def get_columns():
	return [
		# Not a Link column: Desk translates the text of a link, and "Employees" would read "Mitarbeiter" in German.
		# The browser makes the link itself.
		{
			"fieldname": "processing_activity",
			"label": _("Processing Activity"),
			"fieldtype": "Data",
			"width": 270,
		},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 140},
		{"fieldname": "purpose", "label": _("Purpose"), "fieldtype": "Data", "width": 90},
		{"fieldname": "legal_basis", "label": _("Legal Basis"), "fieldtype": "Data", "width": 170},
		{"fieldname": "doctypes", "label": _("Doctypes"), "fieldtype": "Data", "width": 90},
		{"fieldname": "periods", "label": _("Periods"), "fieldtype": "Data", "width": 130},
		{"fieldname": "systems", "label": _("Systems and Receivers"), "fieldtype": "Data", "width": 110},
		{
			"fieldname": "responsible",
			"label": _("Responsible Person"),
			"fieldtype": "Link",
			"options": "User",
			"width": 190,
		},
		{"fieldname": "approved_on", "label": _("Approved On"), "fieldtype": "Datetime", "width": 160},
	]


def _rows_per_activity(child_doctype, parentfield):
	counts = {}
	for parent in frappe.get_all(
		child_doctype, filters={"parenttype": ACTIVITY, "parentfield": parentfield}, pluck="parent"
	):
		counts[parent] = counts.get(parent, 0) + 1
	return counts


def get_rows():
	activities = frappe.get_list(
		ACTIVITY,
		fields=["name", "status", "responsible", "legal_basis", "open_points", "approved_on"],
		order_by="name asc",
		limit_page_length=0,
	)
	doctypes = _rows_per_activity("Processing Activity DocType", "doctypes")
	systems = _rows_per_activity("Processing Activity System", "systems")
	open_word, done = _("open"), "✓"

	rows = []
	for activity in activities:
		points = dict(
			point.partition(":")[::2] for point in (activity.open_points or "").split("\n") if point
		)
		open_fields = [
			key for key in ("purpose", "legal_basis", "doctypes", "periods", "systems") if key in points
		]
		if "periods" in points:
			open_rows, _sep, all_rows = points["periods"].partition("/")
			periods = _("{0} of {1} open").format(open_rows, all_rows)
		else:
			periods = done if doctypes.get(activity.name) else ""
		rows.append(
			{
				"processing_activity": activity.name,
				"status": _(activity.status or TO_CHECK),
				"approved": 1 if activity.status == APPROVED else 0,
				"purpose": open_word if "purpose" in points else done,
				"legal_basis": _(activity.legal_basis) if activity.legal_basis else open_word,
				"doctypes": doctypes.get(activity.name) or open_word,
				"periods": periods,
				"systems": systems.get(activity.name) or open_word,
				"responsible": activity.responsible,
				"approved_on": activity.approved_on,
				# For the colours in the browser; not a column.
				"open_fields": open_fields,
			}
		)
	return rows


def get_summary(rows):
	approved = sum(row["approved"] for row in rows)
	to_check = len(rows) - approved
	with_open_points = sum(1 for row in rows if row["open_fields"])
	summary = [
		{"label": _("Processing Activities"), "value": len(rows), "datatype": "Int", "indicator": "Blue"},
		{"label": _("Approved"), "value": approved, "datatype": "Int", "indicator": "Green"},
		{
			"label": _("To Check"),
			"value": to_check,
			"datatype": "Int",
			"indicator": "Orange" if to_check else "Green",
		},
		{
			"label": _("With Open Points"),
			"value": with_open_points,
			"datatype": "Int",
			"indicator": "Orange" if with_open_points else "Green",
		},
	]
	if frappe.db.count(scan.RESULT):
		not_assigned = frappe.db.count(scan.RESULT, {"status": scan.NOT_ASSIGNED})
		summary.append(
			{
				"label": _("Doctypes Not Assigned"),
				"value": not_assigned,
				"datatype": "Int",
				"indicator": "Red" if not_assigned else "Green",
			}
		)
	else:
		# No scan yet: a zero would look like "everything is assigned".
		summary.append(
			{
				"label": _("Doctypes Not Assigned"),
				"value": _("Not scanned yet"),
				"datatype": "Data",
				"indicator": "Orange",
			}
		)
	return summary
