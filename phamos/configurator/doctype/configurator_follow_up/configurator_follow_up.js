// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

// Sales' actions on one follow-up row (#1793). The server decides which fit the status and checks write
// permission on the configuration; the buttons only offer what it lists.
const FOLLOWUP_ACTIONS = {
	send_now: { label: () => __("Send now"), confirm: () => __("Send these questions to the prospect now?") },
	skip: { label: () => __("Skip"), confirm: () => __("Skip this set? The chain moves on without a mail.") },
	resend: { label: () => __("Resend"), confirm: () => __("Send the invite again? It counts as the reminder.") },
	ask_again: { label: () => __("Ask again"), confirm: () => __("Send the same questions again as a new follow-up?") },
	pick_reference: { label: () => __("Pick reference") },
};

frappe.ui.form.on("Configurator Follow-up", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.set_intro(frm.doc.status === "Completed" ? __("Answers of the prospect; they can't be changed.") : "");
		frappe
			.xcall("phamos.configurator.api.followup_actions", { name: frm.doc.name })
			.then((actions) => {
				(actions || []).forEach((action) => {
					const spec = FOLLOWUP_ACTIONS[action];
					if (!spec) return;
					frm.add_custom_button(spec.label(), () =>
						action === "pick_reference" ? pick_reference(frm) : confirm_and_run(frm, action, spec)
					);
				});
			});
		if (frm.doc.status === "Completed") {
			frm.add_custom_button(__("Show answers"), () => show_answers(frm.doc.name));
		}
	},
});

function confirm_and_run(frm, action, spec) {
	frappe.confirm(spec.confirm(), () => run(frm, action));
}

function run(frm, action, reference) {
	frappe
		.xcall("phamos.configurator.api.followup_action", { name: frm.doc.name, action, reference })
		.then((result) => {
			frappe.show_alert({ message: result.message, indicator: "green" });
			if (result.name !== frm.doc.name) frappe.set_route("Form", "Configurator Follow-up", result.name);
			else frm.reload_doc();
		});
}

function pick_reference(frm) {
	frappe.prompt(
		[
			{
				fieldname: "reference",
				fieldtype: "Link",
				options: "Implementation Web Profile",
				label: __("Customer reference"),
				reqd: 1,
				get_query: () => ({ filters: { published: 1, implementation_status: ["!=", "Cancelled"] } }),
			},
		],
		({ reference }) => run(frm, "pick_reference", reference),
		__("Pick reference"),
		__("Set and send")
	);
}

function show_answers(name) {
	frappe.xcall("phamos.configurator.api.get_digest", { followup: name }).then((html) => {
		const dialog = new frappe.ui.Dialog({ title: __("Answers"), size: "large" });
		dialog.$body.html(`<div class="followup-digest">${html}</div>`);
		dialog.show();
	});
}
