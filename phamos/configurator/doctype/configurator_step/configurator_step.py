# Copyright (c) 2027, phamos.eu and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.query_builder import Interval
from frappe.query_builder.functions import Now


class ConfiguratorStep(Document):
	"""A stage one anonymous session left in the configurator (#2543); written by phamos.configurator.steps."""

	@staticmethod
	def clear_old_logs(days=90):
		"""Log Settings calls this every day with the number of days set there."""
		table = frappe.qb.DocType("Configurator Step")
		frappe.db.delete(table, filters=(table.creation < (Now() - Interval(days=days))))
