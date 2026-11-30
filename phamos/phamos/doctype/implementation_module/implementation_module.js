// Copyright (c) 2025, phamos.eu and contributors
// For license information, please see license.txt

// Fetch doctypes and the module's doctypes in the library (#2267).
frappe.ui.form.on("Implementation Module", {
	refresh(frm) {
		if (!frm.is_new() && frm.doc.repository_url && frm.perm[0]?.write) {
			frm.add_custom_button(__("Fetch doctypes"), () =>
				frappe
					.xcall("phamos.implementation.doctype_fetch.fetch_doctypes", { module: frm.doc.name })
					.then((message) => frappe.show_alert({ message, indicator: "blue" }, 8))
			)
		}
		render_library(frm)
	},
})

function render_library(frm) {
	const field = frm.fields_dict.library_html
	if (!field) return
	const entries = frm.doc.__onload?.library || []
	if (!entries.length) {
		field.$wrapper.html(`<p class="text-muted small">${__("No doctypes in the library yet.")}</p>`)
		return
	}
	const link = (entry) =>
		`<a href="/app/implementation-doctype/${encodeURIComponent(entry.name)}">${frappe.utils.escape_html(entry.doctype_name)}</a>`
	const active = entries.filter((e) => !e.retired)
	const retired = entries.filter((e) => e.retired)
	let html = `<p class="small text-muted">${__("{0} doctypes", [active.length])}</p>`
	html += `<p style="line-height: 1.9">${active.map(link).join(" · ")}</p>`
	if (retired.length) {
		html += `<p class="small text-muted">${__("Retired: no longer in the app")}</p>`
		html += `<p class="text-muted" style="line-height: 1.9">${retired.map(link).join(" · ")}</p>`
	}
	field.$wrapper.html(html)
}
