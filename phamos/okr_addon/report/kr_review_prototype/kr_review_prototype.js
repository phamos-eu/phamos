// PROTOTYPE for phamos/phamos#2360 (option C). Do not merge.

const PACE_COLOURS = {
	Overdue: "red",
	Behind: "orange",
	"On pace": "green",
	Done: "blue",
	"No date": "gray",
};

frappe.query_reports["KR Review Prototype"] = {
	filters: [
		{
			fieldname: "view",
			label: __("View"),
			fieldtype: "Select",
			options: ["Current", "Overdue", "All"],
			default: "Current",
		},
		{
			fieldname: "department",
			label: __("Department"),
			fieldtype: "Link",
			options: "Department",
		},
		{
			fieldname: "responsible_person",
			label: __("Responsible"),
			fieldtype: "Link",
			options: "User",
		},
		{
			fieldname: "okr_type",
			label: __("Level"),
			fieldtype: "Select",
			options: ["", "Company", "Department", "Team", "User"],
		},
		{ fieldname: "okr", label: __("OKR"), fieldtype: "Link", options: "OKR" },
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "pace" && data) {
			return `<span class="indicator-pill ${PACE_COLOURS[data.pace] || "gray"}">${__(
				data.pace
			)}</span>`;
		}
		if (column.fieldname === "days_left" && data && data.days_left < 0) {
			return `<span style="color: var(--red-600)">${value}</span>`;
		}
		return value;
	},
};
