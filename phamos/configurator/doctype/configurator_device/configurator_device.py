# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

# Fixed options of the set, after the devices (hardware_devices.FIXED); a record of the same name would show twice.
RESERVED = {"other", "none"}


class ConfiguratorDevice(Document):
	"""A device of the "Hardware and devices" set (#2341); read by hardware_devices.device_options."""

	def validate(self):
		if (self.device or "").strip().lower() in RESERVED:
			frappe.throw(_("\"Other\" and \"None\" are always offered after the devices; please choose another name."))
