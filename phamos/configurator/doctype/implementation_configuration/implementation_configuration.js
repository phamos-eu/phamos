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
		const hours = frm.fields_dict.planned_hours_per_week;
		if (hours) hours.format_for_input = hours_or_empty;
	},

	// "Save revision" (#2269): a snapshot of the configuration as it is now, e.g. after a clarification call.
	refresh(frm) {
		// the same for users who may only read: there the field shows its formatted value
		frm.set_df_property("planned_hours_per_week", "formatter", hours_or_empty);
		if (frm.is_new()) return;
		show_summary(frm);
		add_followup_buttons(frm);
		if (!frm.perm[0]?.write) return;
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

// A number field can't store "not answered": it holds 0. Shown as empty, so "I don't know" doesn't read as
// "no time at all" (#2542).
function hours_or_empty(value) {
	return cint(value) || "";
}

// Every answer in words, as on the prospect's own summary (#2561). The raw JSON below is for System Managers.
function show_summary(frm) {
	const { name } = frm.doc;
	// the form is reused: without this, the prospect opened before stays visible until the answer, or if it fails
	frm.fields_dict.summary_html.$wrapper.empty();
	frappe
		.call({ method: "phamos.configurator.answers.get_answers", type: "GET", args: { configuration: name } })
		.then(({ message }) => {
			if (!message || frm.doc.name !== name) return;
			frm.fields_dict.summary_html.$wrapper.html(phamos_configurator_answers.body(message));
		});
}

function item_query(group) {
	return group ? { filters: { item_group: ["descendants of (inclusive)", group] } } : {};
}

// The follow-up chain (#1793): pause or resume it, read the digest. Shown once the chain has rows.
function add_followup_buttons(frm) {
	frappe.db.count("Configurator Follow-up", { filters: { configuration: frm.doc.name } }).then((count) => {
		if (!count) return;
		const group = __("Follow-up questions");
		frm.add_custom_button(
			__("Digest"),
			() =>
				frappe.xcall("phamos.configurator.api.get_digest", { configuration: frm.doc.name }).then((html) => {
					const dialog = new frappe.ui.Dialog({ title: __("Follow-up digest"), size: "large" });
					dialog.$body.html(`<div class="followup-digest">${html}</div>`);
					dialog.show();
				}),
			group
		);
		if (!frm.perm[0]?.write) return;
		const paused = !!frm.doc.followups_paused;
		frm.add_custom_button(
			paused ? __("Resume chain") : __("Pause chain"),
			() =>
				frappe
					.xcall("phamos.configurator.api.set_chain_paused", {
						configuration: frm.doc.name,
						paused: paused ? 0 : 1,
					})
					.then(() => frm.reload_doc()),
			group
		);
	});
}
