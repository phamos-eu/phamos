// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

function _mis_format_project_hours_project(value, df, options, doc) {
	if (!value) return "";
	const label = doc && doc.project_title ? `${value} - ${doc.project_title}` : value;
	const href = `/app/project/${encodeURIComponent(value)}`;
	return `<a href="${href}">${frappe.utils.escape_html(label)}</a>`;
}

function _mis_set_project_hours_formatter() {
	const df = frappe.meta.get_docfield("Project Hours", "project");
	if (df) df.formatter = _mis_format_project_hours_project;
}

function _mis_hint_reload_timesheets(frm) {
	if (frm.is_new() || cint(frm.doc.docstatus) !== 0) {
		return;
	}
	frappe.show_alert({
		message: __("Save to reload the Timesheets table for the selected month and year."),
		indicator: "blue",
	});
}


function _mis_setup_status_buttons(frm) {
	if (!frm.has_perm("submit")) return;
	if (frm.doc.status === "Closed") {
		frm.add_custom_button(__("Re-open"), function() {
			frappe.call({
				method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.set_mis_open_status",
				args: { docname: frm.doc.name, closed: 0 },
				freeze: true,
				callback: function() { frm.reload_doc(); },
			});
		}, __("Status"));
	} else {
		frm.add_custom_button(__("Close"), function() {
			frappe.confirm(
				__("Close this Monthly Implementation Summary? It will be excluded from Sales Order / Delivery Note update logic until re-opened."),
				function() {
					frappe.call({
						method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.set_mis_open_status",
						args: { docname: frm.doc.name, closed: 1 },
						freeze: true,
						callback: function() { frm.reload_doc(); },
					});
				}
			);
		}, __("Status"));
	}
}

// ── DN creation ─────────────────────────────────────────────────────────────

function _mis_run_create_dn_allocation(frm, allocations, submit_after_create, project) {
	const non_zero = allocations.filter(a => (a.items || []).length);
	if (!non_zero.length) {
		frappe.show_alert({ message: __("No hours were allocated to any Sales Order."), indicator: "orange" });
		return Promise.resolve();
	}
	return new Promise(function(resolve) {
		frappe.call({
			method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.create_dns_from_allocations",
			args: { docname: frm.doc.name, project: project, allocations: non_zero },
			freeze: true,
			freeze_message: __("Creating Delivery Note(s)..."),
			callback: function(r) {
				if (r.exc) {
					frappe.msgprint({ title: __("Error"), message: r.exc[0] || __("Failed to create Delivery Note(s)."), indicator: "red" });
					resolve();
					return;
				}
				const created = (r.message && r.message.created) || [];
				created.forEach(dn => frappe.show_alert({ message: __("Created {0}", [dn]), indicator: "green" }));
				if (submit_after_create && created.length) {
					frappe.call({
						method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.submit_delivery_notes_in_mis",
						args: { docname: frm.doc.name, delivery_notes: created },
						freeze: true,
						freeze_message: __("Submitting Delivery Note(s)..."),
						callback: function(sr) {
							const d = sr.message || {};
							if (d.failed_details && d.failed_details.length) {
								frappe.msgprint({
									title: __("Some submissions failed"),
									indicator: "orange",
									message: d.failed_details
										.map(item => `${_mis_escape(item.delivery_note || "")} : ${_mis_escape(item.error || "")}`)
										.join("<br>"),
								});
							}
							frm.reload_doc();
							resolve();
						}
					});
					return;
				}
				frm.reload_doc();
				resolve();
			}
		});
	});
}

// ── SI creation ─────────────────────────────────────────────────────────────

function _mis_run_create_si(frm, delivery_notes, submit_after_create) {
	const created = [];
	let promise = Promise.resolve();
	delivery_notes.forEach(function(dn) {
		promise = promise.then(function() {
			return new Promise(function(resolve) {
				frappe.call({
					method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.create_sales_invoice_from_mis",
					args: { docname: frm.doc.name, delivery_note: dn },
					freeze: true,
					freeze_message: __("Creating Sales Invoice for {0}...", [dn]),
					callback: function(r) {
						if (r.exc) {
							frappe.msgprint({ title: __("Error for {0}", [dn]), message: r.exc[0] || __("Failed."), indicator: "red" });
						} else if (r.message && r.message.sales_invoice) {
							created.push(r.message.sales_invoice);
							frappe.show_alert({ message: __("Created {0}", [r.message.sales_invoice]), indicator: "green" });
						}
						resolve();
					}
				});
			});
		});
	});
	return promise
		.then(function() {
			if (!submit_after_create || !created.length) return;
			return new Promise(function(resolve) {
				frappe.call({
					method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.submit_sales_invoices_in_mis",
					args: { docname: frm.doc.name, sales_invoices: created },
					freeze: true,
					freeze_message: __("Submitting Sales Invoice(s)..."),
					callback: function(r) {
						const d = r.message || {};
						if (d.failed_details && d.failed_details.length) {
							frappe.msgprint({
								title: __("Some submissions failed"),
								indicator: "orange",
								message: d.failed_details
									.map(item => `${_mis_escape(item.sales_invoice || "")} : ${_mis_escape(item.error || "")}`)
									.join("<br>"),
							});
						}
						resolve();
					}
				});
			});
		})
		.then(function() { frm.reload_doc(); });
}

// One dialog row per open Sales Order line (#2290): hours come pre-filled top to bottom,
// the user can move them between lines and go above a line's open qty.
// A line sold in another time unit (days, #2412) shows its open hours and open quantity side by side,
// and what the typed hours become on the Delivery Note in the line's own unit.
function _mis_line_allocation_rows(so_rows) {
	const out = [];
	so_rows.forEach(so => {
		(so.items || []).forEach(item => {
			const row = {
				sales_order: so.sales_order,
				so_detail: item.so_detail,
				item_code: item.item_code,
				item_name: (item.item_name || item.item_code)
					+ (item.counts_as_hours ? "" : ` · ${__("not hours")}`),
				uom: item.uom || "",
				counts_as_hours: cint(item.counts_as_hours),
				hours_factor: flt(item.hours_factor),
				remaining_qty: flt(item.remaining_qty, 3),
				remaining_hours: flt(item.remaining_hours, 2),
				hours: flt(item.allocated_hours || 0, 2),
			};
			row.open_text = _mis_open_text(row);
			row.dn_qty_text = _mis_dn_qty_text(row);
			out.push(row);
		});
	});
	return out;
}

// Up to `precision` decimals, without trailing zeros: "1.55 Arbeitstag", not "1.550 Arbeitstag"
function _mis_qty_text(qty, uom, precision) {
	const value = flt(qty, precision);
	const decimals = (String(value).split(".")[1] || "").length;
	return `${format_number(value, null, decimals)} ${_mis_escape(__(uom || ""))}`.trim();
}

// "56 h · 7 Arbeitstag" on a day line, "4 h" on an hour line, "3 Nos" on a line that is no time
function _mis_open_text(row) {
	if (!row.counts_as_hours) return _mis_qty_text(row.remaining_qty, row.uom, 3);
	const hours = _mis_qty_text(row.remaining_hours, "h", 2);
	return row.hours_factor === 1 ? hours : `${hours} · ${_mis_qty_text(row.remaining_qty, row.uom, 3)}`;
}

// The quantity the Delivery Note line gets, in the line's unit: hours ÷ hours per unit (#2412)
function _mis_dn_qty_text(row) {
	const hours = flt(row.hours);
	const qty = row.counts_as_hours && row.hours_factor ? flt(hours / row.hours_factor, 3) : hours;
	return qty > 0 ? _mis_qty_text(qty, row.uom, 3) : "";
}

function _mis_allocations_from_line_rows(rows) {
	const by_so = {};
	const order = [];
	rows.forEach(row => {
		const hours = flt(row.hours, 2);
		if (!row.sales_order || !row.so_detail || hours <= 0) return;
		if (!by_so[row.sales_order]) {
			by_so[row.sales_order] = [];
			order.push(row.sales_order);
		}
		by_so[row.sales_order].push({ so_detail: row.so_detail, hours });
	});
	return order.map(so => ({ sales_order: so, items: by_so[so] }));
}

// Tab, Arrow Up and Arrow Down take Frappe's grid to another row on keydown, before the browser reports the
// typed value as changed. In a dialog the grid then redraws the old value over it, and the input is lost.
// So report the change first. Only for a cell that was typed in: reading back a cell that was only passed
// through would round its value to the digits shown.
function _mis_keep_typed_value_on_row_change(grid) {
	const wrapper = grid.wrapper.get(0);
	let typed = null;
	wrapper.addEventListener("input", (e) => { typed = e.target; }, true);
	wrapper.addEventListener("change", () => { typed = null; }, true);
	wrapper.addEventListener("keydown", (e) => {
		if (typed !== e.target || !["Tab", "ArrowUp", "ArrowDown"].includes(e.key)) return;
		typed.dispatchEvent(new Event("change", { bubbles: true }));
	}, true);
}

function _mis_load_dn_allocation_rows(frm, dialog, project, state) {
	if (!project) return;
	// The Link field fires onchange again on blur with the same value: keep the user's hour edits.
	if (dialog.__mis_state && dialog.__mis_state.project === project) return;
	frappe.call({
		method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.get_dn_allocation_preview",
		args: { docname: frm.doc.name, project: project, sales_orders: null },
		freeze: true,
		callback: function(r) {
			const data = r.message || {};
			const rows = data.rows || [];
			const pool = flt(data.remaining_hours);

			state.draft_hours_by_so = {};
			rows.forEach(row => { state.draft_hours_by_so[row.sales_order] = flt(row.existing_draft_hours); });
			dialog.__mis_state = { project, pool };

			state.rows_data.length = 0;
			_mis_line_allocation_rows(rows).forEach(row => state.rows_data.push(row));
			dialog.fields_dict.allocations.grid.refresh();

			// Two different figures (#1639): this MIS's billable hours not yet delivered vs. hours still open on the Sales Orders
			const so_open = state.rows_data
				.filter(row => row.counts_as_hours)
				.reduce((s, row) => s + Math.max(flt(row.remaining_hours), 0), 0);
			dialog.get_field("pool_html").$wrapper.html(
				`<div class="small text-muted">${__("Billable hours to deliver (this MIS)")}: <strong>${_mis_number(pool)}</strong></div>
				<div class="small text-muted">${__("Open hours on Sales Orders (total)")}: <strong>${_mis_number(so_open)}</strong></div>`
			);
		}
	});
}

function _mis_show_create_dn_dialog(frm) {
	frappe.call({
		method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.get_dn_allocation_project_summary",
		args: { docname: frm.doc.name, timesheets: null },
		freeze: true,
		callback: function(r) {
			const projects = (r.message && r.message.rows) || [];
			if (!projects.length) {
				frappe.show_alert({ message: __("No Project hours available for delivery."), indicator: "orange" });
				return;
			}

			const state = {
				rows_data: [],
				draft_hours_by_so: {},
			};

			const dialog = new frappe.ui.Dialog({
				title: __("Create Delivery Note(s)"),
				// extra-large: "Open on SO" and "On Delivery Note" show hours and days without cutting them off
				size: "extra-large",
				fields: [
					{
						fieldname: "project",
						fieldtype: "Link",
						options: "Project",
						label: __("Project"),
						reqd: 1,
						get_query: () => ({ filters: { name: ["in", projects.map(p => p.project)] } }),
						onchange: function() {
							_mis_load_dn_allocation_rows(frm, dialog, this.value, state);
						},
					},
					{ fieldname: "pool_html", fieldtype: "HTML" },
					{
						fieldname: "allocations",
						fieldtype: "Table",
						label: __("Sales Order Lines"),
						description: __("Every line of the Sales Orders, also delivered ones. Lines with 0 are left out. A line can get more than it has open. Enter hours: a line sold in days gets them as days on the Delivery Note. Only lines in hours or days count against the billable hours to deliver."),
						cannot_add_rows: true,
						cannot_delete_rows: true,
						in_place_edit: true,
						data: state.rows_data,
						get_data: () => state.rows_data,
						fields: [
							{ fieldname: "sales_order", fieldtype: "Link", options: "Sales Order", label: __("Sales Order"), in_list_view: 1, read_only: 1, columns: 1 },
							{ fieldname: "so_detail", fieldtype: "Data", label: __("Sales Order Item"), hidden: 1 },
							{ fieldname: "item_name", fieldtype: "Data", label: __("Item"), in_list_view: 1, read_only: 1, columns: 2 },
							{ fieldname: "open_text", fieldtype: "Data", label: __("Open on SO"), in_list_view: 1, read_only: 1, columns: 3 },
							{
								fieldname: "hours", fieldtype: "Float", label: __("Hours to Deliver"), in_list_view: 1, precision: 2, columns: 2,
								// Show at once what the hours become on the Delivery Note (#2412). Frappe keeps one
								// change handler per grid column, bound to the first row edited, so `this.doc` can be
								// another row: refresh every row, the value is already in the row's data.
								onchange: function() {
									const grid = dialog.fields_dict.allocations.grid;
									state.rows_data.forEach(row => { row.dn_qty_text = _mis_dn_qty_text(row); });
									(grid.grid_rows || []).forEach(grid_row => grid_row.refresh_field("dn_qty_text"));
								},
							},
							{ fieldname: "dn_qty_text", fieldtype: "Data", label: __("On Delivery Note"), in_list_view: 1, read_only: 1, columns: 2 },
						],
					},
					{
						fieldname: "submit_after_create",
						fieldtype: "Check",
						label: __("Submit Delivery Note(s) after creation"),
						default: 0,
					},
				],
				primary_action_label: __("Create"),
				primary_action: function() {
					const dstate = dialog.__mis_state;
					if (!dstate || !dstate.project) {
						frappe.show_alert({ message: __("Select a Project first."), indicator: "orange" });
						return;
					}
					if (state.rows_data.some(row => flt(row.hours) < 0)) {
						frappe.show_alert({ message: __("Hours cannot be negative."), indicator: "orange" });
						return;
					}
					const allocations = _mis_allocations_from_line_rows(state.rows_data);
					// Only lines in hours use up the billable hours to deliver (#2290)
					const total = flt(state.rows_data
						.filter(row => row.counts_as_hours && flt(row.hours) > 0)
						.reduce((s, row) => s + flt(row.hours), 0), 2);
					if (total > dstate.pool + 0.0001) {
						frappe.show_alert({
							message: __("Hours to Deliver ({0}) are more than the billable hours to deliver of this MIS ({1}).", [_mis_number(total), _mis_number(dstate.pool)]),
							indicator: "orange",
						});
						return;
					}
					if (!allocations.length) {
						frappe.show_alert({ message: __("Assign hours to at least one Sales Order line."), indicator: "orange" });
						return;
					}

					const draft_conflicts = allocations
						.map(a => a.sales_order)
						.filter(so => flt(state.draft_hours_by_so[so]) > 0)
						.map(so => ({ sales_order: so, draft_hrs: flt(state.draft_hours_by_so[so]) }));

					const proceed = function() {
						dialog.hide();
						_mis_run_create_dn_allocation(frm, allocations, dialog.get_value("submit_after_create"), dstate.project);
					};

					if (draft_conflicts.length) {
						const list = draft_conflicts
							.map(c => __("{0} (existing draft: {1} hrs)", [c.sales_order, _mis_number(c.draft_hrs)]))
							.join(", ");
						frappe.confirm(
							__("Draft Delivery Note(s) already exist for: {0}. Create new Delivery Note(s) anyway?", [list]),
							proceed
						);
						return;
					}

					proceed();
				},
			});

			_mis_keep_typed_value_on_row_change(dialog.fields_dict.allocations.grid);
			dialog.show();
			dialog.set_value("project", projects[0].project);
		}
	});
}

// ── Deliveries & Invoices (read-only, #1987) ────────────────────────────────
// The Delivery Notes and Sales Invoices point at the MIS; the MIS keeps no link to them.
// The overview is read on every refresh and nothing of it is stored on the MIS.

function _mis_dn_to_bill(frm) {
	return ((frm.__mis_deliveries && frm.__mis_deliveries.rows) || []).filter(
		r => r.delivery_note && r.status === "To Bill"
	);
}

function _mis_link(doctype, name) {
	if (!name) return "";
	const route = frappe.router.slug(doctype);
	return `<a href="/app/${route}/${encodeURIComponent(name)}">${_mis_escape(name)}</a>`;
}

function _mis_status_pill(status) {
	if (!status) return "";
	const colour = {
		"Draft": "gray", "To Bill": "orange", "Completed": "green", "Paid": "green",
		"Cancelled": "red", "Overdue": "red", "Unpaid": "orange", "Closed": "green",
		"Return Issued": "gray", "Credit Note Issued": "gray", "Return": "gray",
	}[status] || "blue";
	return `<span class="indicator-pill ${colour}">${_mis_escape(__(status))}</span>`;
}

function _mis_render_deliveries(frm) {
	const field = frm.fields_dict.deliveries_html;
	if (!field) return;
	const data = frm.__mis_deliveries;
	if (!data) {
		field.$wrapper.html("");
		return;
	}
	if (!data.rows.length) {
		field.$wrapper.html(`<div class="text-muted small">${__("No Delivery Notes yet.")}</div>`);
		return;
	}
	const rows = data.rows.map(r => {
		const cancelled = cint(r.docstatus) === 2;
		const invoices = (r.sales_invoices || [])
			.map(si => `${_mis_link("Sales Invoice", si.sales_invoice)} ${_mis_status_pill(si.status)}`)
			.join("<br>") || "—";
		return `<tr${cancelled ? ' class="text-muted"' : ""}>
			<td${cancelled ? ' style="text-decoration:line-through;"' : ""}>${_mis_link("Delivery Note", r.delivery_note)}</td>
			<td>${_mis_link("Sales Order", r.sales_order)}</td>
			<td>${_mis_escape(r.project || "")}</td>
			<td class="text-right">${_mis_number(r.hours)}</td>
			<td>${_mis_status_pill(r.status)}</td>
			<td class="text-right">${_mis_escape(format_currency(r.grand_total))}</td>
			<td>${invoices}</td>
		</tr>`;
	}).join("");
	field.$wrapper.html(`
		<div class="table-responsive"><table class="table table-bordered" style="margin-bottom:6px;">
			<thead><tr>
				<th>${__("Delivery Note")}</th>
				<th>${__("Sales Order")}</th>
				<th>${__("Project")}</th>
				<th class="text-right">${__("Hours")}</th>
				<th>${__("Status")}</th>
				<th class="text-right">${__("Grand Total")}</th>
				<th>${__("Sales Invoice")}</th>
			</tr></thead>
			<tbody>${rows}</tbody>
		</table></div>
		<div class="text-muted small">
			${__("Delivered {0} h of {1} h billable", [_mis_number(data.delivered_hours), _mis_number(data.billable_hours)])}
			&nbsp;·&nbsp;
			${__("Not yet invoiced {0} h", [_mis_number(data.not_invoiced_hours)])}
		</div>
	`);
}

function _mis_load_deliveries(frm) {
	if (frm.is_new()) {
		frm.__mis_deliveries = null;
		_mis_render_deliveries(frm);
		return Promise.resolve();
	}
	return frappe.call({
		method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.get_deliveries_overview",
		args: { docname: frm.doc.name },
	}).then(r => {
		frm.__mis_deliveries = r.message || { rows: [] };
		_mis_render_deliveries(frm);
	});
}

function _mis_show_create_si_dialog(frm) {
	const eligible = _mis_dn_to_bill(frm);
	if (!eligible.length) {
		frappe.show_alert({ message: __("No Delivery Notes available for invoicing."), indicator: "orange" });
		return;
	}

	const rows_html = eligible.map(r => `
		<tr>
			<td style="width:36px; text-align:center;">
				<input type="checkbox" class="mis-si-dn-check" data-dn="${_mis_escape(r.delivery_note)}" checked>
			</td>
			<td><a href="/app/delivery-note/${encodeURIComponent(r.delivery_note || "")}" target="_blank">${_mis_escape(r.delivery_note)}</a></td>
			<td>${_mis_escape(r.sales_order || "")}</td>
			<td style="text-align:right;">${_mis_number(r.grand_total)}</td>
		</tr>
	`).join("");

	const dialog = new frappe.ui.Dialog({
		title: __("Create Sales Invoice"),
		fields: [
			{ fieldname: "dn_list_html", fieldtype: "HTML" },
			{
				fieldname: "submit_after_create",
				fieldtype: "Check",
				label: __("Submit Sales Invoice(s) after creation"),
				default: 0,
			},
		],
		primary_action_label: __("Create"),
		primary_action: function(values) {
			const selected = [];
			dialog.$wrapper.find(".mis-si-dn-check:checked").each(function() {
				const dn = $(this).attr("data-dn");
				if (dn) selected.push(dn);
			});
			if (!selected.length) {
				frappe.show_alert({ message: __("Select at least one Delivery Note."), indicator: "orange" });
				return;
			}
			dialog.hide();
			_mis_run_create_si(frm, selected, values.submit_after_create);
		},
	});

	dialog.get_field("dn_list_html").$wrapper.html(`
		<table class="table table-bordered table-hover" style="margin-bottom:0;">
			<thead>
				<tr>
					<th style="width:36px;"><input type="checkbox" id="mis-si-select-all" checked></th>
					<th>${__("Delivery Note")}</th>
					<th>${__("Sales Order")}</th>
					<th style="text-align:right;">${__("Grand Total")}</th>
				</tr>
			</thead>
			<tbody>${rows_html}</tbody>
		</table>
	`);

	dialog.$wrapper.on("change", "#mis-si-select-all", function() {
		dialog.$wrapper.find(".mis-si-dn-check").prop("checked", $(this).is(":checked"));
	});

	dialog.show();
}


function _mis_is_timesheet_pending(row) {
	if (!row) return false;
	if (Object.prototype.hasOwnProperty.call(row, "is_pending")) {
		return cint(row.is_pending) === 1;
	}
	if (cint(row.docstatus) === 2) return false;
	if (cint(row.docstatus) === 1) return false;
	const workflow_state = (row.workflow_state || "").toLowerCase();
	const status = (row.status || "").toLowerCase();
	if (["approved", "submitted", "completed", "billed"].includes(workflow_state)) {
		return false;
	}
	if (["submitted", "completed", "billed"].includes(status)) {
		return false;
	}
	return true;
}

function _mis_escape(value) {
	return frappe.utils.escape_html(value || "");
}

function _mis_number(value) {
	return _mis_escape(format_number(flt(value || 0), null, 2));
}

function _mis_get_selected_timesheets(dialog) {
	return dialog.fields_dict.timesheet_approval.grid
		.get_selected_children()
		.map((row) => row.timesheet)
		.filter((name, i, names) => name && names.indexOf(name) === i);
}

// A Timesheet with logs on several projects has one row per project (#2275)
function _mis_ts_row_key(row) {
	return `${row.timesheet}::${row.project || ""}`;
}

function _mis_get_billable_updates(dialog) {
	const originals = dialog.__mis_ts_original_billable || {};
	return dialog.__mis_ts_rows
		.filter((row) => row.timesheet && Math.abs(flt(row.billable_hours) - flt(originals[_mis_ts_row_key(row)])) >= 0.0001)
		.map((row) => ({ timesheet: row.timesheet, project: row.project || null, billable_hours: flt(row.billable_hours) }));
}

function _mis_save_billable_changes(frm, dialog) {
	const rows = _mis_get_billable_updates(dialog);
	if (!rows.length) {
		frappe.show_alert({
			message: __("No billable changes to save."),
			indicator: "blue",
		});
		return Promise.resolve();
	}

	return frappe.call({
		method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.save_timesheet_billable_in_mis",
		args: {
			docname: frm.doc.name,
			rows,
		},
		freeze: true,
		freeze_message: __("Saving billable hours..."),
	}).then((r) => {
		const data = (r && r.message) || {};
		const updated_names = Array.isArray(data.updated_timesheets) ? data.updated_timesheets : [];
		frappe.show_alert({
			message: updated_names.length
				? __("Saved: {0} ({1}), Failed: {2}", [
					cint(data.updated || 0),
					updated_names.join(", "),
					cint(data.failed || 0),
				])
				: __("Saved: {0}, Failed: {1}", [cint(data.updated || 0), cint(data.failed || 0)]),
			indicator: cint(data.failed || 0) ? "orange" : "green",
		});

		if (data.failed_details && data.failed_details.length) {
			frappe.msgprint({
				title: __("Some updates failed"),
				indicator: "orange",
				message: data.failed_details
					.map((item) => `${_mis_escape(item.timesheet || "")} : ${_mis_escape(item.error || "")}`)
					.join("<br>"),
			});
		}

		return frm.reload_doc().then(() => _mis_load_timesheet_approval_rows(frm, dialog));
	});
}

function _mis_submit_selected_timesheets(frm, dialog) {
	const selected_timesheets = _mis_get_selected_timesheets(dialog);
	if (!selected_timesheets.length) {
		frappe.show_alert({
			message: __("Select at least one pending timesheet to submit."),
			indicator: "orange",
		});
		return Promise.resolve(false);
	}

	return frappe.call({
		method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.approve_timesheets_in_mis",
		args: {
			docname: frm.doc.name,
			timesheets: selected_timesheets,
		},
		freeze: true,
		freeze_message: __("Submitting selected timesheets..."),
	}).then((r) => {
		const data = (r && r.message) || {};
		frappe.show_alert({
			message: __("Submitted: {0}, Skipped: {1}, Failed: {2}", [
				cint(data.approved || 0),
				cint(data.already_approved || 0),
				cint(data.failed || 0),
			]),
			indicator: cint(data.failed || 0) ? "orange" : "green",
		});

		if (data.failed_details && data.failed_details.length) {
			frappe.msgprint({
				title: __("Some submissions failed"),
				indicator: "orange",
				message: data.failed_details
					.map((item) => `${_mis_escape(item.timesheet || "")} : ${_mis_escape(item.error || "")}`)
					.join("<br>"),
			});
		}

		return frm.reload_doc().then(() => true);
	});
}
function _mis_fit_ts_column_widths(grid) {
	const shown = grid.docfields.filter((df) => cint(df.in_list_view));
	shown.forEach((df) => { df.columns = df.default_columns; });
	let total = shown.reduce((sum, df) => sum + df.columns, 0);
	// The grid drops columns once widths add up to more than 10
	while (total > 10) {
		const widest = shown.reduce((a, b) => (b.columns > a.columns ? b : a));
		if (widest.columns <= 1) break;
		widest.columns -= 1;
		total -= 1;
	}
}

function _mis_setup_ts_column_picker(grid) {
	grid.docfields.forEach((df) => { df.default_columns = df.columns; });
	const open_picker = () => {
		const picker = new frappe.ui.Dialog({
			title: __("Pick Columns"),
			fields: [{
				fieldname: "columns",
				fieldtype: "MultiCheck",
				columns: 2,
				options: grid.docfields.map((df) => ({
					label: df.label,
					value: df.fieldname,
					checked: cint(df.in_list_view),
				})),
			}],
			primary_action_label: __("Update"),
			primary_action: (values) => {
				const chosen = values.columns || [];
				if (!chosen.length) return;
				grid.docfields.forEach((df) => { df.in_list_view = chosen.includes(df.fieldname) ? 1 : 0; });
				_mis_fit_ts_column_widths(grid);
				grid.reset_grid();
				picker.hide();
			},
		});
		picker.show();
	};

	// The native gear cell is empty for grids outside a form, so the gear is placed in it after each header build
	const make_head = grid.make_head.bind(grid);
	grid.make_head = function () {
		make_head();
		const $cell = grid.header_row && grid.header_row.configure_columns_button;
		if (!$cell || $cell.children().length) return;
		$cell
			.css({ cursor: "pointer", display: "flex", justifyContent: "center" })
			.attr("title", __("Pick Columns"))
			.html(`<a>${frappe.utils.icon("setting-gear", "sm", "", "filter: opacity(0.5)")}</a>`)
			.on("click", open_picker);
	};
	grid.refresh();
}

function _mis_bind_ts_header_sort(grid, rows) {
	let sort = {};
	grid.wrapper.on("click", ".grid-heading-row .grid-row:not(.filter-row) [data-fieldname]", function () {
		const df = $(this).data("df");
		if (!df) return;
		const direction = sort.fieldname === df.fieldname && sort.direction === "asc" ? "desc" : "asc";
		sort = { fieldname: df.fieldname, direction };
		const factor = direction === "asc" ? 1 : -1;
		const is_number = df.fieldtype === "Float";
		rows.sort((a, b) =>
			factor * (is_number
				? flt(a[df.fieldname]) - flt(b[df.fieldname])
				: String(a[df.fieldname] || "").localeCompare(String(b[df.fieldname] || "")))
		);
		grid.refresh();
	});
}

function _mis_load_timesheet_approval_rows(frm, dialog) {
	return frappe.call({
		method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.get_timesheet_approval_rows",
		args: {
			docname: frm.doc.name,
		},
		freeze: false,
	}).then((r) => {
		const rows = (r && r.message) || [];
		dialog.__mis_ts_original_billable = {};
		rows.forEach((row) => {
			if (row.timesheet) {
				dialog.__mis_ts_original_billable[_mis_ts_row_key(row)] = flt(row.billable_hours);
			}
		});
		dialog.__mis_ts_rows.length = 0;
		rows.sort((a, b) => flt(b.billable_hours) - flt(a.billable_hours));
		rows.forEach((row) => dialog.__mis_ts_rows.push(row));
		dialog.fields_dict.timesheet_approval.grid.refresh();
		_mis_render_ts_totals(dialog);
	});
}

// Totals line under the Timesheet Approval table (#1639); the selected rows get their own sums
function _mis_render_ts_totals(dialog) {
	const sum = (rows, field) => rows.reduce((s, row) => s + flt(row[field]), 0);
	const rows = dialog.__mis_ts_rows;
	const selected = dialog.fields_dict.timesheet_approval.grid.get_selected_children();
	let html = __("Total: {0} hrs · Billable: {1} hrs", [_mis_number(sum(rows, "total_hours")), _mis_number(sum(rows, "billable_hours"))]);
	if (selected.length) {
		html += ` &nbsp;|&nbsp; ${__("Selected ({0}): {1} hrs · Billable: {2} hrs", [
			selected.length, _mis_number(sum(selected, "total_hours")), _mis_number(sum(selected, "billable_hours")),
		])}`;
	}
	dialog.get_field("ts_totals_html").$wrapper.html(`<div class="text-right"><strong>${html}</strong></div>`);
}

function _mis_show_timesheet_approval_dialog(frm) {
	const rows = [];
	const dialog = new frappe.ui.Dialog({
		title: __("Timesheet Approval"),
		size: "extra-large",
		fields: [
			{
				fieldname: "timesheet_approval",
				fieldtype: "Table",
				label: __("Timesheets"),
				description: __("Review and submit pending timesheets for this MIS period."),
				cannot_add_rows: true,
				cannot_delete_rows: true,
				in_place_edit: false,
				data: rows,
				get_data: () => rows,
				fields: [
					{ fieldname: "timesheet", fieldtype: "Link", options: "Timesheet", label: __("Timesheet"), in_list_view: 1, read_only: 1, columns: 1 },
					{ fieldname: "date", fieldtype: "Date", label: __("Date"), in_list_view: 1, read_only: 1, columns: 1 },
					{ fieldname: "employee_name", fieldtype: "Data", label: __("Employee"), in_list_view: 1, read_only: 1, columns: 1 },
					{ fieldname: "project", fieldtype: "Data", label: __("Project"), in_list_view: 1, read_only: 1, columns: 1 },
					{ fieldname: "total_hours", fieldtype: "Float", label: __("Total"), in_list_view: 1, read_only: 1, columns: 1 },
					{ fieldname: "billable_hours", fieldtype: "Float", label: __("Billable"), in_list_view: 1, columns: 1, onchange: () => _mis_render_ts_totals(dialog) },
					{ fieldname: "description", fieldtype: "Data", label: __("Description"), in_list_view: 1, read_only: 1, columns: 4 },
					{ fieldname: "rating", fieldtype: "Data", label: __("Rating"), read_only: 1, columns: 1 },
					{ fieldname: "delivery_note", fieldtype: "Link", options: "Delivery Note", label: __("Delivery Note"), read_only: 1, columns: 2 },
				],
			},
			{ fieldname: "ts_totals_html", fieldtype: "HTML" },
		],
		primary_action_label: __("Save"),
		secondary_action_label: __("Submit"),
		secondary_action: () => {
			_mis_submit_selected_timesheets(frm, dialog).then((ok) => {
				if (ok) dialog.hide();
			});
		},
		primary_action: () => {
			_mis_save_billable_changes(frm, dialog);
		},
	});

	dialog.__mis_ts_rows = rows;
	dialog.__mis_ts_original_billable = {};
	const grid = dialog.fields_dict.timesheet_approval.grid;
	// A grid inside a dialog has no meta; this shows the column search row at any row count
	grid.meta = { editable_grid: 1, rows_threshold_for_grid_search: 1 };
	// Grid cells are one line with a fixed height; wrap the text columns and let each row grow to show them in full
	dialog.$wrapper.addClass("mis-ts-approval");
	// Each open builds a new dialog, so the rules go into <head> once instead of into every dialog
	if (!document.getElementById("mis-ts-approval-style")) $("head").append(`<style id="mis-ts-approval-style">
		.mis-ts-approval .rows .data-row .grid-static-col,
		.mis-ts-approval .rows .data-row .row-index,
		.mis-ts-approval .rows .data-row .row-check {
			height: auto;
			min-height: 38px;
			max-height: none;
		}
		.mis-ts-approval .rows .data-row [data-fieldname="timesheet"] .static-area,
		.mis-ts-approval .rows .data-row [data-fieldname="employee_name"] .static-area,
		.mis-ts-approval .rows .data-row [data-fieldname="description"] .static-area {
			white-space: normal;
			overflow-wrap: anywhere;
		}
	</style>`);
	_mis_bind_ts_header_sort(grid, rows);
	_mis_setup_ts_column_picker(grid);
	_mis_keep_typed_value_on_row_change(grid);
	// Bound after the grid's own handler, so the row's checked state is already set
	grid.wrapper.on("click", ".grid-row-check", () => _mis_render_ts_totals(dialog));
	dialog.show();
	_mis_load_timesheet_approval_rows(frm, dialog);
}

function _mis_maybe_open_timesheet_approval_dialog(frm) {
	if (frm.is_new() || !frm.doc.name) return;

	if (frm.__mis_timesheet_dialog_opened_for === frm.doc.name) return;

	frappe.call({
		method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.get_timesheet_approval_rows",
		args: {
			docname: frm.doc.name,
		},
		freeze: false,
	}).then((r) => {
		const rows = (r && r.message) || [];

		// Only open the dialog when at least one timesheet is pending
		const has_pending_timesheet = rows.some((row) =>
			_mis_is_timesheet_pending(row)
		);

		if (!has_pending_timesheet) {
			return;
		}

		frm.__mis_timesheet_dialog_opened_for = frm.doc.name;

		setTimeout(() => {
			_mis_show_timesheet_approval_dialog(frm);
		}, 250);
	});
}

// ── Sales Order hours banner (#1484) ────────────────────────────────────────
// Read on every refresh; nothing of it is stored on the MIS.

function _mis_runway_label(row) {
	if (row.used_up) return __("used up");
	if (row.runway_days === null || row.runway_days === undefined) return __("no deliveries yet");
	const days = flt(row.runway_days);
	if (days < 56) {
		const weeks = Math.max(1, Math.round(days / 7));
		return weeks === 1 ? __("Estimated time 1 week") : __("Estimated time {0} weeks", [weeks]);
	}
	const months = Math.round(days / 30.44);
	return months === 1 ? __("Estimated time 1 month") : __("Estimated time {0} months", [months]);
}

// One-line strip like the SLA banner on Issue (erpnext set_sla_alert), in the form message area.
// Hours of all deliverable Sales Orders added up; no Sales Order names.
function _mis_render_so_hours(frm, total) {
	$(frm.layout.message).find(".mis-so-hours").closest(".form-message").remove();
	if (!total) return;
	// Own dots: on the blue strip Frappe's "orange" indicator can't be told apart from "red".
	const dot = colour => `<span style="display:inline-block; width:8px; height:8px; border-radius:50%;
		background:${colour}; margin-right:6px; flex:none;"></span>`;
	const cell = (colour, html) =>
		`<div class="col-xs-12 col-sm-6" style="display:flex; align-items:center;">${dot(colour)}<span>${html}</span></div>`;
	const remaining = __("Remaining Hours: {0} / {1} hrs ({2})", [
		_mis_number(total.remaining_hours), _mis_number(total.total_hours), _mis_escape(_mis_runway_label(total)),
	]);
	frm.dashboard.set_headline(
		`<div class="mis-so-hours row" style="margin-right:12px;">
			${cell("#30a66d", __("Delivered Hours: {0} hrs", [_mis_number(total.delivered_hours)]))}
			${cell(total.level === "red" ? "#e03636" : "#f8a14a", remaining)}
		</div>`,
		"blue"
	);
}

function _mis_load_so_hours(frm) {
	// frm is reused when the user moves to another MIS, so a late answer must not paint
	// its banner over a newer document (or over a newer request for the same one).
	const request = (frm._mis_so_hours_request = (frm._mis_so_hours_request || 0) + 1);
	if (frm.is_new()) {
		_mis_render_so_hours(frm, null);
		return;
	}
	const docname = frm.doc.name;
	frappe.call({
		method: "phamos.phamos.doctype.monthly_implementation_summary.monthly_implementation_summary.get_so_hours_alert",
		args: { docname },
	}).then(r => {
		if (request !== frm._mis_so_hours_request || frm.doc.name !== docname) return;
		_mis_render_so_hours(frm, r.message && r.message.total);
	});
}

frappe.ui.form.on("Monthly Implementation Summary", {
	onload: function(frm) {
		_mis_set_project_hours_formatter();
		// Set year options dynamically: last year, current year, next 2 years
		const currentYear = new Date().getFullYear();
		const years = [
			currentYear - 1,
			currentYear,
			currentYear + 1,
			currentYear + 2
		];
		frm.set_df_property('year', 'options', years.join('\n'));
	},
	month: function (frm) {
		_mis_hint_reload_timesheets(frm);
	},
	year: function (frm) {
		if (typeof frm.doc.year === "number") {
			frm.set_value("year", String(frm.doc.year));
		}
		_mis_hint_reload_timesheets(frm);
	},
	implementation: function (frm) {
		if (frm.is_new()) return;
		frm.save();
	},
	sales_order: function(frm) {
		// field removed — handler kept as no-op for compatibility
	},
	refresh: function(frm) {
		const deliveries_loaded = _mis_load_deliveries(frm);
		_mis_load_so_hours(frm);
		if (frm.is_new()) {
			const d = new Date();
			const months = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
			const defaults = {
				year: String(d.getFullYear()),
				month: months[d.getMonth()],
				delivery_note_item: [],
				timesheets_table: [],
				total_hours: 0,
				billable_hours: 0
			};
			Object.keys(defaults).forEach(k => { frm.set_value(k, defaults[k]); });
			return;
		}
		if (cint(frm.doc.docstatus) === 1 || cint(frm.doc.docstatus) === 0) {
			_mis_setup_status_buttons(frm);
			const not_closed = frm.doc.status !== "Closed";
			const has_deliverable_so = not_closed && (frm.doc.sales_order_status_information || []).some(
				r => r.sales_order && ["To Deliver", "To Deliver and Bill"].includes(r.status)
			);
			if (has_deliverable_so) {
				frm.add_custom_button(__("Delivery Note"), function() {
					_mis_show_create_dn_dialog(frm);
				}, __("Create"));
			}
			deliveries_loaded.then(() => {
				if (not_closed && _mis_dn_to_bill(frm).length) {
					frm.add_custom_button(__("Sales Invoice"), function() {
						_mis_show_create_si_dialog(frm);
					}, __("Create"));
				}
			});
		}
		_mis_maybe_open_timesheet_approval_dialog(frm);
	},
	on_submit: function(frm) {
		frm.reload_doc();
	},
});

function recalculate_totals_from_timesheets(frm) {
	if (!frm.doc.timesheets_table || !frm.doc.timesheets_table.length) return;
	let total_hours = 0;
	let billable_hours = 0;
	frm.doc.timesheets_table.forEach(row => {
		total_hours += flt(row.total_hours);
		billable_hours += flt(row.billable_hours);
	});
	frm.set_value('total_hours', flt(total_hours, 2));
	frm.set_value('billable_hours', flt(billable_hours, 2));
}

frappe.ui.form.on("Timesheets", {
	total_hours: function(frm, cdt, cdn) { recalculate_totals_from_timesheets(frm); },
	billable_hours: function(frm, cdt, cdn) { recalculate_totals_from_timesheets(frm); },
	rows_added: function(frm, cdt, cdn) { recalculate_totals_from_timesheets(frm); },
	rows_removed: function(frm, cdt, cdn) { recalculate_totals_from_timesheets(frm); },
});

// Delivery Note Item embedded in MIS does not load ERPNext TransactionController, so qty/rate do not
// recalculate amount. Mirror standard behaviour: amount = qty * rate; stock_qty = qty * conversion_factor.
function mis_recalculate_dn_item_row(frm, cdt, cdn) {
	if (frm.doc.doctype !== "Monthly Implementation Summary") return;
	var row = locals[cdt][cdn];
	if (!row) return;
	frappe.model.round_floats_in(row, ["qty", "rate", "conversion_factor"]);
	var cf = flt(row.conversion_factor) || 1;
	if (frappe.meta.get_docfield(cdt, "stock_qty")) {
		frappe.model.set_value(cdt, cdn, "stock_qty", flt(flt(row.qty) * cf, precision("stock_qty", row)));
	}
	var amount = flt(flt(row.qty) * flt(row.rate), precision("amount", row));
	frappe.model.set_value(cdt, cdn, "amount", amount);
}

// Fetch Item Name, UOM, UOM Conversion Factor when item_code is selected in MIS delivery_note_item
frappe.ui.form.on("Delivery Note Item", {
	item_code: function(frm, cdt, cdn) {
		if (frm.doc.doctype !== "Monthly Implementation Summary") return;
		var row = frappe.model.get_doc(cdt, cdn);
		if (!row.item_code) return;
		frappe.db.get_value("Item", row.item_code, ["item_name", "stock_uom"], function(r) {
			if (r) {
				frappe.model.set_value(cdt, cdn, "item_name", r.item_name);
				frappe.model.set_value(cdt, cdn, "stock_uom", r.stock_uom);
				frappe.model.set_value(cdt, cdn, "uom", r.stock_uom);
				frappe.model.set_value(cdt, cdn, "conversion_factor", 1);
				mis_recalculate_dn_item_row(frm, cdt, cdn);
			}
		});
	},
	qty: function(frm, cdt, cdn) {
		mis_recalculate_dn_item_row(frm, cdt, cdn);
	},
	rate: function(frm, cdt, cdn) {
		mis_recalculate_dn_item_row(frm, cdt, cdn);
	},
	conversion_factor: function(frm, cdt, cdn) {
		mis_recalculate_dn_item_row(frm, cdt, cdn);
	},
});