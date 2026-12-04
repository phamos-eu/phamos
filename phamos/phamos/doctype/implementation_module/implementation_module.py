# Copyright (c) 2025, phamos.eu and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ImplementationModule(Document):
	def validate(self):
		self.validate_dependencies()

	def onload(self):
		# Rendered on the form, not stored (#2267): the library entries of this module.
		self.set_onload("library", frappe.get_all("Implementation Doctype", filters={"module": self.name},
			fields=["name", "doctype_name", "kind", "retired", "description_source"],
			order_by="retired asc, doctype_name asc", limit_page_length=0))

	def validate_dependencies(self):
		"""No self-dependency, no duplicate rows and no direct cycle A → B → A (phamos/phamos#2244)."""
		seen = set()
		for row in self.depends_on or []:
			if row.module == self.name:
				frappe.throw(_("{0} cannot depend on itself.").format(frappe.bold(self.name)))
			if row.module in seen:
				frappe.throw(_("{0} is listed more than once under Works Best Together With.").format(frappe.bold(row.module)))
			seen.add(row.module)
			if frappe.db.exists("Implementation Module Dependency", {"parenttype": "Implementation Module",
					"parentfield": "depends_on", "parent": row.module, "module": self.name}):
				frappe.throw(_("{0} already depends on {1}, so {1} cannot depend on {0}.").format(
					frappe.bold(row.module), frappe.bold(self.name)))
