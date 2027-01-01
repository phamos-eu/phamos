// Copyright (c) 2027, phamos.eu and contributors
// For license information, please see license.txt

// Processing Activity, the list (#2539, #2540). It shows whether a processing activity is approved and how many of
// its points are still open, offers the suggestions of the installed apps as long as this site lacks some of
// them, and opens the record of processing.

const SUGGESTIONS = "phamos.data_protection.suggestions";

frappe.listview_settings["Processing Activity"] = {
	// Fetched for the indicator, which says both things at a glance: approved or not, and how much is open.
	add_fields: ["open_count", "status"],

	get_indicator(doc) {
		const count = cint(doc.open_count);
		if (doc.status === "Approved") {
			return count
				? [__("Approved, {0} open", [count]), "yellow", "status,=,Approved"]
				: [__("Approved"), "green", "status,=,Approved"];
		}
		return count
			? [__("To Check, {0} open", [count]), "orange", "status,=,To Check"]
			: [__("To Check"), "blue", "status,=,To Check"];
	},

	onload(listview) {
		listview.page.add_inner_button(__("Record of Processing (PDF)"), () =>
			window.open("/api/method/phamos.data_protection.record.download")
		);

		// The server answers with nothing for people who may not create processing activities.
		frappe.call({ method: `${SUGGESTIONS}.preview` }).then((r) => {
			const names = r.message || {};
			const activities = names.processing_activities || [];
			const systems = names.systems || [];
			if (!activities.length && !systems.length) return;
			const $button = listview.page.add_inner_button(__("Add Suggestions"), () =>
				add_suggestions(listview, activities, systems, $button)
			);
		});
	},
};

function add_suggestions(listview, activities, systems, $button) {
	const list = (title, names) =>
		names.length
			? `<p><b>${title}</b><br>${names.map((name) => frappe.utils.escape_html(name)).join("<br>")}</p>`
			: "";
	const question =
		`<p>${__("These are added as drafts. What already exists under the same name stays as it is.")}</p>` +
		list(__("Processing Activities"), activities) +
		list(__("Systems and Receivers"), systems) +
		`<p>${__("Legal bases and periods stay empty. They are for you to decide, and each draft shows them as open.")}</p>`;

	frappe.confirm(question, () => {
		frappe.call({ method: `${SUGGESTIONS}.add`, freeze: true }).then((r) => {
			const added = r.message || {};
			const lines = [
				__("Added: {0} processing activities and {1} systems.", [
					(added.processing_activities || []).length,
					(added.systems || []).length,
				]),
			];
			Object.entries(added.left_out || {}).forEach(([activity, doctypes]) => {
				lines.push(
					__("{0}: left out, because this site does not have them: {1}", [
						frappe.utils.escape_html(activity),
						doctypes.map((name) => frappe.utils.escape_html(name)).join(", "),
					])
				);
			});
			frappe.msgprint({ title: __("Suggestions"), message: lines.join("<br>"), indicator: "green" });
			$button && $button.remove();
			listview.refresh();
		});
	});
}
