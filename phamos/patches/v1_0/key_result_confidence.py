# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Key results get a confidence; the OKR's confidence and progress are calculated from them (#2365).

Each key result row gets its OKR's current Confidence Level, so the calculated confidence of an OKR
with only its own key results stays as it was. Then recalculate_okr_progress recalculates every
OKR, the deepest first: progress no longer counts a child OKR that feeds a key result row twice,
and a row fed by child OKRs takes their confidence. An OKR without key results and child OKRs has
no confidence afterwards. Risk Status is gone; old check-in comments keep its values.
"""

import frappe

from phamos.patches.v1_0.recalculate_okr_progress import execute as recalculate_okr_progress


def execute():
	for name, confidence in frappe.get_all("OKR", fields=["name", "confidence_level"], as_list=True):
		frappe.db.set_value(
			"Measurable",
			{"parenttype": "OKR", "parent": name},
			"confidence",
			confidence or 0,
			update_modified=False,
		)
	recalculate_okr_progress()
