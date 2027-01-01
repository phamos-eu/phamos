// Copyright (c) 2027, phamos.eu and contributors
// For license information, please see license.txt

// Data Protection Overview (#2540). What is still open stands out; the record of processing is one click away.

frappe.query_reports["Data Protection Overview"] = {
	filters: [],

	formatter(value, row, column, data, default_formatter) {
		const html = default_formatter(value, row, column, data);
		if (!data) return html;
		if (column.fieldname === "processing_activity" && value) {
			// The name as it is: see the note at the column.
			const route = `/app/processing-activity/${encodeURIComponent(value)}`;
			return `<a href="${route}">${frappe.utils.escape_html(value)}</a>`;
		}
		if ((data.open_fields || []).includes(column.fieldname)) {
			return `<span class="indicator-pill orange">${html}</span>`;
		}
		if (column.fieldname === "status") {
			return `<span class="indicator-pill ${data.approved ? "green" : "orange"}">${html}</span>`;
		}
		return html;
	},

	onload(report) {
		report.page.add_inner_button(__("Record of Processing (PDF)"), () =>
			window.open("/api/method/phamos.data_protection.record.download")
		);
	},
};
