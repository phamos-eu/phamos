"""Seed the devices of the question set "Hardware and devices" in Configurator Device (phamos/phamos#2341).

The eight devices the set had in code (#2326), with the same names, so stored answers keep matching. Inserts only
what is missing and never overwrites: Sales maintains the list in the Desk.
"""

import frappe

# device -> German label, in the order the set showed them
DEVICES = {
	"Handheld scanners": "Handscanner",
	"Label printers": "Etikettendrucker",
	"RFID terminals": "RFID-Terminals",
	"Tablets on the shop floor": "Tablets in der Produktion oder im Lager",
	"Scales": "Waagen",
	"Cameras": "Kameras",
	"Machines": "Maschinen",
	"Time clocks": "Zeiterfassungsterminals",
}


def execute():
	for position, (device, label_de) in enumerate(DEVICES.items(), start=1):
		if frappe.db.exists("Configurator Device", device):
			continue
		frappe.get_doc({"doctype": "Configurator Device", "device": device, "label_de": label_de, "active": 1,
			"sort_order": position * 10}).insert(ignore_permissions=True)
