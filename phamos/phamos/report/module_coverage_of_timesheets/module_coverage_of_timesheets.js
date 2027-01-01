// Copyright (c) 2027, phamos.eu and contributors
// For license information, please see license.txt

frappe.query_reports["Module Coverage of Timesheets"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date" },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
		{ fieldname: "implementation", label: __("Implementation"), fieldtype: "Link", options: "Implementation" },
	],
	formatter(value, row, column, data, default_formatter) {
		// "Without Implementation" and "Total" are labels, not links
		if (data?.is_label && column.fieldname === "implementation") value = frappe.utils.escape_html(value);
		else value = default_formatter(value, row, column, data);
		return data?.bold ? `<b>${value}</b>` : value;
	},
};
