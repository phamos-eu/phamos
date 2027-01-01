// Copyright (c) 2027, phamos.eu and contributors
// For license information, please see license.txt

// The list of scan results (#2538): start the scan, and decide on several doctypes at once.

const SCAN_RESULT = "phamos.data_protection.doctype.data_protection_scan_result.data_protection_scan_result";

frappe.listview_settings["Data Protection Scan Result"] = {
	add_fields: ["status"],
	// The name is a random id that tells nobody anything; the doctype is the title.
	hide_name_column: true,

	get_indicator(doc) {
		const colors = { "Not Assigned": "orange", "In a Processing Activity": "green", "No Personal Data": "gray" };
		return [__(doc.status), colors[doc.status] || "gray", "status,=," + doc.status];
	},

	onload(listview) {
		if (!frappe.model.can_write("Data Protection Scan Result")) return;

		// Nobody creates a result by hand, so the list has no "Add" button and Desk would take a primary action
		// away again. This button stays.
		listview.page.add_inner_button(__("Run the Scan"), () => run_scan(listview), null, "primary");

		if (frappe.model.can_write("Processing Activity")) {
			listview.page.add_action_item(__("Add to a Processing Activity"), () => add_to_processing_activity(listview));
		}
		listview.page.add_action_item(__("No Personal Data"), () => mark_no_personal_data(listview));
	},
};

function checked(listview) {
	return listview.get_checked_items().map((doc) => doc.name);
}

function run_scan(listview) {
	frappe
		.call({
			method: `${SCAN_RESULT}.run_scan`,
			freeze: true,
			freeze_message: __("Reading the doctypes of this site..."),
		})
		.then((r) => {
			const counts = r.message || {};
			frappe.show_alert(
				{
					message: __("Scan done. Doctypes found: {0}. New: {1}. Not assigned: {2}.", [
						counts.found,
						counts.new,
						counts.not_assigned,
					]),
					indicator: "green",
				},
				10
			);
			listview.refresh();
		});
}

function add_to_processing_activity(listview) {
	const results = checked(listview);
	frappe.prompt(
		{
			fieldname: "processing_activity",
			fieldtype: "Link",
			options: "Processing Activity",
			label: __("Processing Activity"),
			reqd: 1,
			only_select: 1, // no second window on top of this one
			description: __(
				"The doctypes are added with the fields the scan found. Set the periods in the processing activity."
			),
		},
		({ processing_activity }) => {
			frappe
				.call({
					method: `${SCAN_RESULT}.add_to_processing_activity`,
					args: { results, processing_activity },
					freeze: true,
				})
				.then((r) => {
					frappe.show_alert({
						message: __("Doctypes added to {0}: {1}.", [processing_activity, (r.message || []).length]),
						indicator: "green",
					});
					listview.clear_checked_items();
					listview.refresh();
				});
		},
		__("Add to a Processing Activity"),
		__("Add")
	);
}

function mark_no_personal_data(listview) {
	const results = checked(listview);
	frappe.prompt(
		{
			fieldname: "reason",
			fieldtype: "Small Text",
			label: __("Reason"),
			reqd: 1,
			description: __("Why these doctypes hold no data about people. The same reason is stored for each."),
		},
		({ reason }) => {
			frappe
				.call({
					method: `${SCAN_RESULT}.mark_no_personal_data`,
					args: { results, reason },
					freeze: true,
				})
				.then((r) => {
					frappe.show_alert({
						message: __("Marked as holding no personal data: {0}.", [r.message || 0]),
						indicator: "green",
					});
					listview.clear_checked_items();
					listview.refresh();
				});
		},
		__("No Personal Data"),
		__("Set the Mark")
	);
}
