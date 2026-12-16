# Copyright (c) 2026, phamos.eu and contributors
# For license information, please see license.txt

"""Question set "Hardware and devices" (#2326): the devices that must work with ERPNext, now or later.

Devices drive effort (drivers, label layouts, shop-floor screens, machine data) and are rarely named unasked. Offered
only when step 1 lists a module where devices are common: stock, production, time clocks, quality checks (PM,
2026-12-10). Two independent lists over the same devices, "from day one" and "later", instead of a second list limited
to the first one's answers, which the engine can't do; a device ticked in both counts as a must. The other questions
show to everyone, since show_if can't say "Machines in either list". "Other" opens a short text under its own
list, for devices we don't list yet (PM, 2026-12-10). One part; the engine adds the closing AI question.

The devices themselves are records of Configurator Device, maintained by Sales in the Desk (#2341): the option source
"devices" reads them. "Other" and "None" stay here, after the devices, because the "Other" texts depend on them.
"""

import frappe
from frappe import _lt

from phamos.configurator.followups import CONTEXT, register, register_options

KEY = "hardware_devices"
MODULES = {"Inventory", "Manufacturing", "HR & Payroll", "Quality Management"}

DEVICE = "Configurator Device"
# After the devices in both lists; fixed, since the "Other" texts show on the value "Other".
FIXED = [
	("Other", _lt("Other", context=CONTEXT)),
	("None", _lt("None", context=CONTEXT)),
]


def device_options(row, all_options):
	"""Configurator Device records as options, by sort order then name: active ones for a page, all for saving and
	the digest. The German label on a German page, else the device's name."""
	filters = None if all_options else {"active": 1}
	german = (frappe.local.lang or "").split("-")[0].lower() == "de"
	return [(device.name, (german and device.label_de) or device.name)
		for device in frappe.get_all(DEVICE, filters=filters, fields=["name", "label_de"],
			order_by="sort_order asc, name asc")]


register_options("devices", device_options)


def offered(configuration):
	return any(row.module in MODULES for row in configuration.modules)


DEFINITION = {
	"key": KEY,
	"version": 1,
	"title": _lt("Hardware and devices"),
	"summary": _lt("The devices that should work with ERPNext, from day one or later."),
	"intro": _lt("Scanners, printers, terminals or machines often decide how smooth daily work is. Which of them should work with ERPNext?"),
	"offered": offered,
	"questions": [
		{"key": "day_one", "type": "multi", "required": True,
			"label": _lt("Which devices must work from day one?"), "options_from": "devices", "options": FIXED},
		{"key": "day_one_other", "type": "text", "max_length": 140, "show_if": {"day_one": "Other"},
			"label": _lt("Which other devices?")},
		{"key": "later", "type": "multi",
			"label": _lt("Which would you like to add later?"), "options_from": "devices", "options": FIXED},
		{"key": "later_other", "type": "text", "max_length": 140, "show_if": {"later": "Other"},
			"label": _lt("Which other devices?")},
		{"key": "ownership", "type": "single",
			"label": _lt("Do you already have these devices, or will you buy new ones?"),
			"options": [("Already have", _lt("Already have")), ("Buy new", _lt("Buy new")),
				("Both", _lt("Both", context=CONTEXT)), ("Not decided yet", _lt("Not decided yet"))]},
		{"key": "machine_data", "type": "text", "max_length": 500,
			"label": _lt("If machines or other systems should send or receive data: which ones?")},
		{"key": "notes", "type": "text", "max_length": 500,
			"label": _lt("Anything else we should know about devices or the shop floor?")},
	],
}

register(DEFINITION)
