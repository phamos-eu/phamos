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

	// "Save revision" (#2269): a snapshot of the configuration as it is now, e.g. after a clarification call.
	refresh(frm) {
		if (frm.is_new() || !frm.perm[0]?.write) return;
		frm.add_custom_button(__("Save revision"), () => {
			if (frm.is_dirty()) {
				frappe.msgprint(__("Please save the configuration first."));
				return;
			}
			frappe.prompt(
				[{ fieldname: "note", fieldtype: "Small Text", label: __("Note"), description: __("Optional: why this state is worth keeping.") }],
				({ note }) =>
					frappe
						.call({
							method: "phamos.configurator.revisions.save_revision",
							type: "POST",
							args: { configuration: frm.doc.name, note },
						})
						.then(({ message }) => {
							frappe.show_alert({ message: message.message, indicator: message.revision ? "green" : "blue" });
							frm.reload_doc();
						}),
				__("Save revision"),
				__("Save revision")
			);
		});
	},
});

function item_query(group) {
	return group ? { filters: { item_group: ["descendants of (inclusive)", group] } } : {};
}
