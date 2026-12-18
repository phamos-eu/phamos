// Copyright (c) 2025, Phamos and contributors
// For license information, please see license.txt

frappe.ui.form.on("OKR", {
	setup: function (frm) {
		// Parent OKR: only OKRs due today or later, of the same or a higher level (#2309)
		frm.set_query("parent_okr", function () {
			const filters = {};
			if (!frm.is_new()) filters.okr = frm.doc.name;
			if (frm.doc.okr_type) filters.okr_type = frm.doc.okr_type;
			return {
				query: "phamos.okr_addon.doctype.okr.okr.parent_okr_query",
				filters: filters,
			};
		});
	},

	onload: function(frm) {
		set_okr_type_options(frm);

		// Create Child OKR opens a new OKR with Parent OKR set (#2309)
		if (frm.is_new()) set_target_date_from_parent(frm);
	},

	parent_okr: function(frm) {
		if (!frm.doc.parent_okr) {
			frm.set_value("parent_kra", "");
		}
		setTimeout(function() { render_parent_kr_dropdown(frm); }, 200);
		set_target_date_from_parent(frm);
		set_okr_type_options(frm, true);
	},

	parent_kra(frm) {
		set_target_date_from_parent(frm);
		set_title_from_parent_kr(frm);
	},

	// OKR Type holds a DocType name: for the one behind Responsible Person, the OKR belongs to that person (#2390)
	specific_okr_type(frm) {
		const person_type = frappe.meta.get_docfield("OKR", "responsible_person").options;
		if (frm.doc.specific_okr_type && frm.doc.okr_type === person_type) {
			frm.set_value("responsible_person", frm.doc.specific_okr_type);
		}
	},

	refresh(frm) {
		render_okr_progress(frm);

		// Add market-standard features
		addMarketStandardFeatures(frm);

		open_requested_kr_row(frm);

		setTimeout(function() { render_parent_kr_dropdown(frm); }, 250);

		// Refresh measurables field to ensure percent_complete is visible
		if (!frm.is_new() && frm.doc.name) {
			frm.refresh_field('measurables');
		}

		// Add child KRA progress to measurable rows (in child table)
		if (!frm.is_new() && frm.doc.name) {
			setTimeout(() => addChildKRAProgressToMeasurables(frm), 500);
		}

		// Listen for when measurable rows are opened/edited
		setTimeout(() => {
			if (frm.fields_dict.measurables && frm.fields_dict.measurables.grid) {
				const grid = frm.fields_dict.measurables.grid;

				// Listen for when rows are toggled open
				grid.wrapper.on('click', '.grid-row', function() {
					if (!frm.is_new() && frm.doc.name) {
						setTimeout(() => addChildKRAProgressToMeasurables(frm), 400);
					}
				});

				// Also refresh when grid refreshes
				const originalRefresh = grid.refresh;
				grid.refresh = function() {
					const result = originalRefresh.apply(this, arguments);
					if (!frm.is_new() && frm.doc.name) {
						setTimeout(() => addChildKRAProgressToMeasurables(frm), 400);
					}
					return result;
				};
			}
		}, 300);

		// Create Child OKR button (only when saved, so this OKR can be set as parent)
		if (!frm.is_new() && frm.doc.name) {
			frm.add_custom_button(
				__("Create Child OKR"),
				() =>
					frappe.require("okr_dialogs.bundle.js", () =>
						phamos.okr.create_child_okr(frm.doc.name)
					),
				__("Create")
			);
			// Dark Create menu, as on Sales Order (#2309)
			frm.page.set_inner_btn_group_as_primary(__("Create"));
			// The responsible person may post a status update with read access only (#2365)
			if (frm.has_perm("write") || frm.doc.responsible_person === frappe.session.user) {
				frm.add_custom_button(__("Status Update"), () => open_status_update_dialog(frm));
			}
		}
	},

	okr_type(frm) {
		set_key_results(frm, frm.doc.measurables || []);
	},

	// Rows without a Target Date take the OKR's; dates the user set stay (#2309)
	target_date(frm) {
		(frm.doc.measurables || []).forEach((row) => {
			if (!row.time_bound) row.time_bound = frm.doc.target_date;
		});
		frm.refresh_field("measurables");
	},

	// An empty Baseline counts as 0, so the mandatory check passes (#2309)
	validate(frm) {
		(frm.doc.measurables || []).forEach((row) => {
			if (row.baseline_value == null) row.baseline_value = 0;
		});
	},
});

// OKR Type lists the types of OKR Setting; under a Parent OKR only those of its level or lower (#2366).
// clear_higher: a chosen type that is no longer listed is cleared (after a change of Parent OKR).
function set_okr_type_options(frm, clear_higher) {
	frappe.call({
		method: "phamos.okr_addon.doctype.okr.okr.get_okr_type_options",
		type: "GET",
		args: { parent_okr: frm.doc.parent_okr || null },
		callback: function (r) {
			const options = r.message || [];
			frm.set_df_property("okr_type", "options", options.join("\n"));
			if (clear_higher && frm.doc.okr_type && !options.includes(frm.doc.okr_type)) {
				frm.set_value("okr_type", "");
			}
		},
	});
}

// Key result rows link to the KR of the OKR's type, such as "Company KR" (#2309).
// Same name rule as ensure_type_kr in okr.py, which makes the KR and sets the rows again on save.
function set_key_results(frm, rows) {
	if (!frm.doc.okr_type) return;
	const kr = `${frm.doc.okr_type} KR`;
	rows.forEach((row) => {
		row.metric_name = kr;
	});
	frm.refresh_field("measurables");
}

// A child OKR is due with its parent: the Parent KR row's Target Date, else the Parent OKR's (#2309).
// A new OKR follows every parent change; a saved OKR only gets a date when it has none.
function set_target_date_from_parent(frm) {
	if (!frm.doc.parent_okr) return;
	if (!frm.is_new() && frm.doc.target_date) return;
	frappe
		.call({
			method: "phamos.okr_addon.doctype.okr.okr.get_parent_target_date",
			args: { parent_okr: frm.doc.parent_okr, parent_kra: frm.doc.parent_kra || null },
			type: "GET",
		})
		.then(({ message: date }) => {
			if (date && date !== frm.doc.target_date) frm.set_value("target_date", date);
		});
}

// A new OKR takes the title of its Parent KR (#2390). Only an empty title, or one set here, is changed.
// __parent_kr_title on the doc is the title set here; it is gone once the OKR is saved.
function set_title_from_parent_kr(frm) {
	const doc = frm.doc;
	if (!frm.is_new() || (doc.title && doc.title !== doc.__parent_kr_title)) return;
	const { parent_okr, options } = frm._parent_krs || {};
	// The key results of this Parent OKR are not loaded yet: render_parent_kr_dropdown calls this again.
	// Create OKR on a KR sets a Parent KR with no Parent OKR: nothing is loaded then either.
	if (doc.parent_kra && (!options || parent_okr !== doc.parent_okr)) return;
	const parent_kr = doc.parent_kra && options.find((option) => option.value === doc.parent_kra);
	const title = (parent_kr && parent_kr.title) || "";
	doc.__parent_kr_title = title;
	if ((doc.title || "") !== title) frm.set_value("title", title);
}

// Status Update (#2365): one row per key result with its current value, confidence, ref link and note.
// The server writes one comment with a line per changed key result (check_in in okr.py).
// A calculated row shows the % and confidence of its child OKRs, read-only.
function open_status_update_dialog(frm) {
	if (!(frm.doc.measurables || []).length) {
		frappe.msgprint(__("Add key results to this OKR before you post a status update."));
		return;
	}
	if (frm.is_dirty()) {
		frappe.msgprint(__("Save the OKR before you post a status update."));
		return;
	}
	frappe
		.call({
			method: "phamos.okr_addon.doctype.okr.okr.get_status_update_rows",
			args: { okr: frm.doc.name },
			type: "GET",
		})
		.then(({ message: rows }) => {
			const dialog = new frappe.ui.Dialog({
				title: __("Status Update"),
				size: "extra-large",
				fields: [{ fieldname: "rows_html", fieldtype: "HTML" }],
				primary_action_label: __("Save"),
				primary_action() {
					frappe
						.call({
							method: "phamos.okr_addon.doctype.okr.okr.check_in",
							args: { okr: frm.doc.name, rows: read_status_update_rows(dialog) },
							freeze: true,
						})
						.then(() => {
							dialog.hide();
							frm.reload_doc();
						});
				},
			});
			const $wrapper = dialog.fields_dict.rows_html.$wrapper;
			$wrapper.html(status_update_table(rows));
			const grow_notes = bind_status_update_table($wrapper, rows);
			dialog.$wrapper.one("shown.bs.modal", grow_notes);
			dialog.show();
		});
}

function status_update_table(rows) {
	// Inline: the plain Float format wraps each number in a block of its own.
	const number = (value) => frappe.format(value, { fieldtype: "Float" }, { inline: true });
	const date = (value) => (value ? frappe.datetime.str_to_user(value) : "–");
	const escape = (value) => frappe.utils.escape_html(value || "");
	const body = rows
		.map((row) => {
			const percent = Math.round(row.percent_complete || 0);
			const head = `
				<td class="okr-su-title">${escape(row.title)}</td>
				<td><span class="text-nowrap">${number(row.baseline_value)}</span> →
					<span class="text-nowrap">${number(row.committed_target)}</span></td>
				<td class="text-nowrap">${date(row.target_date)}<br>
					<span class="text-muted">${date(row.last_check_in)}</span></td>`;
			if (row.calculated) {
				return `<tr class="text-muted">${head}
					<td>${percent} %</td>
					<td>${number(row.confidence)} %</td>
					<td class="okr-su-link">${ref_link_html(row.ref_link) || escape(row.ref_link)}</td>
					<td><i>${__("Calculated from the child OKRs")}</i></td></tr>`;
			}
			return `<tr data-name="${escape(row.name)}">${head}
				<td><input type="number" step="any" class="form-control input-xs" data-field="current_value"
					value="${row.current_value ?? ""}">
					<div class="okr-su-percent text-muted">${percent} %</div></td>
				<td><input type="number" min="1" max="100" class="form-control input-xs" data-field="confidence"
					value="${row.confidence || ""}"></td>
				<td><input type="text" maxlength="1000" class="form-control input-xs" data-field="ref_link"
					value="${escape(row.ref_link)}">
					<div class="okr-su-link">${ref_link_html(row.ref_link, __("Open link"))}</div></td>
				<td><textarea rows="2" class="form-control input-xs" data-field="notes">${escape(
					row.notes
				)}</textarea></td></tr>`;
		})
		.join("");
	return `<style>
			.okr-su { table-layout: fixed; }
			.okr-su td { vertical-align: top; }
			.okr-su .okr-su-title { font-weight: 600; }
			.okr-su .okr-su-percent { font-size: var(--text-xs); margin-top: 2px; }
			.okr-su .okr-su-link { font-size: var(--text-xs); margin-top: 2px; overflow-wrap: anywhere; }
			.okr-su .okr-su-link a { text-decoration: underline; }
			.okr-su textarea { resize: vertical; min-height: 48px; overflow: hidden; }
		</style>
		<table class="table table-bordered table-sm okr-su">
		<colgroup><col style="width:18%"><col style="width:11%"><col style="width:12%">
			<col style="width:10%"><col style="width:10%"><col style="width:17%"><col style="width:22%"></colgroup>
		<thead><tr>
			<th>${__("Key Result")}</th><th>${__("Baseline → Target")}</th>
			<th>${__("Target Date")}<br><span class="text-muted">${__("Last Check-in")}</span></th>
			<th>${__("Current Value")}</th><th>${__("Confidence")} %</th>
			<th>${__("Ref Link")}</th><th>${__("Note")}</th>
		</tr></thead>
		<tbody>${body}</tbody></table>`;
}

// A ref link is free text: only a web address becomes a link; else "". Same rule as WEB_ADDRESS in okr.py (#2391).
function ref_link_html(ref_link, label) {
	const address = (ref_link || "").trim();
	if (!/^https?:\/\/[^\s"'<>]+$/i.test(address)) return "";
	const href = frappe.utils.escape_html(address);
	return `<a href="${href}" target="_blank" rel="noopener noreferrer">${label || href}</a>`;
}

// The first click into Current Value selects the number, so typing replaces it (#2391).
// While the user types: the current value shows its % (the same rule as update_measurable_targets
// in okr.py), the ref link can be opened, and a note box grows with its text.
function bind_status_update_table($wrapper, rows) {
	const grow = (textarea) => {
		textarea.style.height = "auto";
		textarea.style.height = `${textarea.scrollHeight + 2}px`;
	};
	$wrapper.on("input", '[data-field="current_value"]', (e) => {
		const $tr = $(e.target).closest("tr[data-name]");
		const row = rows.find((r) => r.name === $tr.attr("data-name"));
		$tr.find(".okr-su-percent").text(`${key_result_percent(row, e.target.value)} %`);
	});
	// Only the click that focuses it selects, so a second click places the cursor
	$wrapper.on("mousedown", '[data-field="current_value"]', (e) => {
		e.target.dataset.selectOnClick = document.activeElement !== e.target ? "1" : "";
	});
	$wrapper.on("click", '[data-field="current_value"]', (e) => {
		if (e.target.dataset.selectOnClick) e.target.select();
		e.target.dataset.selectOnClick = "";
	});
	$wrapper.on("input", '[data-field="ref_link"]', (e) =>
		$(e.target)
			.next(".okr-su-link")
			.html(ref_link_html(e.target.value, __("Open link")))
	);
	$wrapper.on("input", "textarea", (e) => grow(e.target));
	return () => $wrapper.find("textarea").each((_, textarea) => grow(textarea));
}

function key_result_percent(row, value) {
	if (value === "") return Math.round(row.percent_complete || 0);
	const span = flt(row.committed_target) - flt(row.baseline_value);
	if (!span) return flt(value) >= flt(row.committed_target) ? 100 : 0;
	const percent = ((flt(value) - flt(row.baseline_value)) / span) * 100;
	return Math.round(Math.min(Math.max(percent, 0), 100));
}

function read_status_update_rows(dialog) {
	return dialog.fields_dict.rows_html.$wrapper
		.find("tr[data-name]")
		.toArray()
		.map((tr) => {
			const value = (field) => $(tr).find(`[data-field="${field}"]`).val();
			return {
				name: tr.dataset.name,
				current_value: value("current_value"),
				confidence: value("confidence"),
				ref_link: value("ref_link"),
				notes: value("notes"),
			};
		});
}

// Add form handler for Measurable child table to ensure progress section is visible
frappe.ui.form.on('Measurable', {
	form_render(frm, cdt, cdn) {
		// Ensure progress_tracking_section is visible when the row is opened
		const measurable = locals[cdt][cdn];

		// Wait for form to be fully rendered
		setTimeout(() => {
			// Find the grid row wrapper
			const grid_row = frm.fields_dict.measurables.grid.grid_rows_by_docname[cdn];

			if (grid_row && grid_row.wrapper) {
				// Show the progress tracking section
				const progress_section = grid_row.wrapper.find('[data-fieldname="progress_tracking_section"]');
				if (progress_section && progress_section.length > 0) {
					progress_section.removeClass('hide-control');
					progress_section.show();
				}

				// Ensure the fields in progress section are visible; Current Value has a display rule (#2391)
				const percent_complete_field = grid_row.wrapper.find('[data-fieldname="percent_complete"]');
				const ref_link_field = grid_row.wrapper.find('[data-fieldname="ref_link"]');

				if (percent_complete_field && percent_complete_field.length > 0) {
					percent_complete_field.closest('.frappe-control').removeClass('hide-control');
					percent_complete_field.closest('.frappe-control').show();
				}
				if (ref_link_field && ref_link_field.length > 0) {
					ref_link_field.closest('.frappe-control').removeClass('hide-control');
					ref_link_field.closest('.frappe-control').show();
				}
			}

			// Also call the child KRA progress function if applicable
			if (!frm.is_new() && frm.doc.name && measurable.metric_name) {
				setTimeout(() => {
					addChildKRAProgressToSpecificRow(frm, cdt, cdn);
				}, 300);
			}
		}, 100);
	},

	// A new row starts with the OKR's Key Result and Target Date; Baseline defaults to 0 (#2309).
	// Child table events run on the child DocType, so this is here and not on OKR.
	measurables_add(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.time_bound) row.time_bound = frm.doc.target_date;
		set_key_results(frm, [row]);
	},

	current_value: set_percent_complete,
	baseline_value: set_percent_complete,
	committed_target: set_percent_complete,

	override_child_progress(frm, cdt, cdn) {
		if (is_calculated(locals[cdt][cdn])) show_child_progress(frm, cdt, cdn);
		else set_percent_complete(frm, cdt, cdn);
	},
});

// The child OKRs set the % and confidence of this row. Same rule as is_calculated in okr.py (#2391).
function is_calculated(row) {
	return cint(row.fed_by_child_okrs) && !cint(row.override_child_progress);
}

// The grid ignores the display rule of a column: Current Value of a calculated row shows "–" (#2391).
// Not an empty text: the grid would then format the value again, without the row.
frappe.ui.form.on("OKR", {
	setup(frm) {
		const float = frappe.form.get_formatter("Float");
		const formatter = (value, df, options, doc) =>
			doc && is_calculated(doc) ? "–" : float(value, df, options, doc);
		// The grid of the first OKR already has its own copy of the fields; later ones copy the DocType's
		frappe.meta.get_docfield("Measurable", "current_value").formatter = formatter;
		frm.get_docfield("measurables", "current_value").formatter = formatter;
	},
});

// Override turned off: show the % of the child OKRs; the save sets it, with the confidence (#2391).
function show_child_progress(frm, cdt, cdn) {
	frappe
		.call("phamos.okr_addon.doctype.okr.okr.get_child_kra_progress", {
			okr_name: frm.doc.name,
		})
		.then(({ message }) => {
			const progress = (message || []).find((p) => p.row === cdn);
			if (progress && is_calculated(locals[cdt][cdn]))
				frappe.model.set_value(cdt, cdn, "percent_complete", progress.average_progress);
		});
}

// % Complete is read only: show it while the user types (#2309).
// Same formula as Measurable.auto_calculate_percent_complete; the server sets it again on save.
// A calculated row keeps the % of its child OKRs (#2391).
function set_percent_complete(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	if (is_calculated(row)) return;
	const current = flt(row.current_value);
	const baseline = flt(row.baseline_value);
	const target = flt(row.committed_target);
	const span = target - baseline;
	let percent = ((current - baseline) / span) * 100;
	if (span === 0) percent = current >= target ? 100 : 0;
	frappe.model.set_value(cdt, cdn, "percent_complete", Math.min(Math.max(percent, 0), 100));
}

// OKR Progress: the key results of this OKR, each with the child OKRs that feed it (#2309).
// The status of each item comes from okr_progress_status in okr.py.
const OKR_STATUS_COLORS = {
	done: "var(--green-500)",
	"on track": "var(--blue-500)",
	behind: "var(--orange-500)",
	overdue: "var(--red-500)",
};

function render_okr_progress(frm) {
	if (frm.is_new()) {
		frm.dashboard.parent.find(".okr-progress").remove();
		return;
	}
	// refresh can run several times; only the newest answer draws the section
	const request = (frm._okr_progress_request = (frm._okr_progress_request || 0) + 1);
	frappe
		.call({
			method: "phamos.okr_addon.doctype.okr.okr.get_okr_progress",
			args: { okr: frm.doc.name },
			type: "GET",
		})
		.then(({ message }) => {
			if (request !== frm._okr_progress_request) return;
			frm.dashboard.parent.find(".okr-progress").remove();
			const html = okr_progress_html(message);
			frm.dashboard.add_section(html, __("OKR Progress"), "okr-progress");
			frm.dashboard.show();
		});
}

function okr_progress_html({ progress, kr_progress, child_progress, rows, children }) {
	if (!rows.length && !children.length) {
		return `<div class="text-muted">${__("Add key results to see the progress here.")}</div>`;
	}
	let body = rows
		.map((row, i) => {
			const kids = children.filter((c) => c.row === i);
			return (
				okr_progress_line(frappe.utils.escape_html(row.title), row, 0) +
				kids.map(okr_progress_child).join("")
			);
		})
		.join("");
	const others = children.filter((c) => c.row == null);
	if (others.length) {
		body +=
			`<div class="text-muted" style="grid-column:1/-1;padding:7px 0;border-top:1px solid var(--border-color);
				font-size:var(--text-sm)">${__("Child OKRs without a key result")}</div>` +
			others.map(okr_progress_child).join("");
	}
	return `
		${okr_summary_bar(__("OKR progress"), progress, "var(--blue-600)", true)}
		${okr_summary_bar(__("KR progress"), kr_progress, "var(--blue-400)")}
		${okr_summary_bar(__("Child OKR progress"), child_progress, "var(--blue-300)")}
		<div style="text-align:right;font-size:var(--text-sm);margin:4px 0 8px">
			${okr_status_counts([...rows, ...children])}</div>
		<div style="display:grid;column-gap:16px;
			grid-template-columns:16px minmax(0,1.2fr) minmax(80px,1fr) auto auto auto auto">${body}</div>`;
}

// OKR progress is the average of the KR rows and the child OKRs, each counted once (calculate_progress)
function okr_summary_bar(label, value, color, main = false) {
	const shown = value == null ? "–" : `${format_number(value, null, 1)}%`;
	const height = main ? 10 : 6;
	return `
		<div style="display:grid;grid-template-columns:150px 1fr 64px;gap:12px;align-items:center;margin:3px 0;
			font-size:${main ? "var(--text-base)" : "var(--text-sm)"}">
			<div class="${main ? "bold" : "text-muted"}">${label}</div>
			<div style="height:${height}px;background:var(--gray-200);border-radius:${height}px">
				<div style="width:${Math.min(value || 0, 100)}%;height:100%;border-radius:${height}px;
					background:${color}"></div></div>
			<div style="text-align:right" class="${main ? "bold" : ""}">${shown}</div>
		</div>`;
}

function okr_progress_child(child) {
	const title = frappe.utils.escape_html(child.title || child.name);
	const link = `<a href="/app/okr/${encodeURIComponent(child.name)}">${title}</a>`;
	return okr_progress_line(link, child, 1);
}

// One row: a key result (depth 0) or a child OKR (depth 1)
// One row of the OKR Progress grid: a key result (depth 0) or a child OKR (depth 1).
// The rows share the columns (subgrid), so type, person and date have equal gaps.
function okr_progress_line(title, item, depth) {
	const key_result = depth === 0;
	const pad = key_result ? 7 : 3;
	const color = OKR_STATUS_COLORS[item.status];
	return `
		<div style="grid-column:1/-1;display:grid;grid-template-columns:subgrid;align-items:center;
			font-size:var(--text-sm);padding:${pad}px 0;
			${key_result ? "border-top:1px solid var(--border-color)" : ""}">
			<span style="color:${color}" title="${__(item.status)}">${key_result ? "●" : ""}</span>
			<div class="ellipsis" style="${key_result ? "font-weight:600" : "padding-left:6px"}">
				${key_result ? "" : `<span style="color:${color};margin-right:6px">└</span>`}${title}</div>
			<div>${okr_progress_bar(item.percent, item.status, key_result ? 8 : 4)}</div>
			<div style="text-align:right">${format_number(item.percent, null, 0)}%</div>
			<div class="text-muted">${item.okr_type ? __(item.okr_type) : ""}</div>
			<div class="text-muted">${frappe.utils.escape_html(item.responsible || "")}</div>
			<div class="text-muted" style="text-align:right">${okr_date(item.date)}</div>
		</div>`;
}

function okr_progress_bar(percent, status, height) {
	return `<div style="height:${height}px;background:var(--gray-200);border-radius:${height}px">
		<div style="width:${Math.min(percent, 100)}%;height:100%;border-radius:${height}px;
			background:${OKR_STATUS_COLORS[status]}"></div></div>`;
}

function okr_status_counts(items) {
	return Object.keys(OKR_STATUS_COLORS)
		.map((status) => {
			const count = items.filter((i) => i.status === status).length;
			const color = count ? OKR_STATUS_COLORS[status] : "var(--gray-400)";
			return `<span style="margin-left:12px;color:${color}">●</span>
				<span class="text-muted">${count} ${__(status)}</span>`;
		})
		.join("");
}

function okr_date(date) {
	return date ? frappe.datetime.str_to_user(date) : "";
}

// Market-standard features for enhanced UX
function addMarketStandardFeatures(frm) {
	// Add achievement badges
	addAchievementBadges(frm);

	// Add risk indicators
	addRiskIndicators(frm);

	// Add performance metrics
	addPerformanceMetrics(frm);

	// Add collaboration features
	addCollaborationFeatures(frm);
}

// Add achievement badges
function addAchievementBadges(frm) {
	let measurables = frm.doc.measurables || [];
	let completedCount = measurables.filter(m => m.percent_complete === 100).length;
	let totalCount = measurables.length;

	if (totalCount > 0) {
		let completionRate = (completedCount / totalCount) * 100;
		let badge = '';

		if (completionRate === 100) {
			badge = '<span class="badge badge-success" style="margin-left: 10px;">🏆 Perfect Score</span>';
		} else if (completionRate >= 80) {
			badge = '<span class="badge badge-info" style="margin-left: 10px;">⭐ High Achiever</span>';
		} else if (completionRate >= 60) {
			badge = '<span class="badge badge-warning" style="margin-left: 10px;">📈 On Track</span>';
		}

		if (badge) {
			// Add badge to the title field
			let titleField = frm.get_field('title');
			if (titleField) {
				titleField.$wrapper.find('.control-value').append(badge);
			}
		}
	}
}

// Add risk indicators
function addRiskIndicators(frm) {
	let measurables = frm.doc.measurables || [];
	let atRiskCount = 0;
	let overdueCount = 0;

	measurables.forEach(measurable => {
		if (measurable.percent_complete < 40 && measurable.percent_complete > 0) {
			atRiskCount++;
		} else if (measurable.percent_complete === 0) {
			overdueCount++;
		}
	});

	let riskIndicator = '';
	if (atRiskCount > 0) {
		riskIndicator += `<div class="alert alert-warning" style="margin: 10px 0;">
			⚠️ ${atRiskCount} measurable(s) at risk
		</div>`;
	}
	if (overdueCount > 0) {
		riskIndicator += `<div class="alert alert-danger" style="margin: 10px 0;">
			🚨 ${overdueCount} measurable(s) overdue
		</div>`;
	}

	if (riskIndicator) {
		// Add risk indicators to the form
		let riskContainer = $(frm.wrapper).find('.risk-indicators');
		if (riskContainer.length === 0) {
			riskContainer = $('<div class="risk-indicators"></div>');
		}
		riskContainer.html(riskIndicator);
	}
}

// Add performance metrics
function addPerformanceMetrics(frm) {
	let measurables = frm.doc.measurables || [];
	let totalProgress = 0;
	let avgProgress = 0;

	if (measurables.length > 0) {
		totalProgress = measurables.reduce((sum, m) => sum + (m.percent_complete || 0), 0);
		avgProgress = totalProgress / measurables.length;
	}

	let metricsHtml = `
		<div class="performance-metrics" style="background: #f8f9fa; padding: 15px; border-radius: 8px; margin: 10px 0;">
			<div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 15px;">
				<div style="text-align: center;">
					<div style="font-size: 1.5em; font-weight: 700; color: #2c3e50;">${measurables.length}</div>
					<div style="font-size: 0.8em; color: #7f8c8d;">Total Measurables</div>
				</div>
				<div style="text-align: center;">
					<div style="font-size: 1.5em; font-weight: 700; color: #27ae60;">${avgProgress.toFixed(1)}%</div>
					<div style="font-size: 0.8em; color: #7f8c8d;">Average Progress</div>
				</div>
				<div style="text-align: center;">
					<div style="font-size: 1.5em; font-weight: 700; color: #3498db;">${frm.doc.progress || 0}%</div>
					<div style="font-size: 0.8em; color: #7f8c8d;">Overall Progress</div>
				</div>
			</div>
		</div>
	`;

	// Add metrics to the form
	let metricsContainer = $(frm.wrapper).find('.performance-metrics-container');
	if (metricsContainer.length === 0) {
		metricsContainer = $('<div class="performance-metrics-container"></div>');
	}
	metricsContainer.html(metricsHtml);
}

// Add collaboration features
function addCollaborationFeatures(frm) {
	// Add comment section
	let commentHtml = `
		<div class="collaboration-section" style="margin: 15px 0;">
			<h6 style="margin-bottom: 10px;">💬 Comments & Updates</h6>
			<div class="comment-input" style="margin-bottom: 10px;">
				<textarea class="form-control" placeholder="Add a comment or update..." rows="3"></textarea>
			</div>
			<button class="btn btn-sm btn-primary" onclick="addComment()">Add Comment</button>
		</div>
	`;

	// Add collaboration section
	let collabContainer = $(frm.wrapper).find('.collaboration-container');
	if (collabContainer.length === 0) {
		collabContainer = $('<div class="collaboration-container"></div>');
	}
	collabContainer.html(commentHtml);
}

// Add comment function
function addComment() {
	frappe.msgprint({
		title: __('Comment Added'),
		message: __('Comment functionality will be implemented here.'),
		indicator: 'green'
	});
}

// Parent KR: dropdown with the open measurables (KR + title); duplicate KRs get unique value so each shows
function render_parent_kr_dropdown(frm) {
	const field = frm.fields_dict.parent_kra;
	if (!field || !field.$wrapper || !field.$wrapper.length) return;
	// The form calls this twice on load; only the newest answer draws the dropdown (#2309)
	const request = (frm._parent_kr_request = (frm._parent_kr_request || 0) + 1);

	field.$wrapper.find('.parent-kr-select-wrap').remove();
	field.$wrapper.find('.parent-kr-open-link').remove();
	// Never the plain KR link: it would offer every KR, not the rows of the Parent OKR (#2309)
	field.$wrapper.find(".control-input, .control-value").hide();

	if (!frm.doc.parent_okr) {
		if (frm.doc.parent_kra) frm.set_value("parent_kra", "");
		show_empty_parent_kr(field, __("Choose a Parent OKR first"));
		return;
	}

	frappe.call({
		method: 'phamos.okr_addon.doctype.okr.okr.get_parent_kr_options',
		args: { parent_okr: frm.doc.parent_okr, current: frm.doc.parent_kra || "" },
		callback: function(r) {
			if (request !== frm._parent_kr_request) return;
			frm._parent_krs = { parent_okr: frm.doc.parent_okr, options: r.message || [] };
			set_title_from_parent_kr(frm);
			field.$wrapper.find(".parent-kr-select-wrap").remove();
			if (!r.message || !r.message.length) {
				show_empty_parent_kr(field, __("The Parent OKR has no open key results"));
				return;
			}
			const options = r.message;
			const $inputArea = field.$wrapper.find('.control-input').length ? field.$wrapper.find('.control-input') : field.$wrapper.find('.control-input-wrapper').first();
			if (!$inputArea.length) return;

			const values = options.map(function(o) { return o.value; });
			let current = (frm.doc.parent_kra || '').toString().trim();
			if (current && values.indexOf(current) === -1) {
				frm.set_value('parent_kra', '');
				current = '';
			}
			const $wrap = $('<div class="parent-kr-select-wrap" style="margin-top: 0;"></div>');
			const $select = $('<select class="form-control input-sm"></select>');
			$select.append($('<option value="">' + (__('Select Parent KR') || 'Select Parent KR') + '</option>'));
			options.forEach(function(opt) {
				$select.append($('<option></option>').attr('value', opt.value).text(opt.label || opt.value));
			});
			$select.val(current);
			$wrap.append($select);
			const $link = $('<a class="parent-kr-open-link btn btn-default btn-sm" style="margin-left: 6px; margin-top: 4px; margin-bottom: 10px; display: inline-block;" href="#"><i class="fa fa-external-link-alt"></i> ' + __('Open KR') + '</a>');
			function update_open_link() {
				const val = $select.val();
				const kr_name = val ? String(val).split('||')[0].trim() : '';
				$link.toggle(!!kr_name);
				$link.off('click').on('click', function(e) {
					e.preventDefault();
					if (!kr_name) return;
					// Open the parent OKR at this key result row (#2309)
					frappe.flags.open_kr_row = { okr: frm.doc.parent_okr, kra: val };
					frappe.set_route("Form", "OKR", frm.doc.parent_okr);
				});
			}
			update_open_link();
			$wrap.append($link);
			place_parent_kr(field, $wrap);
			$select.on('change', function() {
				const val = $(this).val();
				frm.set_value('parent_kra', val || '');
				update_open_link();
			});
		}
	});
}

// An empty, disabled Parent KR dropdown with the reason (#2309)
function show_empty_parent_kr(field, reason) {
	const $select = $('<select class="form-control input-sm" disabled></select>');
	$select.append($("<option></option>").text(reason));
	place_parent_kr(field, $('<div class="parent-kr-select-wrap"></div>').append($select));
}

// The dropdown goes where the KR link input was, above the field's help text
function place_parent_kr(field, $wrap) {
	const $help = field.$wrapper.find(".help-box");
	if ($help.length) $help.first().before($wrap);
	else field.$wrapper.append($wrap);
}

// Open KR on a child OKR opens its parent here, at the key result row (#2309).
// parent_kra is "Company KR" or "Company KR||1" (row 2) when the parent has more rows of that KR.
function open_requested_kr_row(frm) {
	const request = frappe.flags.open_kr_row;
	if (!request || request.okr !== frm.doc.name) return;
	frappe.flags.open_kr_row = null;
	const [metric_name, idx] = String(request.kra).split("||");
	const rows = frm.doc.measurables || [];
	const row = idx ? rows[cint(idx)] : rows.find((r) => r.metric_name === metric_name);
	if (!row) return;
	const grid_row = frm.fields_dict.measurables.grid.grid_rows_by_docname[row.name];
	if (grid_row) grid_row.show_form();
}

// Compute stored parent_kra value for a measurable row (matches backend _stored_parent_kra_for_measurable)
function getStoredParentKraForRow(measurables, rowIndex) {
	if (!measurables || rowIndex < 0 || rowIndex >= measurables.length) return null;
	const metric_name = measurables[rowIndex] && (measurables[rowIndex].metric_name || measurables[rowIndex].name);
	if (!metric_name) return null;
	const count = measurables.filter(m => (m.metric_name || m.name) === metric_name).length;
	return count > 1 ? metric_name + '||' + rowIndex : metric_name;
}

// Add child KRA progress to a specific measurable row
function addChildKRAProgressToSpecificRow(frm, cdt, cdn) {
	if (!frm.doc.name || frm.is_new()) {
		return;
	}

	const measurable = locals[cdt][cdn];

	// Get the metric_name - it might be in metric_name field or name field depending on how it's loaded
	const metric_name = measurable?.metric_name || measurable?.name;

	if (!measurable || !metric_name) {
		return;
	}

	const grid = frm.fields_dict.measurables && frm.fields_dict.measurables.grid;
	const rowIndex = grid && grid.grid_rows ? grid.grid_rows.findIndex(r => r.docname === cdn) : -1;
	const stored_parent_kra = rowIndex >= 0 ? getStoredParentKraForRow(frm.doc.measurables || [], rowIndex) : metric_name;

	// Get child KRA progress data
	frappe.call({
		method: 'phamos.okr_addon.doctype.okr.okr.get_child_kra_progress',
		args: {
			okr_name: frm.doc.name
		},
		callback: function(r) {
			if (r.message && r.message.length > 0) {
				// Find progress data for this measurable row by stored_parent_kra (so duplicate KRs get correct row)
				const kraData = r.message.find(kra => (kra.stored_parent_kra !== undefined ? kra.stored_parent_kra === stored_parent_kra : kra.parent_kr_name === metric_name));

				if (kraData) {
					// Group child measurables by OKR
					const okrMap = new Map();
					if (kraData.child_measurables) {
						kraData.child_measurables.forEach(item => {
							if (!okrMap.has(item.okr_name)) {
								okrMap.set(item.okr_name, {
									title: item.okr_title,
									measurables: []
								});
							}
							okrMap.get(item.okr_name).measurables.push(item);
						});
					}

					// Build child OKRs HTML
					let childOkrsHtml = '';
					okrMap.forEach((okrData, okrName) => {
						const avgProgress = okrData.measurables.reduce((sum, m) => sum + m.progress, 0) / okrData.measurables.length;
						childOkrsHtml += `
							<div style="margin-bottom: 8px; padding: 8px; background: white; border-radius: 4px; border: 1px solid #e3e8ee;">
								<div style="display: flex; align-items: center; gap: 8px; margin-bottom: 6px;">
									<a href="/app/okr/${okrName}" target="_blank" style="color: #5e72e4; font-weight: 600; font-size: 11px; text-decoration: none; flex: 1;">
										📋 ${okrData.title || okrName}
									</a>
									<span style="font-weight: 600; color: ${getProgressColor(avgProgress)}; font-size: 11px;">
										${avgProgress.toFixed(1)}%
									</span>
								</div>
								<div style="font-size: 10px; color: #8898aa; padding-left: 18px;">
									${okrData.measurables.map(m => `
										<div style="margin: 3px 0; display: flex; align-items: center; gap: 6px;">
											<span style="color: #525f7f;">↳ ${m.kr_title}</span>
											<div style="flex: 1; height: 4px; background: #e9ecef; border-radius: 2px; overflow: hidden; max-width: 60px;">
												<div style="width: ${Math.min(m.progress, 100)}%; height: 100%; background: ${getProgressColor(m.progress)};"></div>
											</div>
											<span style="color: ${getProgressColor(m.progress)}; font-weight: 600;">${m.progress.toFixed(1)}%</span>
										</div>
									`).join('')}
								</div>
							</div>
						`;
					});

					// Create the child progress HTML
					const childProgressHtml = `
						<div class="child-kra-progress-info" style="
							margin-top: 8px;
							padding: 10px 12px;
							background: linear-gradient(135deg, #f0f7ff 0%, #e8f4ff 100%);
							border-radius: 6px;
							font-size: 11px;
							box-shadow: 0 2px 4px rgba(0,0,0,0.05);
						">
							<div style="display: flex; align-items: center; gap: 10px; margin-bottom: 10px;">
								<i class="fa fa-sitemap" style="font-size: 12px; color: #5e72e4;"></i>
								<span style="font-weight: 600; color: #32325d; font-size: 11px;">Child Progress:</span>
								<span style="font-weight: 700; color: ${getProgressColor(kraData.average_progress)}; font-size: 13px;">
									${kraData.average_progress.toFixed(1)}%
								</span>
								<span style="color: #8898aa; font-size: 10px; margin-left: auto;">
									${kraData.child_okr_count} OKR${kraData.child_okr_count !== 1 ? 's' : ''}, ${kraData.child_measurable_count} KR${kraData.child_measurable_count !== 1 ? 's' : ''}
								</span>
							</div>
							<div style="margin-bottom: 8px;">
								<div style="height: 6px; background: #e9ecef; border-radius: 3px; overflow: hidden;">
									<div style="width: ${Math.min(kraData.average_progress, 100)}%; height: 100%; background: ${getProgressColor(kraData.average_progress)}; transition: width 0.3s;"></div>
								</div>
							</div>
							${childOkrsHtml}
						</div>
					`;

					// Update the HTML field in the child table row
					frappe.model.set_value(cdt, cdn, 'child_progress_html', childProgressHtml);

					// Find the grid row and refresh the HTML field
					setTimeout(() => {
						const grid_row = frm.fields_dict.measurables.grid.grid_rows_by_docname[cdn];
						if (grid_row && grid_row.wrapper) {
							const html_field = grid_row.wrapper.find('[data-fieldname="child_progress_html"]');
							if (html_field && html_field.length > 0) {
								html_field.html(childProgressHtml);
								console.log('✅ Child progress HTML successfully updated in field for:', metric_name);
							}
						}
					}, 200);

					console.log('✅ Child progress info successfully set for:', metric_name);
				} else {
					console.log('❌ No KRA data found for metric:', metric_name);
				}
			} else {
				console.log('❌ No child KRA progress data returned');
			}
		},
		error: function(r) {
			console.error('Error fetching child KRA progress:', r);
		}
	});
}

// Add child KRA progress to measurable rows (in child table) - legacy function
function addChildKRAProgressToMeasurables(frm) {
	if (!frm.doc.name || frm.is_new()) {
		return;
	}

	// Get child KRA progress data
	frappe.call({
		method: 'phamos.okr_addon.doctype.okr.okr.get_child_kra_progress',
		args: {
			okr_name: frm.doc.name
		},
		callback: function(r) {
			if (r.message && r.message.length > 0) {
				// Map by stored_parent_kra so duplicate KRs (same name, different title) get correct progress
				const kraProgressMap = {};
				r.message.forEach(kraData => {
					const key = kraData.stored_parent_kra != null ? kraData.stored_parent_kra : kraData.parent_kr_name;
					kraProgressMap[key] = kraData;
				});

				// Wait for grid to be ready, then add progress info to each row
				setTimeout(() => {
					if (frm.fields_dict.measurables && frm.fields_dict.measurables.grid) {
						const grid = frm.fields_dict.measurables.grid;
						const measurables = frm.doc.measurables || [];

						// Function to add progress to a specific row
						const addProgressToRow = (row) => {
							// Get the row wrapper - try different properties
							let rowWrapper = null;
							if (row.$wrapper) {
								rowWrapper = $(row.$wrapper);
							} else if (row.wrapper) {
								rowWrapper = $(row.wrapper);
							} else if (row.row) {
								rowWrapper = $(row.row);
							} else if (row.$row) {
								rowWrapper = $(row.$row);
							} else {
								// Try to find the row element by data-idx
								const rowDoc = row.doc;
								if (rowDoc && rowDoc.idx) {
									rowWrapper = grid.wrapper.find(`[data-idx="${rowDoc.idx}"]`);
								}
							}

							if (!rowWrapper || rowWrapper.length === 0) {
								return;
							}

							const rowDoc = row.doc;
							// Use stored progress data if available, otherwise use current map
							const progressMap = grid._childKRAProgressData || kraProgressMap;
							const rowIndex = grid.grid_rows ? grid.grid_rows.indexOf(row) : -1;
							const storedKey = rowIndex >= 0 ? getStoredParentKraForRow(measurables, rowIndex) : (rowDoc && rowDoc.metric_name);

							if (rowDoc && storedKey && progressMap[storedKey]) {
								const progressData = progressMap[storedKey];

								// Find the percent_complete field control - try multiple methods
								let formGroup = null;

								// Method 1: Find by data-fieldname
								let percentCompleteControl = rowWrapper.find('[data-fieldname="percent_complete"]');
								if (percentCompleteControl && percentCompleteControl.length) {
									formGroup = percentCompleteControl.closest('.form-group');
								}

								// Method 2: Find by control class
								if (!formGroup || formGroup.length === 0) {
									percentCompleteControl = rowWrapper.find('.control[data-fieldname="percent_complete"]');
									if (percentCompleteControl && percentCompleteControl.length) {
										formGroup = percentCompleteControl.closest('.form-group');
									}
								}

								// Method 3: Find by input field
								if (!formGroup || formGroup.length === 0) {
									percentCompleteControl = rowWrapper.find('input[data-fieldname="percent_complete"]');
									if (percentCompleteControl && percentCompleteControl.length) {
										formGroup = percentCompleteControl.closest('.form-group');
									}
								}

								// Method 4: Find by label text
								if (!formGroup || formGroup.length === 0) {
									const labels = rowWrapper.find('label');
									if (labels && labels.length > 0) {
										labels.each(function() {
											const $label = $(this);
											const labelText = $label.text();
											if (labelText.includes('% Complete') || labelText.includes('Complete')) {
												formGroup = $label.closest('.form-group');
												return false; // break
											}
										});
									}
								}

								// Method 5: Find all form-groups and check for percent_complete
								if (!formGroup || formGroup.length === 0) {
									const formGroups = rowWrapper.find('.form-group');
									if (formGroups && formGroups.length > 0) {
										formGroups.each(function() {
											const $formGroup = $(this);
											const labelText = $formGroup.find('label').text();
											if (labelText.includes('% Complete') || labelText.includes('Complete') ||
											    $formGroup.find('[data-fieldname="percent_complete"]').length > 0) {
												formGroup = $formGroup;
												return false; // break
											}
										});
									}
								}

								// Check if row is actually open by looking at the DOM element
								let isRowOpen = false;
								let $rowEl = null;

								if (row.row) {
									$rowEl = $(row.row);
									isRowOpen = $rowEl.hasClass('grid-row-open');
								} else if (row.$row) {
									$rowEl = row.$row;
									isRowOpen = $rowEl.hasClass('grid-row-open');
								} else if (rowDoc && rowDoc.idx) {
									$rowEl = grid.wrapper.find(`[data-idx="${rowDoc.idx}"]`);
									isRowOpen = $rowEl.hasClass('grid-row-open');
								} else {
									// Try to find row element from wrapper
									$rowEl = rowWrapper.closest('.grid-row');
									if ($rowEl && $rowEl.length) {
										isRowOpen = $rowEl.hasClass('grid-row-open');
									}
								}

								// If still not found, check if rowWrapper itself contains the open class
								if (!isRowOpen && rowWrapper) {
									$rowEl = rowWrapper.closest('.grid-row');
									if ($rowEl && $rowEl.length) {
										isRowOpen = $rowEl.hasClass('grid-row-open');
									}
								}

								if (!isRowOpen) {
									return;
								}

								if (formGroup && formGroup.length) {
									insertProgressInfo(formGroup, progressData, rowDoc.metric_name);
								} else {
									// Try to find any form-group in the open row
									const allFormGroups = rowWrapper.find('.form-group');
									if (allFormGroups && allFormGroups.length > 0) {
										// Find the one with percent_complete or use the last one
										let targetFormGroup = null;
										allFormGroups.each(function() {
											const $formGroup = $(this);
											const labelText = $formGroup.find('label').text();
											if ($formGroup.find('[data-fieldname="percent_complete"]').length > 0 ||
											    labelText.includes('Complete') || labelText.includes('%')) {
												targetFormGroup = $formGroup;
												return false;
											}
										});
										if (!targetFormGroup) {
											targetFormGroup = allFormGroups.last();
										}
										if (targetFormGroup) {
											insertProgressInfo(targetFormGroup, progressData, rowDoc.metric_name);
										}
									}
								}

								// Helper function to insert progress info
								function insertProgressInfo(targetElement, progressData, metricName, isRowWrapper = false) {
									// Remove existing child progress info if any
									targetElement.next('.child-kra-progress-info').remove();
									targetElement.find('.child-kra-progress-info').remove();

									// Create child progress info HTML
									const childProgressHtml = $(`
										<div class="child-kra-progress-info" style="
											margin-top: 6px;
											padding: 6px 8px;
											background: #f0f7ff;
											border-left: 3px solid ${getProgressColor(progressData.average_progress)};
											border-radius: 2px;
											font-size: 10px;
											${isRowWrapper ? 'margin-left: 15px;' : ''}
										">
											<div style="display: flex; align-items: center; gap: 8px; margin-bottom: 4px;">
												<i class="fa fa-sitemap" style="font-size: 9px; color: #8d99a6;"></i>
												<span style="font-weight: 500; color: #36414c;">Child Progress:</span>
												<span style="font-weight: 600; color: ${getProgressColor(progressData.average_progress)};">
													${progressData.average_progress.toFixed(1)}%
												</span>
											</div>
											<div style="display: flex; align-items: center; gap: 6px;">
												<div style="flex: 1; height: 3px; background: #e9ecef; border-radius: 2px; overflow: hidden;">
													<div style="width: ${Math.min(progressData.average_progress, 100)}%; height: 100%; background: ${getProgressColor(progressData.average_progress)}; transition: width 0.3s;"></div>
												</div>
												<span style="color: #8d99a6; font-size: 9px; white-space: nowrap;">
													${progressData.child_okr_count} OKR${progressData.child_okr_count !== 1 ? 's' : ''}, ${progressData.child_measurable_count} Measurable${progressData.child_measurable_count !== 1 ? 's' : ''}
												</span>
											</div>
										</div>
									`);

									// Insert after the target element
									targetElement.after(childProgressHtml);
								}
							}
						};

						// Store progress data for later use
						grid._childKRAProgressData = kraProgressMap;

						// Function to add progress to a specific row (only if open)
						const tryAddProgressToRow = (row) => {
							// Find the row element in DOM
							let $rowEl = null;
							if (row.row) {
								$rowEl = $(row.row);
							} else if (row.$row) {
								$rowEl = row.$row;
							} else if (row.doc && row.doc.idx) {
								$rowEl = grid.wrapper.find(`[data-idx="${row.doc.idx}"]`);
							}

							if ($rowEl && $rowEl.length) {
								const isOpen = $rowEl.hasClass('grid-row-open');
								if (isOpen) {
									addProgressToRow(row);
								}
							}
						};

						// Process initially open rows
						grid.grid_rows.forEach((row) => {
							tryAddProgressToRow(row);
						});

						// Function to hook into a row's toggle_view
						const hookRowToggle = (row) => {
							if (row.toggle_view && !row._kraProgressHooked) {
								row._kraProgressHooked = true;
								const originalToggle = row.toggle_view;
								row.toggle_view = function(show, callback) {
									const result = originalToggle.apply(this, arguments);
									if (show) {
										// Row is being opened - wait for form to render
										setTimeout(() => {
											console.log('✅ Row opened, adding progress for:', this.doc?.metric_name);
											addProgressToRow(this);
										}, 1000);
									}
									return result;
								};
							}
						};

						// Hook into all existing rows
						grid.grid_rows.forEach((row) => {
							hookRowToggle(row);
						});

						// Function to check and add progress to open rows
						const checkAndAddProgressToOpenRows = () => {
							grid.grid_rows.forEach((row) => {
								const rowIndex = grid.grid_rows ? grid.grid_rows.indexOf(row) : -1;
								const storedKey = rowIndex >= 0 ? getStoredParentKraForRow(measurables, rowIndex) : (row.doc && row.doc.metric_name);
								if (row.doc && storedKey && kraProgressMap[storedKey]) {
									// Find row element
									let $rowEl = null;
									if (row.row) {
										$rowEl = $(row.row);
									} else if (row.doc && row.doc.idx) {
										$rowEl = grid.wrapper.find(`[data-idx="${row.doc.idx}"]`);
									}

									if ($rowEl && $rowEl.length && $rowEl.hasClass('grid-row-open')) {
										// Check if progress info already exists
										if (!$rowEl.find('.child-kra-progress-info').length) {
											console.log('Found open row without progress, adding:', row.doc.metric_name);
											addProgressToRow(row);
										}
									}
								}
							});
						};

						// Use MutationObserver to watch for when rows open (with throttling)
						let checkTimeout = null;
						const throttledCheck = () => {
							clearTimeout(checkTimeout);
							checkTimeout = setTimeout(() => {
								checkAndAddProgressToOpenRows();
							}, 500);
						};

						if (grid.wrapper && grid.wrapper.length) {
							const observer = new MutationObserver((mutations) => {
								let shouldCheck = false;
								mutations.forEach((mutation) => {
									if (mutation.type === 'attributes' && mutation.attributeName === 'class') {
										const target = $(mutation.target);
										if (target.hasClass('grid-row-open')) {
											shouldCheck = true;
										}
									} else if (mutation.type === 'childList') {
										shouldCheck = true;
									}
								});
								if (shouldCheck) {
									throttledCheck();
								}
							});

							observer.observe(grid.wrapper[0], {
								childList: true,
								subtree: true,
								attributes: true,
								attributeFilter: ['class']
							});
						}

						// Also check periodically as backup
						setInterval(checkAndAddProgressToOpenRows, 2000);

						// Also listen for new rows that might be added later
						const originalAddNewRow = grid.add_new_row;
						if (originalAddNewRow) {
							grid.add_new_row = function(idx, callback, show, copy_doc, go_to_last_page, go_to_first_page) {
								const result = originalAddNewRow.apply(this, arguments);
								// After new row is added, hook into its toggle_view if it opens
								setTimeout(() => {
									if (this.grid_rows && this.grid_rows.length > 0) {
										const lastRow = this.grid_rows[this.grid_rows.length - 1];
										if (lastRow && lastRow.toggle_view && !lastRow._kraProgressHooked) {
											lastRow._kraProgressHooked = true;
											const originalToggle = lastRow.toggle_view;
											lastRow.toggle_view = function(show, callback) {
												const toggleResult = originalToggle.apply(this, arguments);
												if (show) {
													setTimeout(() => {
														addProgressToRow(this);
													}, 800);
												}
												return toggleResult;
											};
										}
									}
								}, 100);
								return result;
							};
						}
					} else {
						console.log('Grid not found');
					}
				}, 800);
			} else {
				console.log('No child KRA progress data returned');
			}
		}
	});
}

// Add child KRA progress to measurable rows (in child table) - legacy function
function addChildKRAProgressToMeasurables(frm) {
	if (!frm.doc.name || frm.is_new()) {
		return;
	}

	// Get child KRA progress data
	frappe.call({
		method: 'phamos.okr_addon.doctype.okr.okr.get_child_kra_progress',
		args: {
			okr_name: frm.doc.name
		},
		callback: function(r) {
			if (r.message && r.message.length > 0) {
				// Map by stored_parent_kra so duplicate KRs (same name, different title) get correct progress
				const kraProgressMap = {};
				r.message.forEach(kraData => {
					const key = kraData.stored_parent_kra != null ? kraData.stored_parent_kra : kraData.parent_kr_name;
					kraProgressMap[key] = kraData;
				});

				// Wait for grid to be ready, then add progress info to each row
				setTimeout(() => {
					if (frm.fields_dict.measurables && frm.fields_dict.measurables.grid) {
						const grid = frm.fields_dict.measurables.grid;
						const measurables = frm.doc.measurables || [];

						// Function to add progress to a specific row
						const addProgressToRow = (row) => {
							// Get the row wrapper - try different properties
							let rowWrapper = null;
							if (row.$wrapper) {
								rowWrapper = $(row.$wrapper);
							} else if (row.wrapper) {
								rowWrapper = $(row.wrapper);
							} else if (row.row) {
								rowWrapper = $(row.row);
							} else if (row.$row) {
								rowWrapper = $(row.$row);
							} else {
								// Try to find the row element by data-idx
								const rowDoc = row.doc;
								if (rowDoc && rowDoc.idx) {
									rowWrapper = grid.wrapper.find(`[data-idx="${rowDoc.idx}"]`);
								}
							}

							if (!rowWrapper || rowWrapper.length === 0) {
								return;
							}

							const rowDoc = row.doc;
							// Use stored progress data if available, otherwise use current map
							const progressMap = grid._childKRAProgressData || kraProgressMap;
							const rowIndex = grid.grid_rows ? grid.grid_rows.indexOf(row) : -1;
							const storedKey = rowIndex >= 0 ? getStoredParentKraForRow(measurables, rowIndex) : (rowDoc && rowDoc.metric_name);

							if (rowDoc && storedKey && progressMap[storedKey]) {
								const progressData = progressMap[storedKey];

								// Find the percent_complete field control - try multiple methods
								let formGroup = null;

								// Method 1: Find by data-fieldname
								let percentCompleteControl = rowWrapper.find('[data-fieldname="percent_complete"]');
								if (percentCompleteControl && percentCompleteControl.length) {
									formGroup = percentCompleteControl.closest('.form-group');
								}

								// Method 2: Find by control class
								if (!formGroup || formGroup.length === 0) {
									percentCompleteControl = rowWrapper.find('.control[data-fieldname="percent_complete"]');
									if (percentCompleteControl && percentCompleteControl.length) {
										formGroup = percentCompleteControl.closest('.form-group');
									}
								}

								// Method 3: Find by input field
								if (!formGroup || formGroup.length === 0) {
									percentCompleteControl = rowWrapper.find('input[data-fieldname="percent_complete"]');
									if (percentCompleteControl && percentCompleteControl.length) {
										formGroup = percentCompleteControl.closest('.form-group');
									}
								}

								// Method 4: Find by label text
								if (!formGroup || formGroup.length === 0) {
									const labels = rowWrapper.find('label');
									if (labels && labels.length > 0) {
										labels.each(function() {
											const $label = $(this);
											const labelText = $label.text();
											if (labelText.includes('% Complete') || labelText.includes('Complete')) {
												formGroup = $label.closest('.form-group');
												return false; // break
											}
										});
									}
								}

								// Method 5: Find all form-groups and check for percent_complete
								if (!formGroup || formGroup.length === 0) {
									const formGroups = rowWrapper.find('.form-group');
									if (formGroups && formGroups.length > 0) {
										formGroups.each(function() {
											const $formGroup = $(this);
											const labelText = $formGroup.find('label').text();
											if (labelText.includes('% Complete') || labelText.includes('Complete') ||
											    $formGroup.find('[data-fieldname="percent_complete"]').length > 0) {
												formGroup = $formGroup;
												return false; // break
											}
										});
									}
								}

								// Check if row is actually open by looking at the DOM element
								let isRowOpen = false;
								let $rowEl = null;

								if (row.row) {
									$rowEl = $(row.row);
									isRowOpen = $rowEl.hasClass('grid-row-open');
								} else if (row.$row) {
									$rowEl = row.$row;
									isRowOpen = $rowEl.hasClass('grid-row-open');
								} else if (rowDoc && rowDoc.idx) {
									$rowEl = grid.wrapper.find(`[data-idx="${rowDoc.idx}"]`);
									isRowOpen = $rowEl.hasClass('grid-row-open');
								} else {
									// Try to find row element from wrapper
									$rowEl = rowWrapper.closest('.grid-row');
									if ($rowEl && $rowEl.length) {
										isRowOpen = $rowEl.hasClass('grid-row-open');
									}
								}

								// If still not found, check if rowWrapper itself contains the open class
								if (!isRowOpen && rowWrapper) {
									$rowEl = rowWrapper.closest('.grid-row');
									if ($rowEl && $rowEl.length) {
										isRowOpen = $rowEl.hasClass('grid-row-open');
									}
								}

								if (!isRowOpen) {
									return;
								}

								if (formGroup && formGroup.length) {
									insertProgressInfo(formGroup, progressData, rowDoc.metric_name);
								} else {
									// Try to find any form-group in the open row
									const allFormGroups = rowWrapper.find('.form-group');
									if (allFormGroups && allFormGroups.length > 0) {
										// Find the one with percent_complete or use the last one
										let targetFormGroup = null;
										allFormGroups.each(function() {
											const $formGroup = $(this);
											const labelText = $formGroup.find('label').text();
											if ($formGroup.find('[data-fieldname="percent_complete"]').length > 0 ||
											    labelText.includes('Complete') || labelText.includes('%')) {
												targetFormGroup = $formGroup;
												return false;
											}
										});
										if (!targetFormGroup) {
											targetFormGroup = allFormGroups.last();
										}
										if (targetFormGroup) {
											insertProgressInfo(targetFormGroup, progressData, rowDoc.metric_name);
										}
									}
								}

								// Helper function to insert progress info
								function insertProgressInfo(targetElement, progressData, metricName, isRowWrapper = false) {
									// Remove existing child progress info if any
									targetElement.next('.child-kra-progress-info').remove();
									targetElement.find('.child-kra-progress-info').remove();

									// Create child progress info HTML
									const childProgressHtml = $(`
										<div class="child-kra-progress-info" style="
											margin-top: 6px;
											padding: 6px 8px;
											background: #f0f7ff;
											border-left: 3px solid ${getProgressColor(progressData.average_progress)};
											border-radius: 2px;
											font-size: 10px;
											${isRowWrapper ? 'margin-left: 15px;' : ''}
										">
											<div style="display: flex; align-items: center; gap: 8px; margin-bottom: 4px;">
												<i class="fa fa-sitemap" style="font-size: 9px; color: #8d99a6;"></i>
												<span style="font-weight: 500; color: #36414c;">Child Progress:</span>
												<span style="font-weight: 600; color: ${getProgressColor(progressData.average_progress)};">
													${progressData.average_progress.toFixed(1)}%
												</span>
											</div>
											<div style="display: flex; align-items: center; gap: 6px;">
												<div style="flex: 1; height: 3px; background: #e9ecef; border-radius: 2px; overflow: hidden;">
													<div style="width: ${Math.min(progressData.average_progress, 100)}%; height: 100%; background: ${getProgressColor(progressData.average_progress)}; transition: width 0.3s;"></div>
												</div>
												<span style="color: #8d99a6; font-size: 9px; white-space: nowrap;">
													${progressData.child_okr_count} OKR${progressData.child_okr_count !== 1 ? 's' : ''}, ${progressData.child_measurable_count} Measurable${progressData.child_measurable_count !== 1 ? 's' : ''}
												</span>
											</div>
										</div>
									`);

									// Insert after the target element
									targetElement.after(childProgressHtml);
								}
							}
						};

						// Store progress data for later use
						grid._childKRAProgressData = kraProgressMap;

						// Function to add progress to a specific row (only if open)
						const tryAddProgressToRow = (row) => {
							// Find the row element in DOM
							let $rowEl = null;
							if (row.row) {
								$rowEl = $(row.row);
							} else if (row.$row) {
								$rowEl = row.$row;
							} else if (row.doc && row.doc.idx) {
								$rowEl = grid.wrapper.find(`[data-idx="${row.doc.idx}"]`);
							}

							if ($rowEl && $rowEl.length) {
								const isOpen = $rowEl.hasClass('grid-row-open');
								if (isOpen) {
									addProgressToRow(row);
								}
							}
						};

						// Process initially open rows
						grid.grid_rows.forEach((row) => {
							tryAddProgressToRow(row);
						});

						// Function to hook into a row's toggle_view
						const hookRowToggle = (row) => {
							if (row.toggle_view && !row._kraProgressHooked) {
								row._kraProgressHooked = true;
								const originalToggle = row.toggle_view;
								row.toggle_view = function(show, callback) {
									const result = originalToggle.apply(this, arguments);
									if (show) {
										// Row is being opened - wait for form to render
										setTimeout(() => {
											console.log('✅ Row opened, adding progress for:', this.doc?.metric_name);
											addProgressToRow(this);
										}, 1000);
									}
									return result;
								};
							}
						};

						// Hook into all existing rows
						grid.grid_rows.forEach((row) => {
							hookRowToggle(row);
						});

						// Function to check and add progress to open rows
						const checkAndAddProgressToOpenRows = () => {
							grid.grid_rows.forEach((row) => {
								const rowIndex = grid.grid_rows ? grid.grid_rows.indexOf(row) : -1;
								const storedKey = rowIndex >= 0 ? getStoredParentKraForRow(measurables, rowIndex) : (row.doc && row.doc.metric_name);
								if (row.doc && storedKey && kraProgressMap[storedKey]) {
									// Find row element
									let $rowEl = null;
									if (row.row) {
										$rowEl = $(row.row);
									} else if (row.doc && row.doc.idx) {
										$rowEl = grid.wrapper.find(`[data-idx="${row.doc.idx}"]`);
									}

									if ($rowEl && $rowEl.length && $rowEl.hasClass('grid-row-open')) {
										// Check if progress info already exists
										if (!$rowEl.find('.child-kra-progress-info').length) {
											console.log('Found open row without progress, adding:', row.doc.metric_name);
											addProgressToRow(row);
										}
									}
								}
							});
						};

						// Use MutationObserver to watch for when rows open (with throttling)
						let checkTimeout = null;
						const throttledCheck = () => {
							clearTimeout(checkTimeout);
							checkTimeout = setTimeout(() => {
								checkAndAddProgressToOpenRows();
							}, 500);
						};

						if (grid.wrapper && grid.wrapper.length) {
							const observer = new MutationObserver((mutations) => {
								let shouldCheck = false;
								mutations.forEach((mutation) => {
									if (mutation.type === 'attributes' && mutation.attributeName === 'class') {
										const target = $(mutation.target);
										if (target.hasClass('grid-row-open')) {
											shouldCheck = true;
										}
									} else if (mutation.type === 'childList') {
										shouldCheck = true;
									}
								});
								if (shouldCheck) {
									throttledCheck();
								}
							});

							observer.observe(grid.wrapper[0], {
								childList: true,
								subtree: true,
								attributes: true,
								attributeFilter: ['class']
							});
						}

						// Also check periodically as backup
						setInterval(checkAndAddProgressToOpenRows, 2000);

						// Also listen for new rows that might be added later
						const originalAddNewRow = grid.add_new_row;
						if (originalAddNewRow) {
							grid.add_new_row = function(idx, callback, show, copy_doc, go_to_last_page, go_to_first_page) {
								const result = originalAddNewRow.apply(this, arguments);
								// After new row is added, hook into its toggle_view if it opens
								setTimeout(() => {
									if (this.grid_rows && this.grid_rows.length > 0) {
										const lastRow = this.grid_rows[this.grid_rows.length - 1];
										if (lastRow && lastRow.toggle_view && !lastRow._kraProgressHooked) {
											lastRow._kraProgressHooked = true;
											const originalToggle = lastRow.toggle_view;
											lastRow.toggle_view = function(show, callback) {
												const toggleResult = originalToggle.apply(this, arguments);
												if (show) {
													setTimeout(() => {
														addProgressToRow(this);
													}, 800);
												}
												return toggleResult;
											};
										}
									}
								}, 100);
								return result;
							};
						}
					} else {
						console.log('Grid not found');
					}
				}, 800);
			} else {
				console.log('No child KRA progress data returned');
			}
		}
	});
}

function getProgressColor(progress) {
	if (progress >= 100) return '#27ae60';
	if (progress >= 70) return '#3498db';
	if (progress >= 40) return '#f39c12';
	return '#e74c3c';
}
