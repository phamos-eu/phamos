frappe.query_reports["Configurator Funnel"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.add_days(frappe.datetime.get_today(), -29) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
		{ fieldname: "language", label: __("Language"), fieldtype: "Select", options: ["", { value: "de", label: __("German") }, { value: "en", label: __("English") }] },
		{ fieldname: "include_staff", label: __("Include Staff Runs"), fieldtype: "Check", default: 0 },
	],
	formatter(value, row, column, data, default_formatter) {
		// Frappe shows a missing duration as "0s"; nobody finished the stage, so there is no time.
		if (column.fieldname?.endsWith("_time") && value == null) return "";
		const text = default_formatter(value, row, column, data);
		return data?.sent_row ? `<b>${text}</b>` : text;
	},
};
