// Copyright (c) 2027, phamos.eu and contributors
// For license information, please see license.txt

// Data Protection Category (#2536). The personal fields of a doctype are ticked inside the row itself, with no
// window on top. The list of fields comes from the server, so the people who keep the register need no rights
// on the doctypes they describe.

const CATEGORY = "phamos.data_protection.doctype.data_protection_category.data_protection_category";
const FIELD_OPTIONS = `${CATEGORY}.get_field_options`;

frappe.ui.form.on("Data Protection Category", {
	setup(frm) {
		// A child table is reached through the table field of its parent.
		frm.set_query("document_type", "doctypes", () => ({ filters: { istable: 0 } }));
	},

	refresh(frm) {
		// A period that is still open is stored as 0. "0" would read as "keep for no time", so the table says "open".
		frm.fields_dict.doctypes.grid.update_docfield_property(
			"retention_period",
			"formatter",
			(value, df, options, doc) =>
				cint(value)
					? frappe.form.formatters.Int(value, df, options, doc)
					: `<span class="text-muted">${__("open")}</span>`
		);
		show_open_points(frm);
		show_approval(frm);
	},
});

// The data protection officer approves a kind of data, or takes the approval back (#2540). One click; a question
// only when something is still open.
function show_approval(frm) {
	if (frm.is_new() || !frappe.user.has_role("Data Protection Officer")) return;

	const set = (method) => {
		if (frm.is_dirty()) {
			frappe.msgprint(__("Save your changes first."));
			return;
		}
		frappe
			.call({
				method: `${CATEGORY}.${method}`,
				// The server refuses an approval of a version the officer is not looking at.
				args: { kind_of_data: frm.doc.name, modified: frm.doc.modified },
				freeze: true,
			})
			.then(() => frm.reload_doc());
	};

	if (frm.doc.status === "Approved") {
		frm.add_custom_button(__("Take Back the Approval"), () => set("take_back_approval"));
		return;
	}
	const points = open_points(frm);
	frm.add_custom_button(__("Approve"), () => {
		if (!points.length) return set("approve");
		frappe.confirm(
			__("Still open: {0}. Approve it as it is?", [points.map(open_point_label).join(", ")]),
			() => set("approve")
		);
	})
		.removeClass("btn-default")
		.addClass("btn-primary");
}

// What the kind of data still lacks, as one line on top of the form (#2539). The server stores the points as keys.
function open_points(frm) {
	return frm.is_new() ? [] : (frm.doc.open_points || "").split("\n").filter(Boolean);
}

function show_open_points(frm) {
	const points = open_points(frm);
	frm.set_intro("");
	if (points.length) {
		frm.set_intro(__("Still open: {0}", [points.map(open_point_label).join(", ")]), "orange");
	}
}

function open_point_label(point) {
	const [key, detail] = point.split(":");
	if (key === "periods") {
		const [open, all] = (detail || "").split("/");
		return __("the period or what happens at the end for {0} of {1} doctypes", [open, all]);
	}
	return (
		{
			purpose: __("the purpose"),
			legal_basis: __("the legal basis"),
			doctypes: __("the doctypes"),
			systems: __("the systems and receivers"),
		}[key] || key
	);
}

frappe.ui.form.on("Data Protection Category DocType", {
	form_render(frm, cdt, cdn) {
		render_field_picker(frm, cdt, cdn);
	},

	document_type(frm, cdt, cdn) {
		// The fields of the doctype chosen before mean nothing for this one.
		frappe.model.set_value(cdt, cdn, { personal_fields: "", personal_fields_display: "" });
		render_field_picker(frm, cdt, cdn);
	},
});

function render_field_picker(frm, cdt, cdn) {
	const grid_row = frm.fields_dict.doctypes.grid.grid_rows_by_docname[cdn];
	const picker = grid_row && grid_row.grid_form && grid_row.grid_form.fields_dict.fields_picker;
	if (!picker) return; // the row is not open

	const $wrapper = $(picker.wrapper).empty();
	const hint = (text) => $('<p class="text-muted small"></p>').text(text).appendTo($wrapper);
	const document_type = locals[cdt][cdn].document_type;
	if (!document_type) {
		hint(__("Choose a doctype first."));
		return;
	}

	frappe.call({ method: FIELD_OPTIONS, args: { document_type } }).then((r) => {
		const row = locals[cdt] && locals[cdt][cdn];
		// The answer of a doctype that was changed meanwhile, or of a row closed meanwhile, is dropped.
		if (!row || row.document_type !== document_type || !$wrapper.closest("body").length) return;
		$wrapper.empty();

		const options = r.message || [];
		if (!options.length) {
			hint(__("This doctype has no fields that can hold data."));
			return;
		}
		// Readers see what is ticked but can't change it.
		const can_write = frm.perm && frm.perm[0] && frm.perm[0].write;
		if (can_write) hint(__("Tick the fields that say something about a person."));

		// The doctype's own fields first, then one block per child table, in the order of the form.
		const groups = [];
		for (const option of options) {
			let group = groups.find((g) => g.label === option.group);
			if (!group) groups.push((group = { label: option.group, options: [] }));
			group.options.push(option);
		}

		const chosen = new Set((row.personal_fields || "").split("\n").filter(Boolean));
		const label_of = (option) => (option.group ? `${option.group}: ${option.label}` : option.label);
		const controls = [];
		const store = () => {
			const values = new Set(controls.flatMap((control) => control.get_value()));
			const ticked = options.filter((option) => values.has(option.value));
			frappe.model.set_value(cdt, cdn, {
				personal_fields: ticked.map((option) => option.value).join("\n"),
				personal_fields_display: ticked.map(label_of).join(", "),
			});
		};

		groups.forEach((group, index) => {
			controls.push(
				frappe.ui.form.make_control({
					parent: $wrapper,
					df: {
						fieldtype: "MultiCheck",
						fieldname: `fields_picker_${index}`,
						label: group.label ? __("Table: {0}", [frappe.utils.escape_html(group.label)]) : "",
						columns: 3,
						sort_options: false,
						// The control puts labels into the page as HTML.
						options: group.options.map((option) => ({
							label: frappe.utils.escape_html(option.label),
							value: option.value,
							checked: chosen.has(option.value),
						})),
						on_change: store,
					},
					render_input: true,
				})
			);
		});

		if (!can_write) $wrapper.find(":checkbox").prop("disabled", true);

		// A field its doctype no longer has can't be unticked: drop it, so the record can be saved again.
		const known = new Set(options.map((option) => option.value));
		if (can_write && [...chosen].some((name) => !known.has(name))) store();
	});
}
