# PROTOTYPE for phamos/phamos#2360 (OKR review and display). Throwaway code: do not merge.
#
# Data for the "KR Review (Prototype)" report and the "OKR Review (Prototype)" page.
# Progress is calculated live from the KR rows, because the stored OKR progress of a parent
# can be stale (after_save in okr.py never runs, see #2308).

import frappe
from frappe.utils import add_months, date_diff, getdate, today

from phamos.okr_addon.doctype.okr.okr import parse_parent_kra


CADENCE_MONTHS = {"Annual": 12, "Quarterly": 3, "Monthly": 1}
STALE_DAYS = 14


@frappe.whitelist(methods=["GET"])
def get_review_data() -> dict:
	frappe.has_permission("OKR", "read", throw=True)
	return build_review_data()


def build_review_data():
	okrs = frappe.get_list(
		"OKR",
		fields=[
			"name",
			"title",
			"okr_type",
			"specific_okr_type",
			"target_date",
			"responsible_person",
			"okr_cadence",
			"parent_okr",
			"parent_kra",
			"progress",
			"modified",
		],
		limit_page_length=0,
	)
	by_name = {o.name: o for o in okrs}
	rows = frappe.get_all(
		"Measurable",
		filters={"parenttype": "OKR", "parent": ["in", list(by_name) or [""]]},
		fields=[
			"name",
			"parent",
			"idx",
			"metric_name",
			"kr_title",
			"baseline_value",
			"committed_target",
			"current_value",
			"percent_complete",
			"time_bound",
		],
		order_by="parent, idx",
	)
	krs_by_okr = {}
	for row in rows:
		krs_by_okr.setdefault(row.parent, []).append(row)

	levels = _type_levels()
	departments = _employee_departments({o.responsible_person for o in okrs if o.responsible_person})
	user_names = _user_names({o.responsible_person for o in okrs if o.responsible_person})
	children = {}
	for o in okrs:
		if o.parent_okr in by_name:
			children.setdefault(o.parent_okr, []).append(o)

	memo = {}

	def okr_progress(name, seen=()):
		if name in memo:
			return memo[name]
		if name in seen:
			return 0
		okr = by_name[name]
		krs = krs_by_okr.get(name, [])
		kr_values = []
		for i, kr in enumerate(krs):
			linked = [c for c in children.get(name, []) if _links_to_row(c.parent_kra, kr, i, krs)]
			if linked:
				kr.linked_okrs = [c.name for c in linked]
				kr.live_percent = sum(okr_progress(c.name, (*seen, name)) for c in linked) / len(linked)
			else:
				kr.linked_okrs = []
				kr.live_percent = _own_percent(kr)
			kr_values.append(kr.live_percent)
		if kr_values:
			value = sum(kr_values) / len(kr_values)
		elif children.get(name):
			value = sum(okr_progress(c.name, (*seen, name)) for c in children[name]) / len(children[name])
		else:
			value = okr.progress or 0
		memo[name] = round(value, 1)
		return memo[name]

	now = getdate(today())
	result_okrs, result_krs = [], []
	for o in okrs:
		progress = okr_progress(o.name)
		start, elapsed = _window(o, now)
		result_okrs.append(
			{
				"name": o.name,
				"title": o.title or o.name,
				"okr_type": o.okr_type,
				"level": levels.get(o.okr_type, 99),
				"department": _department(o, by_name, departments),
				"responsible_person": o.responsible_person,
				"responsible_name": user_names.get(o.responsible_person, o.responsible_person),
				"parent_okr": o.parent_okr if o.parent_okr in by_name else None,
				"target_date": o.target_date,
				"start_date": start,
				"progress": progress,
				"stored_progress": o.progress,
				"elapsed": elapsed,
				"pace": _pace(progress, elapsed, o.target_date, now),
				"days_left": date_diff(o.target_date, now) if o.target_date else None,
				"stale": date_diff(now, o.modified) > STALE_DAYS,
				"kr_count": len(krs_by_okr.get(o.name, [])),
			}
		)
		for kr in krs_by_okr.get(o.name, []):
			due = kr.time_bound or o.target_date
			kr_elapsed = _elapsed(start, due, now)
			result_krs.append(
				{
					"okr": o.name,
					"okr_title": o.title or o.name,
					"okr_type": o.okr_type,
					"kr": kr.metric_name,
					"kr_title": kr.kr_title or kr.metric_name,
					"baseline": kr.baseline_value,
					"target": kr.committed_target,
					"current": kr.current_value,
					"percent": round(kr.live_percent, 1),
					"linked_okrs": kr.linked_okrs,
					"due_date": due,
					"days_left": date_diff(due, now) if due else None,
					"pace": _pace(kr.live_percent, kr_elapsed, due, now),
				}
			)
	for kr in result_krs:
		okr = next(x for x in result_okrs if x["name"] == kr["okr"])
		kr["department"] = okr["department"]
		kr["responsible_person"] = okr["responsible_person"]
		kr["responsible_name"] = okr["responsible_name"]
		kr["level"] = okr["level"]
	return {"today": now, "okrs": result_okrs, "krs": result_krs, "levels": levels}


def _links_to_row(parent_kra, kr, row_index, krs):
	metric_name, idx = parse_parent_kra(parent_kra)
	if not metric_name or metric_name != kr.metric_name:
		return False
	if idx is not None:
		return idx == row_index
	first = next(i for i, r in enumerate(krs) if r.metric_name == metric_name)
	return first == row_index


def _own_percent(kr):
	base, target, current = kr.baseline_value, kr.committed_target, kr.current_value
	if target is not None and base is not None and current is not None and target != base:
		return min(max((current - base) / (target - base) * 100, 0), 100)
	return kr.percent_complete or 0


def _window(okr, now):
	if not okr.target_date:
		return None, None
	start = add_months(okr.target_date, -CADENCE_MONTHS.get(okr.okr_cadence, 3))
	return start, _elapsed(start, okr.target_date, now)


def _elapsed(start, end, now):
	if not start or not end:
		return None
	total = date_diff(end, start)
	if total <= 0:
		return 100
	return round(min(max(date_diff(now, start) / total * 100, 0), 100), 1)


def _pace(progress, elapsed, due, now):
	if progress >= 100:
		return "Done"
	if not due:
		return "No date"
	if getdate(due) < now:
		return "Overdue"
	if elapsed is None or progress >= elapsed - 10:
		return "On pace"
	return "Behind"


def _department(okr, by_name, employee_departments):
	node, seen = okr, set()
	while node and node.name not in seen:
		seen.add(node.name)
		if node.okr_type == "Department" and node.specific_okr_type:
			return node.specific_okr_type
		node = by_name.get(node.parent_okr)
	return employee_departments.get(okr.responsible_person)


def _type_levels():
	rows = frappe.get_all(
		"OKR Type", filters={"parenttype": "OKR Setting"}, fields=["okr_type", "level", "idx"]
	)
	return {r.okr_type: (r.level or r.idx) for r in rows}


def _employee_departments(users):
	if not users:
		return {}
	rows = frappe.get_all(
		"Employee", filters={"user_id": ["in", list(users)]}, fields=["user_id", "department"]
	)
	return {r.user_id: r.department for r in rows if r.department}


def _user_names(users):
	if not users:
		return {}
	rows = frappe.get_all("User", filters={"name": ["in", list(users)]}, fields=["name", "full_name"])
	return {r.name: r.full_name or r.name for r in rows}
