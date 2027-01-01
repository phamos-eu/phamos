// Copyright (c) 2027, phamos.eu and contributors
// For license information, please see license.txt

// Data Protection System (#2537). Processing activities name their systems; the form of a system lists them back, so
// one look answers which personal data is reachable there.

const PROCESSING_ACTIVITIES =
	"phamos.data_protection.doctype.data_protection_system.data_protection_system.get_processing_activities";

// The marks of a processing activity, in the order they are shown.
const MARKS = [
	["special_categories", "Special Categories", "red"],
	["files_from_outside", "Takes Files from Outside", "orange"],
	["processed_for_customer", "Processed for a Customer", "blue"],
];

frappe.ui.form.on("Data Protection System", {
	refresh(frm) {
		// Contracts have their own roles. Without them the search of the field only answers "not permitted",
		// so the field is shown but can't be changed. Empty, Desk then leaves it out.
		const sees_contracts = frappe.model.can_read("Contract") || frappe.model.can_select("Contract");
		frm.set_df_property("contract", "read_only", sees_contracts ? 0 : 1);

		render_processing_activities(frm);
	},
});

function render_processing_activities(frm) {
	const $wrapper = $(frm.fields_dict.processing_activities.wrapper).empty();
	const hint = (text) => $('<p class="text-muted small"></p>').text(text).appendTo($wrapper);
	if (frm.is_new()) {
		hint(__("Processing activities name their systems. Once this one is saved, they are listed here."));
		return;
	}

	const system = frm.doc.name;
	frappe.call({ method: PROCESSING_ACTIVITIES, args: { system } }).then((r) => {
		// The answer for a record that was left meanwhile is dropped.
		if (frm.doc.name !== system) return;
		$wrapper.empty();

		const activities = r.message || [];
		if (!activities.length) {
			hint(
				__(
					"No processing activity names this system yet. Open a processing activity and add it under Systems and Receivers."
				)
			);
			return;
		}
		const special = activities.filter((activity) => activity.special_categories).length;
		hint(__("Processing activities: {0}. With special categories: {1}.", [activities.length, special]));

		// Everything is put in as text, never as HTML: the names are typed by people.
		const $table = $('<table class="table table-bordered"></table>').appendTo($wrapper);
		const $head = $("<tr></tr>").appendTo($("<thead></thead>").appendTo($table));
		for (const label of [__("Processing Activity"), __("What It Gets"), __("Doctypes")]) {
			$("<th></th>").text(label).appendTo($head);
		}
		const $body = $("<tbody></tbody>").appendTo($table);
		for (const activity of activities) {
			const $row = $("<tr></tr>").appendTo($body);
			const $name = $("<td></td>").appendTo($row);
			$("<a></a>")
				.attr("href", frappe.utils.get_form_link("Processing Activity", activity.name))
				.text(activity.name)
				.appendTo($name);
			const marks = MARKS.filter(([fieldname]) => activity[fieldname]);
			if (marks.length) {
				const $marks = $('<div class="mt-1"></div>').appendTo($name);
				for (const [, label, colour] of marks) {
					$('<span class="indicator-pill no-indicator-dot mr-1"></span>')
						.addClass(colour)
						.text(__(label))
						.appendTo($marks);
				}
			}
			$("<td></td>").text(activity.what_it_gets || "").appendTo($row);
			$("<td></td>")
				.text(activity.doctypes.map((name) => __(name)).join(", "))
				.appendTo($row);
		}
	});
}
