// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

// One colour per status (#1793): waiting on the prospect blue, answered green, held orange, closed grey/red.
const FOLLOWUP_INDICATORS = {
	Planned: "gray",
	Sent: "blue",
	Opened: "blue",
	Started: "cyan",
	Completed: "green",
	Paused: "orange",
	Skipped: "gray",
	Expired: "red",
	"Opted out": "red",
};

frappe.listview_settings["Configurator Follow-up"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		return [__(doc.status), FOLLOWUP_INDICATORS[doc.status] || "gray", `status,=,${doc.status}`];
	},
};
