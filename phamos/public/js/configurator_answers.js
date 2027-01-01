// What the prospect answered in the configurator, on the Lead and the Opportunity (#2561): a line with the
// essentials and the button "View answers". A record without a configuration looks as before.
(() => {
	const esc = (text) => frappe.utils.escape_html(String(text ?? ""));
	const form_link = (doctype, name, label) =>
		`<a href="${frappe.utils.get_form_link(doctype, name)}">${esc(label || name)}</a>`;

	function load(frm) {
		if (frm.is_new()) return;
		const name = frm.doc.name;
		const request = (frm._configurator_answers_request = (frm._configurator_answers_request || 0) + 1);
		frappe
			.call({
				method: "phamos.configurator.answers.get_for_record",
				type: "GET",
				args: { doctype: frm.doctype, name },
			})
			.then(({ message: info }) => {
				// another record, or a later refresh that draws the line itself
				if (!info || frm.doc.name !== name || request !== frm._configurator_answers_request) return;
				const parts = info.essentials.map((row) => `<strong>${esc(row.label)}:</strong> ${esc(row.value)}`);
				frm.layout.show_message(
					`<div><strong>${__("Request from the configurator")}</strong> · ${parts.join(" · ")}</div>`,
					"blue",
					true
				);
				frm.add_custom_button(__("View answers"), () => show(info));
			});
	}

	function show({ configuration, others }) {
		frappe
			.call({ method: "phamos.configurator.answers.get_answers", type: "GET", args: { configuration } })
			.then(({ message }) => {
				if (!message) return;
				const dialog = new frappe.ui.Dialog({
					title: __("Answers from the configurator"),
					size: "large",
					primary_action_label: __("Open configuration"),
					primary_action() {
						dialog.hide();
						frappe.set_route("Form", "Implementation Configuration", configuration);
					},
				});
				const more = others.length
					? `<p class="text-muted">${__("Other configurations")}: ${others
							.map((name) => form_link("Implementation Configuration", name))
							.join(", ")}</p>`
					: "";
				dialog.$body.html(more + phamos_configurator_answers.body(message));
				dialog.$body.on("click", "a", () => dialog.hide());
				dialog.show();
			});
	}

	function changed_note(revision) {
		if (!revision) return "";
		const url = ["/app/print", "Implementation Configuration Revision", revision].map(encodeURI).join("/");
		return `<p class="text-muted">${__("Changed since it was sent.")} <a href="${url}">${__("What was sent")}</a></p>`;
	}

	// Form scripts run once per form they belong to; one registration serves both doctypes.
	if (window.phamos_configurator_answers) return;
	window.phamos_configurator_answers = {
		// the whole summary as HTML; `html` comes from the server's template, which escapes every value
		body: ({ html, changed_since }) => changed_note(changed_since) + html,
	};
	for (const doctype of ["Lead", "Opportunity"]) frappe.ui.form.on(doctype, { refresh: load });
})();
