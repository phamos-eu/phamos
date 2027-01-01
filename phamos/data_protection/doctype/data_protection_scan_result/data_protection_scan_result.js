// Copyright (c) 2027, phamos.eu and contributors
// For license information, please see license.txt

// Data Protection Scan Result (#2538). What the scan saw is shown as it is. A person decides one of two things:
// add the doctype to a kind of data (one button), or tick "No Personal Data" and give a reason (in the form).

const ADD_TO_KIND_OF_DATA =
	"phamos.data_protection.doctype.data_protection_scan_result.data_protection_scan_result.add_to_kind_of_data";

frappe.ui.form.on("Data Protection Scan Result", {
	refresh(frm) {
		render_kinds_of_data(frm);
		if (frm.doc.no_personal_data || !frappe.model.can_write("Data Protection Category")) return;
		frm.add_custom_button(__("Add to a Kind of Data"), () => add_to_kind_of_data(frm));
	},

	no_personal_data(frm) {
		// The reason belongs to the mark.
		if (!frm.doc.no_personal_data) frm.set_value("reason", "");
	},
});

function add_to_kind_of_data(frm) {
	frappe.prompt(
		{
			fieldname: "kind_of_data",
			fieldtype: "Link",
			options: "Data Protection Category",
			label: __("Kind of Data"),
			reqd: 1,
			only_select: 1, // no second window on top of this one
			description: __(
				"The doctype is added with the fields the scan found. Set the period in the kind of data."
			),
		},
		({ kind_of_data }) => {
			frappe
				.call({
					method: ADD_TO_KIND_OF_DATA,
					args: { results: [frm.doc.name], kind_of_data },
					freeze: true,
				})
				.then((r) => {
					const added = (r.message || []).length;
					frappe.show_alert({
						message: added
							? __("Added to {0}.", [kind_of_data])
							: __("{0} names this doctype already.", [kind_of_data]),
						indicator: added ? "green" : "blue",
					});
					frm.reload_doc();
				});
		},
		__("Add to a Kind of Data"),
		__("Add")
	);
}

function render_kinds_of_data(frm) {
	const $wrapper = $(frm.fields_dict.kinds_of_data.wrapper).empty();
	const kinds = (frm.doc.__onload && frm.doc.__onload.kinds_of_data) || [];
	if (!kinds.length) {
		$('<p class="text-muted"></p>')
			.text(
				frm.doc.status === "In a Kind of Data"
					? __("A kind of data names this doctype, but you may not read it.")
					: __("No kind of data names this doctype yet.")
			)
			.appendTo($wrapper);
		return;
	}
	$("<p></p>").text(__("These kinds of data name this doctype:")).appendTo($wrapper);
	const $list = $("<ul></ul>").appendTo($wrapper);
	kinds.forEach((kind) => {
		$("<a></a>")
			.attr("href", frappe.utils.get_form_link("Data Protection Category", kind))
			.text(kind)
			.appendTo($("<li></li>").appendTo($list));
	});
}
