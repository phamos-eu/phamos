# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Ophice settings (phamos/phamos#2436): the default size of each type of space."""

import frappe
from frappe import _
from frappe.model.document import Document

SIZE_FIELDS = [f"{kind}_{side}" for kind in ("personal", "implementation", "team", "department") for side in ("width", "height")]


class OphiceSettings(Document):
	def validate(self):
		for field in SIZE_FIELDS:
			if frappe.utils.cint(self.get(field)) < 1:
				frappe.throw(_("{0} must be at least one tile.").format(_(self.meta.get_label(field))))
