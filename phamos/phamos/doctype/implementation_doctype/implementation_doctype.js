// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

// Links to (#2267): the doctypes this one links to, read only, each opening its library entry where there is one.
frappe.ui.form.on("Implementation Doctype", {
	refresh(frm) {
		const field = frm.fields_dict.links_to_html
		if (!field) return
		const links = frm.doc.__onload?.links_to || []
		if (!links.length) {
			field.$wrapper.html(`<p class="text-muted small">${__("No links recorded.")}</p>`)
			return
		}
		const items = links.map((link) => {
			const label = frappe.utils.escape_html(link.doctype)
			return link.entry
				? `<a href="/app/implementation-doctype/${encodeURIComponent(link.entry)}">${label}</a>`
				: `<span class="text-muted">${label}</span>`
		})
		field.$wrapper.html(`<p style="line-height: 1.9">${items.join(" · ")}</p>`)
	},
})
