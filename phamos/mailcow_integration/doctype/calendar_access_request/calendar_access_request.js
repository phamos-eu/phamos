// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

// Requests are decided in My Calendar, where the owner also sees who else has access (#2480).
frappe.ui.form.on("Calendar Access Request", {
	refresh(frm) {
		if (frm.doc.status !== "Requested" || frm.doc.requested_by === frappe.session.user) return
		frm.add_custom_button(__("Decide in My Calendar"), () => {
			window.location.href = "/personal-cockpit/calendar?sharing=1"
		})
	},
})
