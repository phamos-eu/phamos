// OKR pop-ups for every Desk page. Load it with frappe.require("okr_dialogs.bundle.js").

frappe.provide("phamos.okr");

// Create Child OKR (#2390): asks for the Parent KR, then opens the new OKR.
// The OKR form fills the title from the Parent KR (set_title_from_parent_kr in okr.js).
phamos.okr.create_child_okr = async function (okr) {
	const { message } = await frappe.call({
		method: "phamos.okr_addon.doctype.okr.okr.get_child_okr_options",
		type: "GET",
		args: { okr },
	});
	if (message.problem) {
		frappe.msgprint({
			title: __("Parent OKR"),
			message: message.problem,
			indicator: "orange",
		});
		return;
	}
	if (!message.parent_krs.length) {
		open_child_okr(okr);
		return;
	}
	show_parent_kr_dialog(okr, message.parent_krs);
};

function show_parent_kr_dialog(okr, parent_krs) {
	const dialog = new frappe.ui.Dialog({
		title: __("Create Child OKR"),
		fields: [
			{
				fieldname: "parent_kr",
				fieldtype: "Select",
				label: __("Parent KR"),
				// Select writes its labels as HTML
				options: [
					...parent_krs.map(({ value, label }) => ({
						value,
						label: frappe.utils.escape_html(label),
					})),
					{ value: "", label: __("No Parent KR") },
				],
				default: parent_krs[0].value,
			},
		],
		primary_action_label: __("Create"),
		primary_action({ parent_kr }) {
			dialog.hide();
			open_child_okr(okr, parent_kr);
		},
	});
	dialog.show();
}

// Not frappe.new_doc: it checks each link of the new document, and that clears a Parent KR such as
// "Company KR||1" (row 2 of the parent). A copied document skips the same check (frm.copy_doc).
async function open_child_okr(okr, parent_kr) {
	await frappe.model.with_doctype("OKR");
	const doc = frappe.model.get_new_doc("OKR", null, null, true);
	Object.assign(doc, { parent_okr: okr, parent_kra: parent_kr || "", __run_link_triggers: 0 });
	frappe.set_route("Form", "OKR", doc.name);
}

// Status Update (#2365): one row per key result with its current value, confidence, ref link and note.
// The server writes one comment with a line per changed key result (check_in in okr.py).
// A calculated row shows the % and confidence of its child OKRs, read-only.
// The OKR form and the OKR Review page open it (#2392); on_saved runs after the save.
phamos.okr.open_status_update = async function (okr, on_saved) {
	const { message: rows } = await frappe.call({
		method: "phamos.okr_addon.doctype.okr.okr.get_status_update_rows",
		args: { okr },
		type: "GET",
	});
	if (!rows.length) {
		frappe.msgprint(__("Add key results to this OKR before you post a status update."));
		return;
	}
	const dialog = new frappe.ui.Dialog({
		title: __("Status Update"),
		size: "extra-large",
		fields: [{ fieldname: "rows_html", fieldtype: "HTML" }],
		primary_action_label: __("Save"),
		primary_action() {
			frappe
				.call({
					method: "phamos.okr_addon.doctype.okr.okr.check_in",
					args: { okr, rows: read_status_update_rows(dialog) },
					freeze: true,
				})
				.then(() => {
					dialog.hide();
					on_saved?.();
				});
		},
	});
	const $wrapper = dialog.fields_dict.rows_html.$wrapper;
	$wrapper.html(status_update_table(rows));
	const grow_notes = bind_status_update_table($wrapper, rows);
	dialog.$wrapper.one("shown.bs.modal", grow_notes);
	dialog.show();
};

// Inline: the plain Float format wraps each number in a block of its own.
const su_number = (value) => frappe.format(value, { fieldtype: "Float" }, { inline: true });
const su_escape = (value) => frappe.utils.escape_html(value || "");

function status_update_table(rows) {
	const date = (value) => (value ? frappe.datetime.str_to_user(value) : "–");
	const body = rows
		.map((row) => {
			const head = `
				<td>${key_result_title(row)}</td>
				<td><span class="text-nowrap">${su_number(row.baseline_value)}</span> →
					<span class="text-nowrap">${su_number(row.committed_target)}</span></td>
				<td class="text-nowrap">${date(row.target_date)}<br>
					<span class="text-muted">${date(row.last_check_in)}</span></td>`;
			if (row.calculated)
				return `<tr class="text-muted">${head}${status_update_cells(row)}</tr>`;
			return `<tr data-name="${su_escape(row.name)}">${head}${status_update_cells(
				row
			)}</tr>`;
		})
		.join("");
	return `${STATUS_UPDATE_STYLE}
		<table class="table table-bordered table-sm okr-su">
		<colgroup><col style="width:18%"><col style="width:11%"><col style="width:12%">
			<col style="width:10%"><col style="width:10%"><col style="width:22%"><col style="width:17%"></colgroup>
		<thead><tr>
			<th>${__("Key Result")}</th><th>${__("Baseline → Target")}</th>
			<th>${__("Target Date")}<br><span class="text-muted">${__("Last Check-in")}</span></th>
			<th>${__("Current Value")}</th><th>${__("Confidence")} %</th>
			<th>${__("Note")}</th><th>${__("Ref Link")}</th>
		</tr></thead>
		<tbody>${body}</tbody></table>`;
}

const STATUS_UPDATE_STYLE = `<style>
		.okr-su { table-layout: fixed; }
		.okr-su td { vertical-align: top; }
		.okr-su .okr-su-title { font-weight: 600; }
		.okr-su .okr-su-result { font-size: var(--text-sm); white-space: pre-line; overflow-wrap: anywhere; }
		.okr-su .okr-su-percent { font-size: var(--text-xs); margin-top: 2px; }
		.okr-su .okr-su-link { font-size: var(--text-xs); margin-top: 2px; overflow-wrap: anywhere; }
		.okr-su .okr-su-link a { text-decoration: underline; }
		.okr-su textarea { resize: vertical; min-height: 48px; overflow: hidden; }
	</style>`;

// The KR title with its Measurable Result below, read-only: a status update does not change what was
// agreed (#2452). The Review tab uses it too.
function key_result_title(row) {
	const result = row.measurable_result
		? `<div class="okr-su-result text-muted">${su_escape(row.measurable_result)}</div>`
		: "";
	return `<div class="okr-su-title">${su_escape(row.title)}</div>${result}`;
}

// The four cells Current Value, Confidence, Note and Ref Link of a key result row: inputs, or text
// for a calculated row. The OKR Review's Review tab (#2363) uses them too, with the target after the %
// and read_only for a row the user may not check in.
function status_update_cells(row, { target = false, read_only = false } = {}) {
	const percent = Math.round(row.percent_complete || 0);
	const of_target = target ? ` · ${__("Target {0}", [su_number(row.committed_target)])}` : "";
	const percent_line = `<div class="okr-su-percent text-muted"><span class="okr-su-pct">${percent} %</span>${of_target}</div>`;
	if (row.calculated) {
		return `<td>${percent} %</td>
			<td>${su_number(row.confidence)} %</td>
			<td><i>${__("Calculated from the child OKRs")}</i></td>
			<td class="okr-su-link">${ref_link_html(row.ref_link) || su_escape(row.ref_link)}</td>`;
	}
	if (read_only) {
		return `<td>${su_number(row.current_value)}${percent_line}</td>
			<td>${su_number(row.confidence)} %</td>
			<td>${su_escape(row.notes)}</td>
			<td class="okr-su-link">${ref_link_html(row.ref_link) || su_escape(row.ref_link)}</td>`;
	}
	return `<td><input type="number" step="any" class="form-control input-xs" data-field="current_value"
			value="${row.current_value ?? ""}">
			${percent_line}</td>
		<td><input type="number" min="1" max="100" class="form-control input-xs" data-field="confidence"
			value="${row.confidence || ""}"></td>
		<td><textarea rows="2" class="form-control input-xs" data-field="notes">${su_escape(
			row.notes
		)}</textarea></td>
		<td><input type="text" maxlength="1000" class="form-control input-xs" data-field="ref_link"
			value="${su_escape(row.ref_link)}">
			<div class="okr-su-link">${ref_link_html(row.ref_link, __("Open link"))}</div></td>`;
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
		$tr.find(".okr-su-pct").text(`${key_result_percent(row, e.target.value)} %`);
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
		.map(read_status_update_row);
}

// One row for check_in in okr.py
function read_status_update_row(tr) {
	const value = (field) => $(tr).find(`[data-field="${field}"]`).val();
	return {
		name: tr.dataset.name,
		current_value: value("current_value"),
		confidence: value("confidence"),
		ref_link: value("ref_link"),
		notes: value("notes"),
	};
}

// For the Review tab of the OKR Review page (#2363): the same cells, rules and row reading.
Object.assign(phamos.okr, {
	status_update_style: STATUS_UPDATE_STYLE,
	key_result_title,
	status_update_cells,
	bind_status_update_table,
	read_status_update_row,
	ref_link_html,
});
