frappe.query_reports["Estimates by Module"] = {
	filters: [
		{ fieldname: "part", label: __("Part of the Work"), fieldtype: "Data" },
		{ fieldname: "target_level", label: __("Target Level"), fieldtype: "Int" },
		{
			fieldname: "size_class",
			label: __("Users of the System"),
			fieldtype: "Select",
			options: ["", ...["up to 10", "11 to 50", "over 50"].map((value) => ({ value, label: __(value) }))],
		},
		{
			fieldname: "kind",
			label: __("Kind of Project"),
			fieldtype: "Select",
			options: ["", ...["Past Project", "New Project"].map((value) => ({ value, label: __(value) }))],
		},
	],
	formatter(value, row, column, data, default_formatter) {
		// nothing to show is not 0
		if (value == null) return "";
		const text = default_formatter(value, row, column, data);
		return ["hours_from", "hours_to"].includes(column.fieldname) ? `<b>${text}</b>` : text;
	},
};
