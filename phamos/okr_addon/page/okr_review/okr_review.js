// Copyright (c) 2026, Phamos and contributors
// For license information, please see license.txt

// OKR Review (#2360): filters, a status strip, the OKRs as an org chart ("Map") and their
// key results as a list ("Key Results"). The data comes from okr_review.get_review_data.
// A card's icon buttons open the pop-ups of okr_dialogs.bundle.js (#2392).

const OKR_REVIEW_STATUS = {
	overdue: { color: "var(--red-500)", pill: "red", order: 0 },
	behind: { color: "var(--orange-500)", pill: "orange", order: 1 },
	"on track": { color: "var(--blue-500)", pill: "blue", order: 2 },
	"no date": { color: "var(--gray-500)", pill: "gray", order: 3 },
	done: { color: "var(--green-500)", pill: "green", order: 4 },
};
const OKR_REVIEW_FILTERS = ["show", "level", "department", "person", "tab", "krs"];
// Allowed values of the URL parameters with a fixed set; the first one is the default
const OKR_REVIEW_CHOICES = {
	show: ["open", "overdue", "all"],
	tab: ["map", "krs"],
	krs: ["current", "overdue", "all"],
};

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
		this.make_filters();
		this.$body = $(`<div class="okr-review">
				<div class="okr-review-strip"></div>
				<div class="okr-review-tabs btn-group"></div>
				<div class="okr-review-view"></div>
			</div>`).appendTo(page.main);
		this.$body.on("click", "[data-tab]", (e) =>
			this.set_state({ tab: $(e.currentTarget).data("tab") })
		);
		this.$body.on("click", "[data-krs]", (e) =>
			this.set_state({ krs: $(e.currentTarget).data("krs") })
		);
		this.$body.on("click", "[data-overdue-krs]", () =>
			this.set_state({ tab: "krs", krs: "overdue" })
		);
		this.$body.on("click", "[data-okr-action]", (e) => {
			const { okrAction, okr } = e.currentTarget.dataset;
			frappe.require("okr_dialogs.bundle.js", () => {
				if (okrAction === "child") phamos.okr.create_child_okr(okr);
				else phamos.okr.open_status_update(okr, () => this.load());
			});
		});
		page.set_secondary_action(__("Refresh"), () => this.load());
	}

	// Each visit: a URL with filters (a shared link) sets them, a bare URL gets the current ones.
	show() {
		if (window.location.search) {
			this.state = this.read_url();
			for (const [fieldname, field] of Object.entries(this.fields)) {
				field.set_input(this.state[fieldname] || "");
			}
		}
		this.write_url();
		this.load();
	}

	read_url() {
		const params = new URLSearchParams(window.location.search);
		const state = {};
		for (const key of OKR_REVIEW_FILTERS) {
			const value = params.get(key) || "";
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
		Object.assign(this.state, changes);
		this.write_url();
		this.render();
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

	// The OKRs that match the filters, plus the OKRs above them as greyed context.
	visible() {
		const { show, level, department, person } = this.state;
		const today = this.data.today;
		const by_name = Object.fromEntries(this.data.okrs.map((okr) => [okr.name, okr]));
		const matches = this.data.okrs.filter(
			(okr) =>
				(show !== "open" || !okr.target_date || okr.target_date >= today) &&
				(show !== "overdue" || okr.status === "overdue") &&
				(!level || okr.okr_type === level) &&
				(!department || okr.department === department) &&
				(!person || okr.responsible_person === person)
		);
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
		const names = new Set(matches.map((okr) => okr.name));
		const krs = this.data.krs.filter((kr) => names.has(kr.okr));
		this.render_strip(matches, krs);
		this.render_tabs();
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
		// The overdue key results tile opens their list: the default "current" list leaves them out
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
			[
				__("No change in 14 days"),
				okrs.filter((okr) => okr.stale).length,
				"var(--text-muted)",
			],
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
			.html(tab("map", __("Map")) + tab("krs", __("Key Results")));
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
		const by_name = Object.fromEntries(this.data.okrs.map((okr) => [okr.name, okr]));
		const view = this.state.krs;
		const rows = krs
			.filter(
				(kr) =>
					view === "all" ||
					(view === "overdue" && kr.status === "overdue") ||
					(view === "current" && ["on track", "behind", "no date"].includes(kr.status))
			)
			.sort(
				(a, b) =>
					OKR_REVIEW_STATUS[a.status].order - OKR_REVIEW_STATUS[b.status].order ||
					(a.days_left ?? 99999) - (b.days_left ?? 99999)
			);
		const esc = frappe.utils.escape_html;
		const toggle = (key, label) =>
			`<button class="btn btn-xs ${
				view === key ? "btn-primary" : "btn-default"
			}" data-krs="${key}">${label}</button>`;
		const number = (value) => (value == null ? "–" : format_number(value, null, 1));
		const body = rows
			.map((kr) => {
				const okr = by_name[kr.okr];
				const late = kr.days_left != null && kr.days_left < 0;
				return `
					<tr>
						<td>${this.pill(kr.status)}</td>
						<td>${esc(kr.title || "")}</td>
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
				<div class="btn-group okr-review-kr-filter">
					${toggle("current", __("Current"))}${toggle("overdue", __("Overdue"))}${toggle("all", __("All"))}
				</div>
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
}
