// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

// Modules touched (#2267): the feature's own module first, other modules as partially needed.
// Retired library entries are not offered for new doctype rows.
frappe.ui.form.on("Implementation Feature", {
	setup(frm) {
		frm.set_query("implementation_doctype", "doctypes", () => ({ filters: { retired: 0 } }))
	},
	refresh(frm) {
		const field = frm.fields_dict.modules_touched_html
		if (!field) return
		const groups = frm.doc.__onload?.modules_touched || []
		if (!groups.length) {
			field.$wrapper.html("")
			return
		}
		const esc = frappe.utils.escape_html
		const rows = groups.map((group) => {
			const name = group.module ? esc(group.module) : `<span class="text-muted">${__("No module")}</span>`
			const tag = group.own ? "" : ` <span class="text-muted">(${__("partially")})</span>`
			return `<li><strong>${name}</strong>${tag}: ${group.doctypes.map(esc).join(", ")}</li>`
		})
		field.$wrapper.html(
			`<p class="small text-muted" style="margin-bottom: 4px">${__("Modules touched")}</p><ul style="padding-left: 18px">${rows.join("")}</ul>`
		)
	},
})
