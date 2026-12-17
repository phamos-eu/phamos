# Copyright (c) 2026, Phamos and contributors
# For license information, please see license.txt

"""OKR Review page (#2360): the OKRs as an org chart and their key results as a list.

The page only reads. Progress is the stored OKR progress (#2309), and the status of an OKR or
a key result is okr_progress_status, the same as in the OKR form.
"""

import frappe
from frappe.utils import date_diff, get_fullname, getdate, nowdate

from phamos.okr_addon.doctype.okr.okr import (
	CADENCE_MONTHS,
	okr_progress_status,
	period_elapsed_percent,
)


STALE_DAYS = 14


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

	def data(self):
		rows = self._key_result_rows()
		self.fed_rows = self._fed_rows(rows)
		return {
			"today": self.today,
			"levels": sorted(self.levels.items(), key=lambda item: item[1]),
			"okrs": [self._okr(okr, rows.get(okr.name, [])) for okr in self.okrs.values()],
			"krs": [self._key_result(row) for okr_rows in rows.values() for row in okr_rows],
		}

	def _fed_rows(self, rows):
		"""PROTOTYPE #2363: the key result rows whose values come from child OKRs."""
		fed = set()
		for name in rows:
			doc = frappe.get_doc("OKR", name)
			by_row, _unlinked = doc.child_okrs_by_row()
			fed.update(row.name for row, children in zip(doc.measurables, by_row, strict=True) if children)
		return fed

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
			"confidence": okr.confidence_level,
		}

	def _key_result(self, row):
		okr = self.okrs[row.parent]
		due = row.time_bound or okr.target_date
		return {
			# PROTOTYPE #2363: id, baseline, confidence, notes, last_check_in and fed
			"id": row.name,
			"baseline": row.baseline_value,
			"confidence": row.confidence,
			"notes": row.notes,
			"last_check_in": row.last_check_in,
			"fed": row.name in self.fed_rows,
			"okr": okr.name,
			"title": row.kr_title or row.metric_name,
			"percent": row.percent_complete or 0,
			"current": row.current_value,
			"target": row.committed_target,
			"target_date": due,
			"days_left": date_diff(due, self.today) if due else None,
			"status": status(row.percent_complete, due, CADENCE_MONTHS.get(okr.okr_cadence, 3), self.today),
		}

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
				"confidence_level",
				"modified",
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
				"baseline_value",
				"confidence",
				"notes",
				"last_check_in",
				"metric_name",
				"kr_title",
				"percent_complete",
				"current_value",
				"committed_target",
				"time_bound",
			],
			order_by="parent asc, idx asc",
		):
			rows.setdefault(row.parent, []).append(row)
		return rows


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
