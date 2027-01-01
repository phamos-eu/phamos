# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The configurator's funnel in the Sales Cockpit (phamos/phamos#2544): the figures of the Desk report
"Configurator Funnel", counted by the same code, so both always agree."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, nowdate

from phamos.api.sales_lead_overview import compare
from phamos.configurator.report.configurator_funnel.configurator_funnel import get_rows, get_sessions
from phamos.configurator.steps import DOCTYPE, step_log_enabled

# The step log keeps its rows for 90 days (Log Settings): three ranges of 30 days.
PERIODS = (7, 30, 90)
LANGUAGES = ("de", "en")
EARLIER_RANGES = 3


@frappe.whitelist()
def get_configurator_funnel(days=30, language=None, include_staff=0):
	from phamos.api.sales_leads import _check_lead_access

	_check_lead_access()
	days = cint(days)
	if days not in PERIODS or (language and language not in LANGUAGES):
		frappe.throw(_("Unknown filter for the configurator funnel"))
	filters = {"language": language or None, "include_staff": cint(include_staff)}
	current = get_range(days, 0, filters)
	log_start = get_log_start()
	earlier = []
	for back in range(1, EARLIER_RANGES + 1):
		# A range the log covers only in part would read as few visitors.
		if not log_start or range_dates(days, back)[0] < log_start:
			break
		earlier.append(get_range(days, back, filters))
	before = earlier[0] if earlier else {}
	return {
		**current,
		"days": days,
		"step_log_enabled": step_log_enabled(),
		"log_start": log_start,
		"earlier": [{key: value for key, value in item.items() if key != "stages"} for item in earlier],
		"compared": {key: compare(current[key], before.get(key)) for key in ("sessions", "sent")},
		"biggest_loss_before": stage_loss(before["stages"], current["biggest_loss"]) if before else None,
	}


def range_dates(days, back):
	"""First and last day of the range of ``days`` days that ends today, or of the one ``back`` ranges earlier."""
	end = add_days(getdate(nowdate()), -days * back)
	return add_days(end, 1 - days), end


def get_log_start():
	"""The oldest day the log still holds, whatever the filters."""
	return frappe.db.get_value(DOCTYPE, {}, "day", order_by="day asc")


def get_range(days, back, filters):
	start, end = range_dates(days, back)
	sessions = get_sessions(frappe._dict(filters, from_date=start, to_date=end))
	*stages, sent = get_rows(sessions)
	return {
		"from_date": start,
		"to_date": end,
		"sessions": len(sessions),
		"sent": sent["finished"],
		"stages": stages,
		"biggest_loss": biggest_loss(stages),
	}


def loss(row):
	return {"stage": row["stage"], "lost": row["started"] - row["finished"], "started": row["started"]}


def biggest_loss(stages):
	"""The stage most sessions did not finish; the earlier one if two are equal."""
	worst = max(map(loss, stages), key=lambda item: item["lost"])
	return worst if worst["lost"] else None


def stage_loss(stages, current):
	"""The same stage in an earlier range."""
	return next(loss(row) for row in stages if row["stage"] == current["stage"]) if current else None
