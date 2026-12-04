# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Implementation Customer Process (#2268): the process a customer actually runs. Internal only.

Choosing a best-practice path while the steps are empty copies its steps once; afterwards the copy is edited freely
and never synced back or forward. No change history yet (#2287).
"""

import frappe
from frappe.model.document import Document


class ImplementationCustomerProcess(Document):
	def validate(self):
		self.copy_steps_from_path()

	def copy_steps_from_path(self):
		if not self.implementation_process or self.steps:
			return
		if not self.is_new() and not self.has_value_changed("implementation_process"):
			return
		self.set("steps", [{"implementation_doctype": name} for name in steps_of(self.implementation_process)])


def steps_of(path):
	"""The library entries of a path's steps, in order."""
	return frappe.get_all("Implementation Process Step", filters={"parent": path, "parenttype": "Implementation Process",
		"parentfield": "steps"}, pluck="implementation_doctype", order_by="idx asc")
