// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

// Choosing a best-practice path while the steps are empty copies its steps (#2268); the server does the same on save.
frappe.ui.form.on("Implementation Customer Process", {
	implementation_process(frm) {
		if (!frm.doc.implementation_process || (frm.doc.steps || []).length) return;
		frappe.db.get_doc("Implementation Process", frm.doc.implementation_process).then((path) => {
			if ((frm.doc.steps || []).length) return;
			for (const step of path.steps || []) {
				frm.add_child("steps", { implementation_doctype: step.implementation_doctype, note: step.note });
			}
			frm.refresh_field("steps");
			if (!frm.doc.title) frm.set_value("title", path.title);
		});
	},
});
