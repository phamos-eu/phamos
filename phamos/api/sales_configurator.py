# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

"""The configurator's funnel in the Sales Cockpit (phamos/phamos#2544): the figures of the Desk report
"Configurator Funnel", counted by the same code, so both always agree."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, nowdate

from phamos.configurator.report.configurator_funnel.configurator_funnel import get_rows, get_sessions
from phamos.configurator.steps import step_log_enabled

# The step log keeps its rows for 90 days (Log Settings).
PERIODS = (7, 30, 90)
LANGUAGES = ("de", "en")


@frappe.whitelist()
def get_configurator_funnel(days=30, language=None, include_staff=0):
	from phamos.api.sales_leads import _check_lead_access

	_check_lead_access()
	days = cint(days)
	if days not in PERIODS or (language and language not in LANGUAGES):
		frappe.throw(_("Unknown filter for the configurator funnel"))
	filters = frappe._dict(
		from_date=add_days(nowdate(), -days),
		to_date=nowdate(),
		language=language or None,
		include_staff=cint(include_staff),
	)
	sessions = get_sessions(filters)
	*stages, sent = get_rows(sessions)
	return {
		"from_date": filters.from_date,
		"to_date": filters.to_date,
		"step_log_enabled": step_log_enabled(),
		"sessions": len(sessions),
		"sent": sent["finished"],
		"stages": stages,
		"biggest_loss": biggest_loss(stages),
	}


def biggest_loss(stages):
	"""The stage most sessions did not finish; the earlier one if two are equal."""
	worst = max(stages, key=lambda row: row["started"] - row["finished"])
	lost = worst["started"] - worst["finished"]
	return {"stage": worst["stage"], "lost": lost, "started": worst["started"]} if lost else None
