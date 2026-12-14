# PROTOTYPE for phamos/phamos#2360 (option C: KR review list as a Script Report). Do not merge.

import frappe
from frappe import _

from phamos.okr_addon.prototype_2360 import build_review_data


PACE_ORDER = {"Overdue": 0, "Behind": 1, "On pace": 2, "No date": 3, "Done": 4}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = build_review_data()
	rows = [kr for kr in data["krs"] if _keep(kr, filters)]
	rows.sort(
		key=lambda kr: (
			PACE_ORDER.get(kr["pace"], 9),
			kr["days_left"] if kr["days_left"] is not None else 9999,
		)
	)
	for kr in rows:
		kr["linked"] = ", ".join(kr["linked_okrs"])
	return _columns(), rows, None, _chart(rows), _summary(rows)


def _keep(kr, f):
	view = f.view or "Current"
	if view == "Current" and (kr["pace"] in ("Overdue", "Done") or kr["days_left"] is None):
		return False
	if view == "Overdue" and kr["pace"] != "Overdue":
		return False
	if f.department and kr["department"] != f.department:
		return False
	if f.responsible_person and kr["responsible_person"] != f.responsible_person:
		return False
	if f.okr_type and kr["okr_type"] != f.okr_type:
		return False
	if f.okr and kr["okr"] != f.okr:
		return False
	return True


def _columns():
	return [
		{"fieldname": "pace", "label": _("Status"), "fieldtype": "Data", "width": 90},
		{"fieldname": "kr_title", "label": _("Key Result"), "fieldtype": "Data", "width": 220},
		{
			"fieldname": "percent",
			"label": _("Progress"),
			"fieldtype": "Percent",
			"precision": 1,
			"width": 110,
		},
		{"fieldname": "current", "label": _("Current"), "fieldtype": "Float", "precision": 1, "width": 90},
		{"fieldname": "target", "label": _("Target"), "fieldtype": "Float", "precision": 1, "width": 90},
		{"fieldname": "due_date", "label": _("Due"), "fieldtype": "Date", "width": 100},
		{"fieldname": "days_left", "label": _("Days left"), "fieldtype": "Int", "width": 80},
		{"fieldname": "okr", "label": _("OKR"), "fieldtype": "Link", "options": "OKR", "width": 120},
		{"fieldname": "okr_title", "label": _("OKR Title"), "fieldtype": "Data", "width": 200},
		{"fieldname": "okr_type", "label": _("Level"), "fieldtype": "Data", "width": 100},
		{
			"fieldname": "department",
			"label": _("Department"),
			"fieldtype": "Link",
			"options": "Department",
			"width": 140,
		},
		{"fieldname": "responsible_name", "label": _("Responsible"), "fieldtype": "Data", "width": 140},
		{"fieldname": "linked", "label": _("Child OKRs"), "fieldtype": "Data", "width": 140},
	]


def _chart(rows):
	labels = list(PACE_ORDER)
	return {
		"data": {
			"labels": labels,
			"datasets": [
				{"name": _("KRs"), "values": [sum(1 for r in rows if r["pace"] == p) for p in labels]}
			],
		},
		"type": "bar",
		"colors": ["#e24c4c"],
		"barOptions": {"spaceRatio": 0.5},
	}


def _summary(rows):
	def count(pace):
		return sum(1 for r in rows if r["pace"] == pace)

	return [
		{"label": _("Key Results"), "value": len(rows), "indicator": "Blue"},
		{"label": _("On pace"), "value": count("On pace"), "indicator": "Green"},
		{"label": _("Behind"), "value": count("Behind"), "indicator": "Orange"},
		{"label": _("Overdue"), "value": count("Overdue"), "indicator": "Red"},
	]
