// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

// Map Editors decide an open request here, from their ToDo (#2438).
const ROOM_API = "phamos.api.ophice_space_requests.decide_room_request"

frappe.ui.form.on("Ophice Space Request", {
	refresh(frm) {
		if (frm.doc.status !== "Open" || !frappe.user.has_role("Ophice Map Editor")) return
		frm.add_custom_button(__("Approve"), () =>
			frappe.call(ROOM_API, { name: frm.doc.name, approve: 1 }).then(() => frm.reload_doc())
		)
		frm.add_custom_button(__("Decline"), () =>
			frappe.prompt(
				{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
				({ reason }) =>
					frappe.call(ROOM_API, { name: frm.doc.name, approve: 0, reason }).then(() => frm.reload_doc()),
				__("Decline")
			)
		)
	},
})
