# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, now_datetime

from phamos.configurator.calendar import add_working_days, company_holidays

CONFIGURATION = "Implementation Configuration"
PAST, NEW = "Past Project", "New Project"
# How long a round is open: a past project in days, a new one in working days, because a quote waits for it.
PAST_DAYS = 14  # when the setting is empty
NEW_WORKING_DAYS = 2


class EstimateRound(Document):
	"""One configuration put to the company (#2570). Everything but the configuration is set here."""

	def before_insert(self):
		from phamos.configurator.estimates import check_enabled, open_round

		check_enabled()
		frappe.has_permission(CONFIGURATION, "read", doc=self.configuration, throw=True)
		# Lock the configuration: two people starting at once must not open two rounds.
		frappe.db.get_value(CONFIGURATION, self.configuration, "name", for_update=True)
		if open_round(self.configuration):
			frappe.throw(_("This configuration is being estimated already."))
		close_rounds(self.configuration)
		now = now_datetime()
		self.kind = PAST if frappe.db.get_value(CONFIGURATION, self.configuration, "implementation") else NEW
		self.opened_on = now
		self.closes_on = add_days(now, _past_days()) if self.kind == PAST else add_working_days(
			now, NEW_WORKING_DAYS, company_holidays())
		self.status = "Open"


def _past_days():
	return cint(frappe.db.get_single_value("Configurator Settings", "estimate_round_days")) or PAST_DAYS


def close_rounds(configuration, unlink=False):
	"""Mark the rounds of a configuration as closed; ``unlink`` also takes the configuration out of them."""
	values = {"status": "Closed"}
	if unlink:
		values["configuration"] = None
	frappe.db.set_value("Estimate Round", {"configuration": configuration}, values)
