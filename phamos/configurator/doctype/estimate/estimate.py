# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

import math

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from phamos.configurator.estimators import names_shown
from phamos.configurator.ranges import MODULE, lines_of

MAX_HOURS = 100_000  # more is a typing mistake


class Estimate(Document):
	"""One person's estimate in one round (#2570), written once. Who may read it: phamos.configurator.estimates.

	The client only says which lines it estimates and the hours. Everything else is copied from the configuration
	here, whichever way the record is made, so it still fits when the configuration changes later.
	"""

	def before_insert(self):
		from phamos.configurator.estimate_rounds import worked_on
		from phamos.configurator.estimates import check_enabled, is_open

		check_enabled()
		self.user = frappe.session.user
		# Only who was told beforehand (save_estimate) is shown with a name.
		self.name_shown = int(bool(self.flags.told_name_is_shown) and names_shown())
		if not is_open(self.round):
			frappe.throw(_("This round is closed."))
		if frappe.db.exists("Estimate", {"round": self.round, "user": self.user}):
			frappe.throw(_("You have already estimated in this round."))
		configuration = frappe.db.get_value("Estimate Round", self.round, "configuration")
		if worked_on(configuration, self.user):
			frappe.throw(_("You worked on this project, so you can't estimate it."))
		self.set_lines(lines_of(frappe.get_doc("Implementation Configuration", configuration)))

	def set_lines(self, asked):
		given = {(row.line_type, row.module or None): row for row in self.lines}
		self.lines = []
		for line in asked:
			row = given.get((line.line_type, line.module))
			hours = _hours(row) if row else None
			if hours:
				self.append("lines", {**line, "hours_from": hours[0], "hours_to": hours[1]})
		if not self.lines:
			frappe.throw(_("Estimate at least one line."))
		self.all_lines = int(len(self.lines) == len(asked))
		modules = [line for line in asked if line.line_type == MODULE]
		self.all_modules = int(bool(modules) and len(modules) == sum(row.line_type == MODULE for row in self.lines))

	def validate(self):
		if not self.is_new():
			frappe.throw(_("An estimate can't be changed."))


def _hours(row):
	"""(from, to) of a line, or None for a line left empty (a number field holds 0 for that)."""
	low, high = flt(row.hours_from), flt(row.hours_to)
	if not low and not high:
		return None
	if not (math.isfinite(low) and math.isfinite(high)) or low < 0 or high > MAX_HOURS:
		frappe.throw(_("Please check the hours."))
	if high < low:
		frappe.throw(_("The higher number of hours must not be below the lower one."))
	return low, high


def on_doctype_update():
	# One estimate per person and round, also when two requests race.
	frappe.db.add_unique("Estimate", ["round", "user"], constraint_name="unique_round_user")
