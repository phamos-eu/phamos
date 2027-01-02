// Copyright (c) 2026, phamos.eu and contributors
// For license information, please see license.txt

const MAY_BE_UNKNOWN = ["planned_hours_per_week", "number_of_users"];

// Hosting and SLA offer only the Items of the groups set in Configurator Settings (#2245).
frappe.ui.form.on("Implementation Configuration", {
	setup(frm) {
		frm.configurator_groups = {};
		frappe.db
			.get_value("Configurator Settings", null, ["hosting_item_group", "sla_item_group"])
			.then(({ message }) => {
				frm.configurator_groups = message || {};
			});
		frm.set_query("hosting", () => item_query(frm.configurator_groups.hosting_item_group));
		frm.set_query("sla", () => item_query(frm.configurator_groups.sla_item_group));
		for (const fieldname of MAY_BE_UNKNOWN) {
			const field = frm.fields_dict[fieldname];
			if (field) field.format_for_input = number_or_empty;
		}
	},

	// "Save revision" (#2269): a snapshot of the configuration as it is now, e.g. after a clarification call.
	refresh(frm) {
		// the same for users who may only read: there the field shows its formatted value
		for (const fieldname of MAY_BE_UNKNOWN) frm.set_df_property(fieldname, "formatter", number_or_empty);
		if (frm.is_new()) return;
		show_summary(frm);
		show_range(frm);
		add_followup_buttons(frm);
		if (!frm.perm[0]?.write) return;
		frm.add_custom_button(__("Save revision"), () => {
			if (frm.is_dirty()) {
				frappe.msgprint(__("Please save the configuration first."));
				return;
			}
			frappe.prompt(
				[{ fieldname: "note", fieldtype: "Small Text", label: __("Note"), description: __("Optional: why this state is worth keeping.") }],
				({ note }) =>
					frappe
						.call({
							method: "phamos.configurator.revisions.save_revision",
							type: "POST",
							args: { configuration: frm.doc.name, note },
						})
						.then(({ message }) => {
							frappe.show_alert({ message: message.message, indicator: message.revision ? "green" : "blue" });
							frm.reload_doc();
						}),
				__("Save revision"),
				__("Save revision")
			);
		});
	},
});

// A number field can't store "not answered": it holds 0. Shown as empty, so "I don't know" doesn't read as
// "no time at all" (#2542).
function number_or_empty(value) {
	return cint(value) || "";
}

// Every answer in words, as on the prospect's own summary (#2561). The raw JSON below is for System Managers.
function show_summary(frm) {
	const { name } = frm.doc;
	frappe
		.call({ method: "phamos.configurator.answers.get_answers", type: "GET", args: { configuration: name } })
		.then(({ message }) => {
			if (!message || frm.doc.name !== name) return;
			frm.fields_dict.summary_html.$wrapper.html(phamos_configurator_answers.body(message));
		});
}

function item_query(group) {
	return group ? { filters: { item_group: ["descendants of (inclusive)", group] } } : {};
}

// The follow-up chain (#1793): pause or resume it, read the digest. Shown once the chain has rows.
function add_followup_buttons(frm) {
	frappe.db.count("Configurator Follow-up", { filters: { configuration: frm.doc.name } }).then((count) => {
		if (!count) return;
		const group = __("Follow-up questions");
		frm.add_custom_button(
			__("Digest"),
			() =>
				frappe.xcall("phamos.configurator.api.get_digest", { configuration: frm.doc.name }).then((html) => {
					const dialog = new frappe.ui.Dialog({ title: __("Follow-up digest"), size: "large" });
					dialog.$body.html(`<div class="followup-digest">${html}</div>`);
					dialog.show();
				}),
			group
		);
		if (!frm.perm[0]?.write) return;
		const paused = !!frm.doc.followups_paused;
		frm.add_custom_button(
			paused ? __("Resume chain") : __("Pause chain"),
			() =>
				frappe
					.xcall("phamos.configurator.api.set_chain_paused", {
						configuration: frm.doc.name,
						paused: paused ? 0 : 1,
					})
					.then(() => frm.reload_doc()),
			group
		);
	});
}

// The range of hours from the colleagues' estimates (#2570). Hidden while estimates are switched off.
function show_range(frm) {
	const { name } = frm.doc;
	// a button of the record shown before must not stay while the answer is on its way
	frm.remove_custom_button(__("Estimate"));
	frappe
		.call({ method: "phamos.configurator.estimates.get_range", type: "GET", args: { configuration: name } })
		.then(({ message: range }) => {
			if (!range || frm.doc.name !== name) return;
			frm.set_df_property("range_section", "hidden", range.enabled ? 0 : 1);
			if (!range.enabled) return;
			const { $wrapper } = frm.fields_dict.range_html;
			$wrapper.html(range_html(range));
			const chart = $wrapper.find(".range-chart")[0];
			if (chart) phamos_estimate_chart.render(chart, range.lines.map((line) => ({ ...line, label: line.title })));
			if (range.can_estimate) frm.add_custom_button(__("Estimate"), () => open_estimate(frm));
		});
}

function range_html(range) {
	const esc = (text) => frappe.utils.escape_html(String(text ?? ""));
	const number = (value) => (value === null ? "" : format_number(value, null, Number.isInteger(value) ? 0 : 1));
	const note = (text) => `<p class="text-muted small">${esc(text)}</p>`;
	// without the seconds
	const until = range.open_until && frappe.datetime.str_to_user(range.open_until).replace(/(:\d\d):\d\d$/, "$1");
	const open = until ? note(__("Estimates are open until {0}.", [until])) : "";
	if (range.hidden) return open + `<p>${esc(__("You see the range once you have estimated, or when the round is over."))}</p>`;
	// the order of FIGURES in ranges.py; the average stands below its value
	const columns = [
		["hours_from", __("Optimistic"), "average_from"],
		["lowest", __("Lowest Optimistic")],
		["hours_to", __("Conservative"), "average_to"],
		["highest", __("Highest Conservative")],
		["average", __("Overall Average")],
		["average_low_high", __("Average Low/High")],
	];
	// the optimistic and the conservative hours stand out
	const muted = (key) => (["lowest", "highest"].includes(key) ? " text-muted" : "");
	const below = (line, key) =>
		key && line[key] !== null
			? `<div class="text-muted small">${esc(__("Average: {0}", [number(line[key])]))}</div>`
			: "";
	const figures = (line, tag) =>
		columns
			.map(([key, , average]) => `<${tag} class="text-right text-nowrap${muted(key)}">${number(line[key])}${below(line, average)}</${tag}>`)
			.join("");
	const row = (line) => `<tr>
		<td>${esc(line.title)}${line.detail ? `<div class="text-muted small">${esc(line.detail)}</div>` : ""}</td>
		${figures(line, "td")}
		<td>${esc(line.source)}${line.notes.map((text) => `<div class="text-muted small">${esc(text)}</div>`).join("")}</td>
	</tr>`;
	const warnings = [
		range.unclear && __("The range is unclear: a module that others can hardly do without was not chosen."),
		range.incomplete && __("The total is incomplete: some lines have no range yet."),
	].filter(Boolean);
	return `${open}
		${warnings.map((text) => `<p><span class="indicator orange"></span>${esc(text)}</p>`).join("")}
		<div class="range-chart"></div>
		<div class="table-responsive"><table class="table table-bordered">
			<thead><tr>
				<th>${__("Part of the Work")}</th>
				${columns.map(([key, label]) => `<th class="text-right${muted(key)}">${label}</th>`).join("")}
				<th style="min-width: 105px">${__("Source")}</th>
			</tr></thead>
			<tbody>${range.lines.map(row).join("")}</tbody>
			<tfoot><tr>
				<th>${__("Total")}</th>
				${figures(range.total, "th")}
				<th></th>
			</tr></tfoot>
		</table></div>
		${note(__("Booked hours, from the estimates of at least three people. Optimistic and Conservative are the middle of all estimates, so a single far-off one hardly moves them; it does move their averages. Overall Average is the average of everybody's own middle. Average Low/High lies halfway between Lowest Optimistic and Highest Conservative, so a single far-off estimate moves it most."))}
		${
			frappe.boot.user.all_reports?.["Estimates by Module"]
				? `<p><a href="/app/query-report/Estimates%20by%20Module">${__("All estimates by module")}</a></p>`
				: ""
		}`;
}

// One dialog with all lines. The form's own figures stay out of it: nobody should be led by them.
function open_estimate(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__("Please save the configuration first."));
		return;
	}
	const configuration = frm.doc.name;
	frappe
		.call({ method: "phamos.configurator.estimates.get_lines", type: "GET", args: { configuration } })
		.then(({ message }) => {
			const { size, lines } = message;
			const esc = (text) => frappe.utils.escape_html(String(text ?? ""));
			const input = (index, key, line, label) =>
				`<td style="width: 110px"><input type="number" min="0" step="any" class="form-control text-right" data-index="${index}"
					data-key="${key}" aria-label="${esc(`${line.title}: ${label}`)}"></td>`;
			const dialog = new frappe.ui.Dialog({
				title: __("Estimate"),
				size: "large",
				primary_action_label: __("Save estimate"),
				primary_action() {
					const estimated = lines.map(({ line_type, module }, index) => ({
						line_type,
						module,
						hours_from: value(index, "hours_from"),
						hours_to: value(index, "hours_to"),
					}));
					dialog.disable_primary_action();
					frappe
						.call({
							method: "phamos.configurator.estimates.save_estimate",
							type: "POST",
							args: { configuration, lines: estimated },
						})
						.then(() => {
							dialog.hide();
							frappe.show_alert({ message: __("Your estimate is saved."), indicator: "green" });
							if (frm.doc.name === configuration) show_range(frm);
						})
						.finally(() => dialog.enable_primary_action());
				},
			});
			const value = (index, key) => {
				const typed = dialog.$body.find(`input[data-index="${index}"][data-key="${key}"]`).val();
				return typed === "" ? null : Number(typed);
			};
			dialog.$body.html(`
				<p>${esc(__("How many hours will we book for each line, optimistic and conservative? Leave a line empty if you can't say. You can't change your estimate after saving."))}</p>
				<p class="text-muted">${esc(size ? __("Users of the system: {0}", [size]) : __("Number of users not known"))}</p>
				<table class="table table-bordered">
					<thead><tr><th>${__("Part of the Work")}</th><th class="text-right">${__("Optimistic")}</th><th class="text-right">${__("Conservative")}</th></tr></thead>
					<tbody>${lines
						.map(
							(line, index) => `<tr><td>${esc(line.title)}${
								line.detail ? `<div class="text-muted small">${esc(line.detail)}</div>` : ""
							}</td>${input(index, "hours_from", line, __("Optimistic"))}${input(index, "hours_to", line, __("Conservative"))}</tr>`
						)
						.join("")}</tbody>
					<tfoot><tr><th>${__("Total")}</th><th class="text-right" data-total="hours_from">0</th><th class="text-right" data-total="hours_to">0</th></tr></tfoot>
				</table>`);
			dialog.$body.on("input", "input", () => {
				for (const key of ["hours_from", "hours_to"]) {
					const sum = lines.reduce((total, _line, index) => total + (value(index, key) || 0), 0);
					dialog.$body.find(`[data-total="${key}"]`).text(format_number(sum, null, Number.isInteger(sum) ? 0 : 1));
				}
			});
			dialog.show();
		});
}
