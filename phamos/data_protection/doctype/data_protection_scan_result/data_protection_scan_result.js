// Copyright (c) 2027, phamos.eu and contributors
// For license information, please see license.txt

// Data Protection Scan Result (#2538). What the scan saw is shown as it is. A person decides one of two things:
// add the doctype to a processing activity (one button), or tick "No Personal Data" and give a reason (in the form).

const ADD_TO_PROCESSING_ACTIVITY =
	"phamos.data_protection.doctype.data_protection_scan_result.data_protection_scan_result.add_to_processing_activity";

frappe.ui.form.on("Data Protection Scan Result", {
	refresh(frm) {
		render_processing_activities(frm);
		if (frm.doc.no_personal_data || !frappe.model.can_write("Processing Activity")) return;
		frm.add_custom_button(__("Add to a Processing Activity"), () => add_to_processing_activity(frm));
	},

	no_personal_data(frm) {
		// The reason belongs to the mark.
		if (!frm.doc.no_personal_data) frm.set_value("reason", "");
	},
});

function add_to_processing_activity(frm) {
	frappe.prompt(
		{
			fieldname: "processing_activity",
			fieldtype: "Link",
			options: "Processing Activity",
			label: __("Processing Activity"),
			reqd: 1,
			only_select: 1, // no second window on top of this one
			description: __(
				"The doctype is added with the fields the scan found. Set the period in the processing activity."
			),
		},
		({ processing_activity }) => {
			frappe
				.call({
					method: ADD_TO_PROCESSING_ACTIVITY,
					args: { results: [frm.doc.name], processing_activity },
					freeze: true,
				})
				.then((r) => {
					const added = (r.message || []).length;
					frappe.show_alert({
						message: added
							? __("Added to {0}.", [processing_activity])
							: __("{0} names this doctype already.", [processing_activity]),
						indicator: added ? "green" : "blue",
					});
					frm.reload_doc();
				});
		},
		__("Add to a Processing Activity"),
		__("Add")
	);
}

function render_processing_activities(frm) {
	const $wrapper = $(frm.fields_dict.processing_activities.wrapper).empty();
	const activities = (frm.doc.__onload && frm.doc.__onload.processing_activities) || [];
	if (!activities.length) {
		$('<p class="text-muted"></p>')
			.text(
				frm.doc.status === "In a Processing Activity"
					? __("A processing activity names this doctype, but you may not read it.")
					: __("No processing activity names this doctype yet.")
			)
			.appendTo($wrapper);
		return;
	}
	$("<p></p>").text(__("These processing activities name this doctype:")).appendTo($wrapper);
	const $list = $("<ul></ul>").appendTo($wrapper);
	activities.forEach((activity) => {
		$("<a></a>")
			.attr("href", frappe.utils.get_form_link("Processing Activity", activity))
			.text(activity)
			.appendTo($("<li></li>").appendTo($list));
	});
}
