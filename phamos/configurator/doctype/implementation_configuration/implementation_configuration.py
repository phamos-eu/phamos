# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Implementation Configuration (#2245): what a prospect or a staff member configured.

Modules are rows shaped like Implementation Item, so they can be copied into an Implementation
at kick-off. What Sales filters on are real fields; every other answer is in `answers`, a JSON
object with a schema version.
"""

import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, getdate, now_datetime
from frappe.utils.nestedset import get_descendants_of


MIN_LEVEL, MAX_LEVEL = 1, 6
# Felt depth from the slider (#2381): 0 is "not given", 10 the deepest.
MAX_FELT_DEPTH = 10
SCHEMA_VERSIONS = {1}
PRIORITY_KEYS = {"time": "Go-Live Date", "budget": "Budget", "scope": "Scope"}


class ImplementationConfiguration(Document):
	def validate(self):
		self.set_sales_contact()
		self.validate_modules()
		self.set_top_priority()
		self.set_submitted_on()
		self.validate_answers()
		self.validate_skipped()
		self.validate_item_group("hosting", "hosting_item_group")
		self.validate_item_group("sla", "sla_item_group")

	def set_sales_contact(self):
		if not self.sales_contact:
			self.sales_contact = frappe.db.get_single_value("Configurator Settings", "default_sales_contact")

	def validate_modules(self):
		seen = set()
		for row in self.modules:
			if not MIN_LEVEL <= cint(row.target_level) <= MAX_LEVEL:
				frappe.throw(_("Row {0}: the target level must be between 1 and 6.").format(row.idx))
			if not 0 <= cint(row.felt_depth) <= MAX_FELT_DEPTH:
				frappe.throw(_("Row {0}: the felt depth must be between 0 and 10.").format(row.idx))
			if row.went_live_on and getdate(row.went_live_on) > getdate():
				frappe.throw(_("Row {0}: the day a module went live can't be in the future.").format(row.idx))
			if row.module in seen:
				frappe.throw(_("Module {0} is listed more than once.").format(row.module))
			seen.add(row.module)

	def set_top_priority(self):
		"""top_priority is the first key of priority_order; unknown or repeated keys are refused."""
		keys = [key.strip().lower() for key in (self.priority_order or "").split(",") if key.strip()]
		for key in keys:
			if key not in PRIORITY_KEYS:
				frappe.throw(_("Unknown priority {0}. Use time, budget and scope.").format(key))
		if len(set(keys)) != len(keys):
			frappe.throw(_("Each priority may appear only once."))
		self.priority_order = ",".join(keys)
		self.top_priority = PRIORITY_KEYS[keys[0]] if keys else None

	def set_submitted_on(self):
		"""Set when the configuration is first sent to phamos; never changed afterwards, nor set by hand."""
		before = self.get_doc_before_save()
		if before and before.submitted_on:
			self.submitted_on = before.submitted_on
		else:
			self.submitted_on = now_datetime() if self.status == "Sent" else None

	def validate_answers(self):
		answers = _parse_json(self.answers, _("Answers"))
		if not answers:
			return
		if not isinstance(answers, dict):
			frappe.throw(_("Answers must be an object with a schema version."))
		if answers.get("schema") not in SCHEMA_VERSIONS:
			frappe.throw(_("Unknown answers schema {0}.").format(answers.get("schema")))

	def validate_skipped(self):
		skipped = _parse_json(self.skipped, _("Skipped"))
		if not skipped:
			return
		if not isinstance(skipped, list) or not all(isinstance(key, str) for key in skipped):
			frappe.throw(_("Skipped must be a list of question keys."))
		# Frappe stores dicts of a JSON field as text, but not lists
		self.skipped = json.dumps(skipped)

	def validate_item_group(self, field, settings_field):
		"""A hosting or SLA Item must be in the Item Group set in Configurator Settings, if one is set.

		Checked only when the Item is new or changed: a later change of the settings must not block saving an
		older configuration for something else (a status, a comment).
		"""
		if not self.is_new() and not self.has_value_changed(field):
			return
		item, group = self.get(field), frappe.db.get_single_value("Configurator Settings", settings_field)
		if not item or not group:
			return
		item_group = frappe.db.get_value("Item", item, "item_group")
		if item_group != group and item_group not in get_descendants_of(
			"Item Group", group, ignore_permissions=True
		):
			frappe.throw(
				_("{0} {1} is not in Item Group {2}.").format(_(self.meta.get_label(field)), item, group)
			)

	def on_update(self):
		# Sent and Quoted each keep a revision (#2269).
		from phamos.configurator.revisions import on_status_change

		on_status_change(self)

	def on_trash(self):
		from phamos.configurator.doctype.estimate_round.estimate_round import close_rounds
		from phamos.configurator.revisions import delete_revisions

		# The estimates stay: they name no customer and feed the ranges of other projects (#2570).
		close_rounds(self.name, unlink=True)
		delete_revisions(self.name)

	def to_implementation_items(self):
		"""The modules as rows for Implementation.modules (Implementation Item)."""
		return [
			{"module": row.module, "target_level": cint(row.target_level), "comments": row.comments}
			for row in self.modules
		]


def _parse_json(value, label):
	if not value or isinstance(value, (dict, list)):
		return value
	try:
		return json.loads(value)
	except ValueError:
		frappe.throw(_("{0} is not valid JSON.").format(label))
