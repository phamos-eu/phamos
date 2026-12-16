// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

frappe.ui.form.on("Phriend Page Guide", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Generate again"), () => {
			const go = () =>
				frappe
					.call({
						method: "phamos.phriend.page_guide.generate_page_guide",
						args: { name: frm.doc.name },
						freeze: true,
						freeze_message: __("Reading the page's code..."),
					})
					.then(() => frm.reload_doc());
			if (frm.doc.reviewed) frappe.confirm(__("This replaces the checked text. Go on?"), go);
			else go();
		});
	},
});
