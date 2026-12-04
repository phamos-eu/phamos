# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Implementation Configuration Revision (#2269): an immutable snapshot of a configuration.

Made by phamos.configurator.revisions only: on Sent, on Quoted and with "Save revision". Deleted only together with
its configuration.
"""

import frappe
from frappe import _
from frappe.model.document import Document


class ImplementationConfigurationRevision(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(_("Configuration revisions are immutable and cannot be edited."))

	def on_trash(self):
		if frappe.flags.in_configuration_delete:
			return
		frappe.throw(_("Configuration revisions are immutable. They are deleted only with their configuration."))
