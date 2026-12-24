// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

// The linked record's doctype follows the space type (#2436): Team, Department or Implementation.
const OPHICE_SPACE_LINKS = { Team: "Team", Department: "Department", Implementation: "Implementation" };

frappe.ui.form.on("Ophice Space", {
	space_type(frm) {
		const doctype = OPHICE_SPACE_LINKS[frm.doc.space_type] || "";
		if (frm.doc.link_doctype !== doctype) {
			frm.set_value("link_doctype", doctype);
			frm.set_value("link_name", "");
		}
	},
});
