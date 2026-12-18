// OKR pop-ups for every Desk page. Load it with frappe.require("okr_dialogs.bundle.js").

frappe.provide("phamos.okr");

// Create Child OKR (#2390): asks for the Parent KR, then opens the new OKR.
// The OKR form fills the title from the Parent KR (set_title_from_parent_kr in okr.js).
phamos.okr.create_child_okr = async function (okr) {
	const { message } = await frappe.call({
		method: "phamos.okr_addon.doctype.okr.okr.get_child_okr_options",
		type: "GET",
		args: { okr },
	});
	if (message.problem) {
		frappe.msgprint({
			title: __("Parent OKR"),
			message: message.problem,
			indicator: "orange",
		});
		return;
	}
	if (!message.parent_krs.length) {
		open_child_okr(okr);
		return;
	}
	show_parent_kr_dialog(okr, message.parent_krs);
};

function show_parent_kr_dialog(okr, parent_krs) {
	const dialog = new frappe.ui.Dialog({
		title: __("Create Child OKR"),
		fields: [
			{
				fieldname: "parent_kr",
				fieldtype: "Select",
				label: __("Parent KR"),
				// Select writes its labels as HTML
				options: [
					...parent_krs.map(({ value, label }) => ({
						value,
						label: frappe.utils.escape_html(label),
					})),
					{ value: "", label: __("No Parent KR") },
				],
				default: parent_krs[0].value,
			},
		],
		primary_action_label: __("Create"),
		primary_action({ parent_kr }) {
			dialog.hide();
			open_child_okr(okr, parent_kr);
		},
	});
	dialog.show();
}

// Not frappe.new_doc: it checks each link of the new document, and that clears a Parent KR such as
// "Company KR||1" (row 2 of the parent). A copied document skips the same check (frm.copy_doc).
async function open_child_okr(okr, parent_kr) {
	await frappe.model.with_doctype("OKR");
	const doc = frappe.model.get_new_doc("OKR", null, null, true);
	Object.assign(doc, { parent_okr: okr, parent_kra: parent_kr || "", __run_link_triggers: 0 });
	frappe.set_route("Form", "OKR", doc.name);
}
