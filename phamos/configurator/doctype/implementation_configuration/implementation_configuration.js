// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

// Hosting and SLA offer only the Items of the groups set in Configurator Settings (#2245).
frappe.ui.form.on("Implementation Configuration", {
	setup(frm) {
		frm.configurator_groups = {};
		frappe.db
			.get_value("Configurator Settings", null, ["hosting_item_group", "sla_item_group"])
			.then(({ message }) => {
				frm.configurator_groups = message || {};
			});
		frm.set_query("hosting", () => item_query(frm.configurator_groups.hosting_item_group));
		frm.set_query("sla", () => item_query(frm.configurator_groups.sla_item_group));
	},
});

function item_query(group) {
	return group ? { filters: { item_group: ["descendants of (inclusive)", group] } } : {};
}
