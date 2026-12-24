// Copyright (c) 2026, Phamos and contributors
// For license information, please see license.txt

// OKR Review (#2360): filters, a status strip, the OKRs as an org chart ("Map") and their
// key results as a list ("Key Results"). The data comes from okr_review.get_review_data.
// A card's icon buttons open the pop-ups of okr_dialogs.bundle.js (#2392).
// The Review tab (#2363): an overview of who still owes an update, and a desk that goes through
// the OKRs one at a time and saves with check_in (okr.py). All tabs share the filters, and the page
// remembers them per user.

const OKR_REVIEW_STATUS = {
	overdue: { color: "var(--red-500)", pill: "red", order: 0 },
	behind: { color: "var(--orange-500)", pill: "orange", order: 1 },
	"on track": { color: "var(--blue-500)", pill: "blue", order: 2 },
	"no date": { color: "var(--gray-500)", pill: "gray", order: 3 },
	done: { color: "var(--green-500)", pill: "green", order: 4 },
};
const OKR_REVIEW_FILTERS = ["show", "level", "department", "person", "tab"];
// Allowed values of the URL parameters with a fixed set; the first one is the default
const OKR_REVIEW_CHOICES = {
	show: ["open", "overdue", "current", "done", "all"],
	tab: ["map", "krs", "review"],
};
// Show (#2363), the same for an OKR and a key result: open = not done; overdue = not done and the
// due date has passed; current = not done and due today or later
const OKR_REVIEW_SHOW = {
	open: (item) => item.status !== "done",
	overdue: (item) => item.status === "overdue",
	current: (item) => item.status !== "done" && item.status !== "overdue",
	done: (item) => item.status === "done",
	all: () => true,
};
// The filters each user keeps between visits (Frappe user settings)
const OKR_REVIEW_SETTINGS = "OKR Review";

frappe.pages["okr-review"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("OKR Review"),
		single_column: true,
	});
	wrapper.okr_review = new OkrReview(page);
};

frappe.pages["okr-review"].on_page_show = function (wrapper) {
	wrapper.okr_review?.show();
};

class OkrReview {
	constructor(page) {
		this.page = page;
		this.state = this.read_url();
		// The Review tab's own state; the ✓ of a reviewed OKR lasts until the page is left
		this.review = { screen: "overview", order: "urgent", okr: null, rank: null };
		this.reviewed = new Set();
		this.make_filters();
		this.$body = $(`<div class="okr-review">
				<div class="okr-review-strip"></div>
				<div class="okr-review-tabs btn-group"></div>
				<div class="okr-review-view"></div>
			</div>`).appendTo(page.main);
		this.$body.on("click", "[data-tab]", (e) =>
			this.set_state({ tab: $(e.currentTarget).data("tab") })
		);
		this.$body.on("click", "[data-overdue-krs]", () =>
			this.set_filters({ tab: "krs", show: "overdue" })
		);
		this.$body.on("click", "[data-okr-action]", (e) => {
			const { okrAction, okr } = e.currentTarget.dataset;
			frappe.require("okr_dialogs.bundle.js", () => {
				if (okrAction === "child") phamos.okr.create_child_okr(okr);
				else phamos.okr.open_status_update(okr, () => this.load());
			});
		});
		this.bind_review();
		page.set_secondary_action(__("Refresh"), () => this.load());
	}

	// Each visit: a URL with filters (a shared link) sets them. A bare URL keeps the current ones,
	// and on the first visit takes the ones the user had last time (#2363).
	async show() {
		const params = new URLSearchParams(window.location.search);
		if ([...OKR_REVIEW_FILTERS, "krs"].some((key) => params.has(key))) {
			this.state = this.read_url();
		} else if (!this.restored) {
			const before = JSON.stringify(this.state);
			// The remembered filters are a convenience: without them the page opens with the defaults
			const settings = await frappe.model.user_settings
				.get(OKR_REVIEW_SETTINGS)
				.catch(() => ({}));
			// A filter the user changed while the settings loaded wins
			if (JSON.stringify(this.state) === before)
				this.state = this.clean_state({ ...settings.filters, tab: this.state.tab });
		}
		this.restored = true;
		for (const [fieldname, field] of Object.entries(this.fields)) {
			field.set_input(this.state[fieldname] || "");
		}
		this.write_url();
		this.load();
	}

	read_url() {
		const values = Object.fromEntries(new URLSearchParams(window.location.search));
		// A link from before #2363 kept the key results' filter in krs
		if (!values.show && values.krs === "overdue") values.show = "overdue";
		return this.clean_state(values);
	}

	clean_state(values) {
		const state = {};
		for (const key of OKR_REVIEW_FILTERS) {
			const value = values[key] || "";
			const choices = OKR_REVIEW_CHOICES[key];
			state[key] = choices && !choices.includes(value) ? choices[0] : value;
		}
		return state;
	}

	write_url() {
		const params = new URLSearchParams();
		for (const key of OKR_REVIEW_FILTERS) {
			if (this.state[key]) params.set(key, this.state[key]);
		}
		window.history.replaceState(null, "", `${window.location.pathname}?${params}`);
	}

	set_state(changes) {
		const filters = ["show", "level", "department", "person"];
		// Other filters make another review: its ✓ and order start again
		if (filters.some((key) => key in changes && changes[key] !== this.state[key])) {
			this.reviewed.clear();
			this.review.rank = null;
		}
		Object.assign(this.state, changes);
		this.write_url();
		// The filters, not the tab: saving only sends when they changed
		const saved = Object.fromEntries(filters.map((key) => [key, this.state[key]]));
		frappe.model.user_settings.save(OKR_REVIEW_SETTINGS, "filters", saved);
		this.render();
	}

	// Changes filters from a link on the page, so the filter bar shows them too
	set_filters(changes) {
		for (const [fieldname, value] of Object.entries(changes)) {
			this.fields[fieldname]?.set_input(value || "");
		}
		this.set_state(changes);
	}

	make_filters() {
		const field = (fieldname, df) =>
			this.page.add_field({
				fieldname,
				default: this.state[fieldname],
				change: () => {
					const value = this.fields[fieldname].get_value();
					if ((value || "") !== (this.state[fieldname] || ""))
						this.set_state({ [fieldname]: value });
				},
				...df,
			});
		this.fields = {
			show: field("show", {
				label: __("Show"),
				fieldtype: "Select",
				options: [
					{ value: "open", label: __("Open") },
					{ value: "overdue", label: __("Overdue") },
					{ value: "current", label: __("Current") },
					{ value: "done", label: __("Done") },
					{ value: "all", label: __("All") },
				],
			}),
			level: field("level", { label: __("Level"), fieldtype: "Select", options: [""] }),
			department: field("department", {
				label: __("Department"),
				fieldtype: "Link",
				options: "Department",
			}),
			person: field("person", {
				label: __("Responsible"),
				fieldtype: "Link",
				options: "User",
			}),
		};
	}

	// Keeps the filters and the scroll position, so a reload after a status update stays in place
	load() {
		frappe
			.call({
				method: "phamos.okr_addon.page.okr_review.okr_review.get_review_data",
				type: "GET",
			})
			.then(({ message }) => {
				this.data = message;
				this.okrs_by_name = Object.fromEntries(message.okrs.map((okr) => [okr.name, okr]));
				const levels = message.levels.map(([okr_type]) => okr_type);
				this.fields.level.df.options = ["", ...levels];
				this.fields.level.refresh();
				this.fields.level.set_input(this.state.level || "");
				const left = this.$body.find(".okr-review-org").scrollLeft();
				const top = window.scrollY;
				this.render();
				this.$body.find(".okr-review-org").scrollLeft(left || 0);
				window.scrollTo(window.scrollX, top);
			});
	}

	// The OKRs of the level, department and person filters, whatever Show says
	filtered_okrs() {
		const { level, department, person } = this.state;
		return this.data.okrs.filter(
			(okr) =>
				(!level || okr.okr_type === level) &&
				(!department || okr.department === department) &&
				(!person || okr.responsible_person === person)
		);
	}

	// The key results of those OKRs that match Show by their own status
	visible_krs() {
		const names = new Set(this.filtered_okrs().map((okr) => okr.name));
		const show = OKR_REVIEW_SHOW[this.state.show];
		return this.data.krs.filter((kr) => names.has(kr.okr) && show(kr));
	}

	// The OKRs that match the filters, plus the OKRs above them as greyed context.
	visible() {
		const by_name = this.okrs_by_name;
		const matches = this.filtered_okrs().filter(OKR_REVIEW_SHOW[this.state.show]);
		const shown = new Map(matches.map((okr) => [okr.name, { ...okr, context: false }]));
		for (const okr of matches) {
			let parent = by_name[okr.parent_okr];
			while (parent && !shown.has(parent.name)) {
				shown.set(parent.name, { ...parent, context: true });
				parent = by_name[parent.parent_okr];
			}
		}
		return { okrs: [...shown.values()], matches };
	}

	render() {
		if (!this.data) return;
		const { okrs, matches } = this.visible();
		const krs = this.visible_krs();
		this.render_strip(matches, krs);
		this.render_tabs();
		if (this.state.tab === "review") {
			this.render_review();
			return;
		}
		const $view = this.$body.find(".okr-review-view").empty();
		if (!matches.length) {
			$view.html(
				`<div class="okr-review-empty">${__("No OKRs match these filters.")}</div>`
			);
		} else if (this.state.tab === "krs") {
			$view.append(this.key_results(krs));
		} else {
			$view.append(this.org_chart(okrs));
		}
	}

	render_strip(okrs, krs) {
		const count = (items, status) => items.filter((item) => item.status === status).length;
		// The overdue key results tile opens their list
		const tiles = [
			[__("OKRs"), okrs.length, "var(--text-color)"],
			[__("On track"), count(okrs, "on track"), OKR_REVIEW_STATUS["on track"].color],
			[__("Behind"), count(okrs, "behind"), OKR_REVIEW_STATUS.behind.color],
			[
				__("Overdue key results"),
				count(krs, "overdue"),
				OKR_REVIEW_STATUS.overdue.color,
				"data-overdue-krs",
			],
			// The rule of the Review tab: last check-in plus the OKR's Check-in Frequency (#2363)
			[__("Due for an update"), krs.filter((kr) => kr.due).length, "var(--text-muted)"],
		];
		this.$body.find(".okr-review-strip").html(
			tiles
				.map(
					([label, value, color, action]) => `
					<div class="okr-review-tile ${action ? "okr-review-tile-link" : ""}" ${action || ""}>
						<div class="okr-review-tile-label">${label}</div>
						<div class="okr-review-tile-value" style="color:${color}">${value}</div>
					</div>`
				)
				.join("")
		);
	}

	render_tabs() {
		const tab = (key, label) =>
			`<button class="btn btn-sm ${
				this.state.tab === key ? "btn-primary" : "btn-default"
			}" data-tab="${key}">${label}</button>`;
		this.$body
			.find(".okr-review-tabs")
			.html(
				tab("map", __("Map")) + tab("krs", __("Key Results")) + tab("review", __("Review"))
			);
	}

	org_chart(okrs) {
		const by_name = Object.fromEntries(okrs.map((okr) => [okr.name, okr]));
		const children = {};
		const roots = [];
		for (const okr of okrs) {
			if (by_name[okr.parent_okr] && !this.in_cycle(okr, by_name))
				(children[okr.parent_okr] ||= []).push(okr);
			else roots.push(okr);
		}
		const branch = (okr) => `
			<li>
				${this.card(okr)}
				${children[okr.name] ? `<ul>${children[okr.name].map(branch).join("")}</ul>` : ""}
			</li>`;
		return $(`<div class="okr-review-org"><ul>${roots.map(branch).join("")}</ul></div>`);
	}

	// An OKR whose parents lead back to itself is drawn as a root, so it doesn't disappear
	in_cycle(okr, by_name) {
		const seen = new Set();
		for (let parent = by_name[okr.parent_okr]; parent; parent = by_name[parent.parent_okr]) {
			if (parent.name === okr.name) return true;
			if (seen.has(parent.name)) return false;
			seen.add(parent.name);
		}
		return false;
	}

	card(okr) {
		const status = OKR_REVIEW_STATUS[okr.status];
		const esc = frappe.utils.escape_html;
		const date = okr.target_date
			? frappe.datetime.str_to_user(okr.target_date)
			: __("No date");
		const meta = [okr.responsible_name, okr.department].filter(Boolean).map(esc).join(" · ");
		return `
			<div class="okr-review-card ${okr.context ? "okr-review-context" : ""}" style="border-top-color:${
			status.color
		}">
				<div class="okr-review-card-head">
					<span class="okr-review-level">${esc(okr.okr_type || "")}</span>
					${this.pill(okr.status)}
				</div>
				<div class="okr-review-title-row">
					<a class="okr-review-title" href="/app/okr/${encodeURIComponent(okr.name)}">${esc(okr.title)}</a>
					${this.card_buttons(okr)}
				</div>
				<div class="okr-review-meta">${meta}</div>
				${this.bar(okr.progress, status.color, okr.time_used)}
				<div class="okr-review-meta">
					${format_number(okr.progress, null, 1)}% · ${okr.kr_count} ${__("KR")} · ${date}
				</div>
			</div>`;
	}

	// Rights from the server: create on OKR for a child, write on this OKR for a status update
	card_buttons(okr) {
		const esc = frappe.utils.escape_html;
		const button = (action, icon, label) => `
			<button class="btn btn-xs btn-default okr-review-action" data-okr-action="${action}"
				data-okr="${esc(okr.name)}" title="${esc(label)}" aria-label="${esc(label)}">
				${frappe.utils.icon(icon, "xs")}
			</button>`;
		const buttons =
			(this.data.can_create ? button("child", "add", __("Create Child OKR")) : "") +
			(okr.can_write ? button("status", "edit", __("Status Update")) : "");
		return buttons ? `<span class="okr-review-card-tools">${buttons}</span>` : "";
	}

	key_results(krs) {
		const by_name = this.okrs_by_name;
		const rows = krs.sort(
			(a, b) =>
				OKR_REVIEW_STATUS[a.status].order - OKR_REVIEW_STATUS[b.status].order ||
				(a.days_left ?? 99999) - (b.days_left ?? 99999)
		);
		const esc = frappe.utils.escape_html;
		const number = (value) => (value == null ? "–" : format_number(value, null, 1));
		const body = rows
			.map((kr) => {
				const okr = by_name[kr.okr];
				const late = kr.days_left != null && kr.days_left < 0;
				return `
					<tr>
						<td>${this.pill(kr.status)}</td>
						<td>${esc(kr.title || "")}${
					kr.measurable_result
						? `<div class="okr-review-result">${esc(kr.measurable_result)}</div>`
						: ""
				}</td>
						<td style="width:140px">${this.bar(kr.percent, OKR_REVIEW_STATUS[kr.status].color)}</td>
						<td class="text-right">${format_number(kr.percent, null, 1)}%</td>
						<td class="text-right">${number(kr.current)} / ${number(kr.target)}</td>
						<td>${kr.target_date ? frappe.datetime.str_to_user(kr.target_date) : ""}</td>
						<td class="text-right ${late ? "okr-review-late" : ""}">${kr.days_left ?? ""}</td>
						<td><a href="/app/okr/${encodeURIComponent(okr.name)}">${esc(okr.title)}</a></td>
						<td>${esc(okr.okr_type || "")}</td>
						<td>${esc(okr.department || "")}</td>
						<td>${esc(okr.responsible_name || "")}</td>
					</tr>`;
			})
			.join("");
		return $(`
			<div>
				<table class="table table-bordered okr-review-table">
					<thead><tr>
						<th>${__("Status")}</th><th>${__("Key Result")}</th><th colspan="2">${__("Progress")}</th>
						<th class="text-right">${__("Current")} / ${__("Target")}</th><th>${__("Target Date")}</th>
						<th class="text-right">${__("Days left")}</th><th>${__("OKR")}</th><th>${__("Level")}</th>
						<th>${__("Department")}</th><th>${__("Responsible")}</th>
					</tr></thead>
					<tbody>${
						body ||
						`<tr><td colspan="11" class="text-muted">${__("No key results")}</td></tr>`
					}</tbody>
				</table>
			</div>`);
	}

	bar(percent, color, time_used = null) {
		const tick =
			time_used == null
				? ""
				: `<i class="okr-review-tick" style="left:${time_used}%" title="${__(
						"Time used"
				  )}: ${time_used}%"></i>`;
		return `<div class="okr-review-bar"><span style="width:${Math.min(
			percent || 0,
			100
		)}%;background:${color}"></span>${tick}</div>`;
	}

	pill(status) {
		return `<span class="indicator-pill ${OKR_REVIEW_STATUS[status].pill}">${__(
			status
		)}</span>`;
	}

	// ---------------------------------------------------------------- Review tab (#2363)

	bind_review() {
		const on = (selector, handler, event = "click") =>
			this.$body.on(event, selector, (e) => {
				e.preventDefault();
				handler(e.currentTarget.dataset, e);
			});
		on("[data-review-open]", ({ reviewDepartment, reviewPerson, reviewOkr, reviewAll }) =>
			this.open_review(
				{
					department: reviewDepartment || "",
					person: reviewPerson || "",
					...(reviewAll === undefined ? {} : { level: "" }),
				},
				reviewOkr
			)
		);
		on("[data-review-okr]:not([data-review-open])", ({ reviewOkr }) => {
			this.review.okr = reviewOkr;
			this.render_review();
		});
		on("[data-review-back]", () => {
			this.review.screen = "overview";
			this.render_review();
		});
		on("[data-review-skip]", () => this.next_okr());
		on("[data-review-save]", () => this.save_review());
		on("[data-review-same]", (_data, e) => {
			const $button = $(e.currentTarget);
			press_no_change($button, $button.attr("aria-pressed") !== "true");
		});
		on(
			"[data-review-set]",
			({ reviewSet }, e) => {
				this.review[reviewSet] = e.currentTarget.value;
				Object.assign(this.review, { okr: null, rank: null });
				this.render_review();
			},
			"change"
		);
		// A change in a row takes back its "No change"
		this.$body.on("input", ".okr-rv-desk tr[data-name] [data-field]", (e) =>
			press_no_change($(e.target).closest("tr").find("[data-review-same]"), false)
		);
		this.$body.on("keydown", ".okr-rv-desk", (e) => {
			if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
				e.preventDefault();
				this.save_review();
			}
		});
	}

	// filters: the department and person of the page's filters
	open_review(filters, okr = null) {
		Object.assign(this.review, { screen: "desk", okr: okr || null, rank: null });
		this.set_filters(filters);
		window.scrollTo(0, 0);
	}

	render_review() {
		const $view = this.$body.find(".okr-review-view").empty();
		if (this.review.screen === "overview") {
			$view.append(this.review_overview());
			return;
		}
		// The desk reuses the cells of the Status Update pop-up
		frappe.require("okr_dialogs.bundle.js", () => {
			$view.empty().append(this.review_desk());
			const rows = this.review_rows(this.current_review_okr());
			const grow_notes = phamos.okr.bind_status_update_table(
				$view.find(".okr-rv-panel"),
				rows
			);
			grow_notes();
		});
	}

	// The OKRs of the review: those of the page's filters
	review_okrs() {
		return this.visible().matches;
	}

	review_overview() {
		const esc = frappe.utils.escape_html;
		// The key results that Show matches, as in the strip and on the Key Results tab
		const krs = this.visible_krs();
		const by_name = this.okrs_by_name;
		const okrs = [...new Set(krs.map((kr) => kr.okr))].map((name) => by_name[name]);
		const due = krs.filter((kr) => kr.due).length;
		const count = (value, red) =>
			!value
				? `<td class="text-muted">0</td>`
				: `<td class="${red ? "okr-review-late okr-rv-strong" : ""}">${value}</td>`;
		const rows = review_overview_lines(okrs, krs)
			.map((line) => {
				// Without a department the filter can't narrow the desk to this line: names only
				const people = line.due
					.map((person) => {
						const label = `${esc(person.name)} (${person.count})`;
						if (!line.department) return label;
						return `<a href="#" data-review-open data-review-department="${esc(
							line.department
						)}" data-review-person="${esc(person.user)}">${label}</a>`;
					})
					.join(", ");
				const name = line.department
					? `<a href="#" data-review-open data-review-department="${esc(
							line.department
					  )}">${esc(line.department)}</a>`
					: `<span class="text-muted">${__("No department")}</span>`;
				return `<tr>
					<td>${name}</td>
					${count(line.overdue, true)}${count(line.behind)}${count(line["on track"])}${count(line.done)}
					<td>${line.confidence == null ? "–" : `${line.confidence} %`}</td>
					<td>${people || `<span class="text-muted">${__("All up to date")}</span>`}</td>
				</tr>`;
			})
			.join("");
		const look_first = krs
			.filter(
				(kr) =>
					!kr.calculated &&
					kr.status !== "done" &&
					(kr.status === "overdue" || (kr.confidence && kr.confidence < 50))
			)
			.sort((a, b) => (a.confidence || 101) - (b.confidence || 101))
			.slice(0, 5)
			.map((kr) => {
				const okr = by_name[kr.okr];
				return `<li><a href="#" data-review-open data-review-department="${esc(
					this.state.department
				)}" data-review-person="${esc(this.state.person)}" data-review-okr="${esc(
					okr.name
				)}">${esc(okr.title)} › ${esc(kr.title)}</a> ${this.review_status(kr.status)}
					<span class="text-muted">· ${__("Confidence {0} %", [
						format_number(kr.confidence, null, 0),
					])}</span></li>`;
			})
			.join("");
		const show = OKR_REVIEW_SHOW[this.state.show];
		const mine = this.data.okrs.some(
			(okr) => show(okr) && okr.responsible_person === frappe.session.user
		);
		return `
			<div class="okr-rv-overview">
				<div class="okr-rv-head">
					<span class="text-muted">${
						due
							? __("{0} key results are due for an update", [due])
							: __("All key results are up to date")
					}</span>
					<span class="okr-rv-grow"></span>
					<a href="#" data-review-open data-review-all>${__("All OKRs")}</a>
					${
						mine
							? `<button class="btn btn-default btn-sm" data-review-open data-review-person="${esc(
									frappe.session.user
							  )}">${__("Review my OKRs")}</button>`
							: ""
					}
				</div>
				${
					rows
						? `<table class="table okr-rv-table">
						<thead><tr><th>${__("Department")}</th><th>${__("Overdue")}</th><th>${__("Behind")}</th>
							<th>${__("On track")}</th><th>${__("Done")}</th><th>${__("Confidence")}</th>
							<th>${__("Due for an update")}</th></tr></thead>
						<tbody>${rows}</tbody></table>`
						: `<div class="okr-review-empty">${__(
								"No OKRs match these filters."
						  )}</div>`
				}
				${
					look_first
						? `<div class="text-muted okr-rv-label">${__(
								"Look at these first"
						  )}</div><ul class="okr-rv-first">${look_first}</ul>`
						: ""
				}
			</div>`;
	}

	// The OKRs of the page's filters; the urgent order stays as it was when the review started
	review_queue() {
		const { order } = this.review;
		const show = OKR_REVIEW_SHOW[this.state.show];
		// An OKR that a save in this review took out of Show (to done) stays, with its ✓
		const okrs = this.filtered_okrs().filter(
			(okr) => show(okr) || this.reviewed.has(okr.name)
		);
		// The page's data is in tree order (lft)
		if (order === "tree") return okrs;
		this.review.rank ||= Object.fromEntries(
			[...this.data.okrs]
				.sort(
					(a, b) =>
						OKR_REVIEW_STATUS[a.status].order - OKR_REVIEW_STATUS[b.status].order ||
						String(a.target_date || "9999").localeCompare(
							String(b.target_date || "9999")
						)
				)
				.map((okr, index) => [okr.name, index])
		);
		return okrs.sort(
			(a, b) => (this.review.rank[a.name] ?? 0) - (this.review.rank[b.name] ?? 0)
		);
	}

	current_review_okr() {
		const queue = this.review_queue();
		const okr = queue.find((item) => item.name === this.review.okr) || queue[0];
		this.review.okr = okr?.name || null;
		return okr;
	}

	review_desk() {
		const esc = frappe.utils.escape_html;
		const queue = this.review_queue();
		const okr = this.current_review_okr();
		const orders = [
			["urgent", __("Most urgent first")],
			["tree", __("Company first (tree)")],
		];
		const select = (key, options) => `
			<select class="form-control input-sm okr-rv-select" data-review-set="${key}">${options
			.map(
				([value, label]) =>
					`<option value="${esc(value)}" ${
						value === this.review[key] ? "selected" : ""
					}>${esc(label)}</option>`
			)
			.join("")}</select>`;
		const reviewed_count = queue.filter((item) => this.reviewed.has(item.name)).length;
		const list = queue
			.map((item) => {
				const indent =
					this.review.order === "tree" ? 10 + this.review_depth(item) * 14 : 10;
				return `<button class="okr-rv-item ${item === okr ? "active" : ""}"
					data-review-okr="${esc(item.name)}" style="padding-left:${indent}px">
					<span>${esc(item.title)}${
					this.reviewed.has(item.name) ? ` <span class="okr-rv-ok">✓</span>` : ""
				}</span>
					<span class="text-muted okr-rv-small">${esc(
						item.responsible_name || __("Nobody responsible")
					)} · ${this.review_status(item.status)}</span></button>`;
			})
			.join("");
		return `
			<div class="okr-rv-desk">
				<div class="okr-rv-head">
					<a href="#" data-review-back>← ${__("Overview")}</a>
					${select("order", orders)}
					<span class="okr-rv-grow"></span>
					<span class="text-muted">${__("{0} of {1} reviewed", [reviewed_count, queue.length])}</span>
				</div>
				<div class="okr-rv-grid">
					<div class="okr-rv-queue">${
						list || `<div class="text-muted">${__("No OKRs in this review.")}</div>`
					}</div>
					<div class="okr-rv-panel">${okr ? this.review_panel(okr) : ""}</div>
				</div>
			</div>`;
	}

	review_depth(okr) {
		const by_name = this.okrs_by_name;
		let depth = 0;
		for (
			let parent = by_name[okr.parent_okr];
			parent && depth < 8;
			parent = by_name[parent.parent_okr]
		)
			depth += 1;
		return depth;
	}

	// The key result rows in the shape of get_status_update_rows (okr.py)
	review_rows(okr) {
		if (!okr) return [];
		return this.data.krs
			.filter((kr) => kr.okr === okr.name)
			.map((kr) => ({
				name: kr.row,
				title: kr.title,
				measurable_result: kr.measurable_result,
				baseline_value: kr.baseline,
				committed_target: kr.target,
				last_check_in: kr.last_check_in,
				current_value: kr.current,
				percent_complete: kr.percent,
				confidence: kr.confidence,
				ref_link: kr.ref_link,
				notes: kr.notes,
				calculated: kr.calculated,
			}));
	}

	review_panel(okr) {
		const esc = frappe.utils.escape_html;
		const parent = this.data.okrs.find((item) => item.name === okr.parent_okr);
		const late = okr.target_date && okr.target_date < this.data.today;
		const due = okr.target_date
			? `<span class="${late ? "okr-review-late" : ""}">${__("due {0}", [
					frappe.datetime.str_to_user(okr.target_date),
			  ])}</span>`
			: __("No date");
		const facts = [
			esc(okr.responsible_name || __("Nobody responsible")),
			parent ? __("part of {0}", [esc(parent.title)]) : esc(okr.okr_type || ""),
			due,
			__("Progress {0} %", [format_number(okr.progress, null, 0)]),
			okr.confidence
				? __("Confidence {0} %", [format_number(okr.confidence, null, 0)])
				: __("No confidence yet"),
		].filter(Boolean);
		const editable = okr.can_check_in && this.review_rows(okr).some((row) => !row.calculated);
		const locked = okr.responsible_name
			? __("Only {0} or an OKR Manager can update this", [esc(okr.responsible_name)])
			: __("Only an OKR Manager can update this");
		const rows = this.review_rows(okr)
			.map((row) => {
				const checked = row.last_check_in
					? __("Last check-in {0}", [frappe.datetime.str_to_user(row.last_check_in)])
					: __("Never checked in");
				const title = `<td>${phamos.okr.key_result_title(row)}
					<div class="text-muted okr-rv-small">${checked}</div></td>`;
				if (row.calculated)
					return `<tr class="text-muted">${title}${phamos.okr.status_update_cells(row, {
						target: true,
					})}<td></td></tr>`;
				if (!okr.can_check_in)
					return `<tr class="text-muted">${title}${phamos.okr.status_update_cells(row, {
						target: true,
						read_only: true,
					})}<td class="okr-rv-small">${locked}</td></tr>`;
				return `<tr data-name="${esc(row.name)}">${title}${phamos.okr.status_update_cells(
					row,
					{
						target: true,
					}
				)}
					<td><button class="btn btn-xs btn-default" data-review-same aria-pressed="false">${__(
						"No change"
					)}</button></td></tr>`;
			})
			.join("");
		return `
			<a class="okr-rv-title" href="/app/okr/${encodeURIComponent(okr.name)}">${esc(okr.title)}</a>
			<div class="text-muted okr-rv-facts">${facts.join(" · ")}</div>
			${
				rows
					? `${phamos.okr.status_update_style}
					<table class="table table-sm okr-su okr-rv-krs">
						<colgroup><col style="width:24%"><col style="width:15%"><col style="width:10%">
							<col style="width:22%"><col style="width:17%"><col style="width:12%"></colgroup>
						<thead><tr><th>${__("Key Result")}</th><th>${__("Current Value")}</th>
							<th>${__("Confidence")} %</th><th>${__("Note")}</th><th>${__(
							"Ref Link"
					  )}</th><th></th></tr></thead>
						<tbody>${rows}</tbody></table>`
					: `<div class="okr-review-empty">${__("This OKR has no key results.")}</div>`
			}
			<div class="okr-rv-foot">${
				editable
					? `<button class="btn btn-primary btn-sm" data-review-save>${__(
							"Save and next"
					  )}</button>
					<a href="#" data-review-skip>${__("Skip")}</a>`
					: `<button class="btn btn-default btn-sm" data-review-skip>${__(
							"Next"
					  )}</button>`
			}</div>`;
	}

	// A muted status word; only overdue is red
	review_status(status) {
		return `<span class="${status === "overdue" ? "okr-review-late" : ""}">${__(
			status
		)}</span>`;
	}

	// Moves to the next OKR of the desk; false (and a note) after the last one
	step_to_next() {
		const queue = this.review_queue();
		const index = queue.findIndex((okr) => okr.name === this.review.okr);
		if (index + 1 >= queue.length) {
			frappe.show_alert({
				message: __("That was the last OKR of this review."),
				indicator: "green",
			});
			return false;
		}
		this.review.okr = queue[index + 1].name;
		return true;
	}

	next_okr() {
		if (this.step_to_next()) this.render_review();
	}

	// Sends the changed rows and the "No change" rows; without either the OKR is only marked reviewed
	save_review() {
		const okr = this.current_review_okr();
		if (!okr) return;
		// No row the user may update (calculated or locked): Ctrl+Enter moves on
		if (!this.$body.find(".okr-rv-panel tr[data-name]").length) {
			this.next_okr();
			return;
		}
		const before = Object.fromEntries(this.review_rows(okr).map((row) => [row.name, row]));
		const same_text = (a, b) => String(a ?? "").trim() === String(b ?? "").trim();
		const updates = [];
		for (const tr of this.$body.find(".okr-rv-panel tr[data-name]").toArray()) {
			if ($(tr).find("[data-review-same]").attr("aria-pressed") === "true") {
				updates.push({ name: tr.dataset.name, unchanged: 1 });
				continue;
			}
			const update = phamos.okr.read_status_update_row(tr);
			const old = before[update.name];
			const changed =
				flt(update.current_value) !== flt(old.current_value) ||
				(update.current_value === "") !== (old.current_value == null) ||
				flt(update.confidence) !== flt(old.confidence) ||
				!same_text(update.ref_link, old.ref_link) ||
				!same_text(update.notes, old.notes);
			if (changed) updates.push(update);
		}
		// Nothing changed: the OKR counts as reviewed, and its key results stay due (PM, 2026-12-21)
		if (!updates.length) {
			this.reviewed.add(okr.name);
			this.step_to_next();
			this.render_review();
			return;
		}
		frappe
			.call({
				method: "phamos.okr_addon.doctype.okr.okr.check_in",
				args: { okr: okr.name, rows: updates },
				freeze: true,
			})
			.then(() => {
				this.reviewed.add(okr.name);
				this.step_to_next();
				this.load();
			});
	}
}

// "No change" of a key result row in the Review tab (#2363): pressed or not
function press_no_change($button, pressed) {
	$button
		.attr("aria-pressed", pressed)
		.toggleClass("btn-primary", pressed)
		.toggleClass("btn-default", !pressed);
}

// One line per department of the overview (#2363): the key results per status, their average
// confidence, and the people with key results due for an update. OKRs without a department come first.
// A key result without a date counts as on track, as okr_progress_status says for it.
function review_overview_lines(okrs, krs) {
	const by_name = Object.fromEntries(okrs.map((okr) => [okr.name, okr]));
	const lines = new Map();
	for (const okr of okrs) {
		if (!lines.has(okr.department || "")) lines.set(okr.department || "", []);
	}
	for (const kr of krs) {
		const okr = by_name[kr.okr];
		if (okr) lines.get(okr.department || "").push([kr, okr]);
	}
	return [...lines.entries()]
		.sort(([a], [b]) => (a === "" ? -1 : b === "" ? 1 : a.localeCompare(b)))
		.map(([department, pairs]) => {
			const line = { department, overdue: 0, behind: 0, "on track": 0, done: 0 };
			for (const [kr] of pairs) line[kr.status === "no date" ? "on track" : kr.status] += 1;
			const rated = pairs.map(([kr]) => flt(kr.confidence)).filter(Boolean);
			line.confidence = rated.length
				? Math.round(rated.reduce((sum, value) => sum + value, 0) / rated.length)
				: null;
			const due = new Map();
			for (const [kr, okr] of pairs) {
				if (!kr.due || !okr.responsible_person) continue;
				const person = due.get(okr.responsible_person) || {
					user: okr.responsible_person,
					name: okr.responsible_name,
					count: 0,
				};
				person.count += 1;
				due.set(okr.responsible_person, person);
			}
			line.due = [...due.values()].sort((a, b) => a.name.localeCompare(b.name));
			return line;
		});
}
