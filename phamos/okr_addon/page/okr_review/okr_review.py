# Copyright (c) 2026, Phamos and contributors
# For license information, please see license.txt

"""OKR Review page (#2360): the OKRs as an org chart and their key results as a list.

Progress is the stored OKR progress (#2309), and the status of an OKR or a key result is
okr_progress_status, the same as in the OKR form. The page writes only through the pop-ups of
okr_dialogs.bundle.js; can_create and can_write say which of them a card offers (#2392).
The Review tab (#2363) saves with okr.check_in: can_check_in and the key result fields below are its data,
and overview counts the key results per department.
"""

import frappe
from frappe.utils import date_diff, flt, get_fullname, getdate, nowdate

from phamos.okr_addon.doctype.okr.okr import (
	CADENCE_MONTHS,
	CHECK_IN_DAYS,
	okr_progress_status,
	period_elapsed_percent,
)


STALE_DAYS = 14
# Days until a key result is due for an update when its OKR has no Check-in Frequency (#2363)
DEFAULT_CHECK_IN_DAYS = 7
REVIEW_STATUSES = ("overdue", "behind", "on track", "done")


@frappe.whitelist(methods=["GET"])
def get_review_data() -> dict:
	"""Every OKR the user can read, with its department and status, and its key result rows."""
	frappe.has_permission("OKR", "read", throw=True)
	return OkrReview(getdate(nowdate())).data()


class OkrReview:
	def __init__(self, today):
		self.today = today
		self.okrs = {okr.name: okr for okr in self._read_okrs()}
		self.levels = _okr_type_levels()
		# Without write on the DocType, no OKR is writable: skip the check per OKR
		self.may_write = frappe.has_permission("OKR", "write")
		self.user = frappe.session.user

	def data(self):
		rows = self._key_result_rows()
		okrs = [self._okr(okr, rows.get(okr.name, [])) for okr in self.okrs.values()]
		krs = [self._key_result(row) for okr_rows in rows.values() for row in okr_rows]
		return {
			"today": self.today,
			"can_create": bool(frappe.has_permission("OKR", "create")),
			"levels": sorted(self.levels.items(), key=lambda item: item[1]),
			"okrs": okrs,
			"krs": krs,
			"overview": self.overview(okrs, krs),
		}

	def overview(self, okrs, krs):
		"""The Review tab's start screen (#2363): one line per department of the OKRs that are not done.

		A line counts the key results per status, averages their confidence, and lists the people
		with key results due for an update. The OKRs without a department come first.
		okrs, krs: as data gives them.
		"""
		open_okrs = {okr["name"]: okr for okr in okrs if okr["status"] != "done"}
		pairs = {}
		for okr in open_okrs.values():
			pairs.setdefault(okr["department"], [])
		for kr in krs:
			okr = open_okrs.get(kr["okr"])
			if okr:
				pairs[okr["department"]].append((kr, okr))
		ordered = sorted(pairs, key=lambda department: (department is not None, department or ""))
		return [overview_line(department, pairs[department]) for department in ordered]

	def department(self, okr):
		"""A Department OKR's own department, else the one of the nearest Department OKR above it."""
		seen = set()
		while okr and okr.name not in seen:
			seen.add(okr.name)
			if okr.okr_type == "Department":
				return okr.specific_okr_type
			okr = self.okrs.get(okr.parent_okr)
		return None

	def _okr(self, okr, rows):
		months = CADENCE_MONTHS.get(okr.okr_cadence, 3)
		can_write = self._can_write(okr)
		return {
			"name": okr.name,
			"title": okr.title or okr.name,
			"okr_type": okr.okr_type,
			"level": self.levels.get(okr.okr_type),
			"department": self.department(okr),
			"responsible_person": okr.responsible_person,
			"responsible_name": get_fullname(okr.responsible_person) if okr.responsible_person else "",
			"parent_okr": okr.parent_okr if okr.parent_okr in self.okrs else None,
			"target_date": okr.target_date,
			"progress": okr.progress or 0,
			"time_used": time_used(okr.target_date, months, self.today),
			"status": status(okr.progress, okr.target_date, months, self.today),
			"kr_count": len(rows),
			"stale": date_diff(self.today, okr.modified) > STALE_DAYS,
			"can_write": can_write,
			"confidence": okr.confidence_level,
			"check_in_frequency": okr.check_in_frequency,
			# The rule of okr.check_in: the responsible person, or a user with write access
			"can_check_in": can_write
			or (bool(okr.responsible_person) and okr.responsible_person == self.user),
		}

	def _can_write(self, okr):
		return bool(self.may_write and frappe.has_permission("OKR", "write", doc=okr.name))

	def _key_result(self, row):
		okr = self.okrs[row.parent]
		due = row.time_bound or okr.target_date
		# The child OKRs set the % of a calculated row: its Current Value says nothing (#2391)
		calculated = bool(row.fed_by_child_okrs and not row.override_child_progress)
		kr_status = status(row.percent_complete, due, CADENCE_MONTHS.get(okr.okr_cadence, 3), self.today)
		return {
			"okr": okr.name,
			"row": row.name,
			"title": row.kr_title or row.metric_name,
			"percent": row.percent_complete or 0,
			"baseline": row.baseline_value,
			"current": None if calculated else row.current_value,
			"target": row.committed_target,
			"target_date": due,
			"days_left": date_diff(due, self.today) if due else None,
			"status": kr_status,
			"confidence": row.confidence,
			"ref_link": row.ref_link,
			"notes": row.notes,
			"last_check_in": row.last_check_in,
			"calculated": calculated,
			"due": not calculated and kr_status != "done" and self._due(row.last_check_in, okr),
		}

	def _due(self, last_check_in, okr):
		"""Due for an update (#2363): never checked in, or its OKR's Check-in Frequency has passed."""
		if not last_check_in:
			return True
		days = CHECK_IN_DAYS.get(okr.check_in_frequency, DEFAULT_CHECK_IN_DAYS)
		return date_diff(self.today, last_check_in) >= days

	def _read_okrs(self):
		return frappe.get_list(
			"OKR",
			fields=[
				"name",
				"title",
				"okr_type",
				"specific_okr_type",
				"parent_okr",
				"responsible_person",
				"target_date",
				"okr_cadence",
				"progress",
				"modified",
				"confidence_level",
				"check_in_frequency",
			],
			order_by="lft asc",
			limit_page_length=0,
		)

	def _key_result_rows(self):
		if not self.okrs:
			return {}
		rows = {}
		for row in frappe.get_all(
			"Measurable",
			filters={"parenttype": "OKR", "parent": ["in", list(self.okrs)]},
			fields=[
				"name",
				"parent",
				"metric_name",
				"kr_title",
				"percent_complete",
				"current_value",
				"committed_target",
				"time_bound",
				"fed_by_child_okrs",
				"override_child_progress",
				"baseline_value",
				"confidence",
				"ref_link",
				"notes",
				"last_check_in",
			],
			order_by="parent asc, idx asc",
		):
			rows.setdefault(row.parent, []).append(row)
		return rows


def overview_line(department, pairs):
	"""One department of the overview (#2363). pairs: (key result, its OKR), as data gives them.

	A key result without a date counts as on track: okr_progress_status says so for it.
	"""
	line = {"department": department}
	for status_name in REVIEW_STATUSES:
		line[status_name] = 0
	for kr, _okr in pairs:
		line["on track" if kr["status"] == "no date" else kr["status"]] += 1
	rated = [flt(kr["confidence"]) for kr, _okr in pairs if flt(kr["confidence"])]
	line["confidence"] = round(sum(rated) / len(rated)) if rated else None
	due = {}
	for kr, okr in pairs:
		if kr["due"] and okr["responsible_person"]:
			person = due.setdefault(
				okr["responsible_person"],
				{"user": okr["responsible_person"], "name": okr["responsible_name"], "count": 0},
			)
			person["count"] += 1
	line["due"] = sorted(due.values(), key=lambda person: person["name"])
	return line


def status(percent, due_date, months, today):
	"""okr_progress_status, plus "no date" where okr_progress_status would say "on track"."""
	if (percent or 0) < 100 and not due_date:
		return "no date"
	return okr_progress_status(percent, due_date, months, today)


def time_used(due_date, months, today):
	"""Share of the period that has passed, 0 to 100. The period starts one cadence before the due date."""
	if not due_date:
		return None
	return round(period_elapsed_percent(due_date, months, today), 1)


def _okr_type_levels():
	"""{okr_type: level} from OKR Setting; a row without a level takes its position."""
	rows = frappe.get_all(
		"OKR Type", filters={"parenttype": "OKR Setting"}, fields=["okr_type", "level", "idx"]
	)
	return {row.okr_type: row.level or row.idx for row in rows}
