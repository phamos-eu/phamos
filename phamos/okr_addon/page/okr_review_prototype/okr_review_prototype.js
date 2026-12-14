// PROTOTYPE for phamos/phamos#2360 (option B: OKR map with pace strip). Throwaway: do not merge.
// Three structurally different variants on one route, switchable with ?variant=A|B|C,
// the bar at the bottom, or the left and right arrow keys.

const VARIANTS = {
	A: "Org chart",
	B: "Tree table",
	C: "Pace board",
};
const PACE = {
	"On pace": { colour: "var(--green-500)", pill: "green" },
	Behind: { colour: "var(--orange-500)", pill: "orange" },
	Overdue: { colour: "var(--red-500)", pill: "red" },
	Done: { colour: "var(--blue-500)", pill: "blue" },
	"No date": { colour: "var(--gray-500)", pill: "gray" },
};
const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));

frappe.pages["okr-review-prototype"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("OKR Review (Prototype)"),
		single_column: true,
	});
	new OkrReviewPrototype(page, wrapper);
};

class OkrReviewPrototype {
	constructor(page, wrapper) {
		this.page = page;
		this.wrapper = $(wrapper);
		this.variant = new URLSearchParams(window.location.search).get("variant") || "A";
		this.expanded = new Set();
		this.add_styles();
		this.make_filters();
		this.body = $(
			`<div class="okrp"><div class="okrp-strip"></div><div class="okrp-view"></div></div>`
		).appendTo(page.main);
		this.make_switcher();
		page.set_secondary_action(__("Reload"), () => this.load());
		page.add_inner_button(__("KR Review report"), () =>
			frappe.set_route("query-report", "KR Review Prototype")
		);
		this.load();
	}

	make_filters() {
		const refresh = () => this.render();
		this.f_show = this.page.add_field({
			fieldname: "show",
			label: __("Show"),
			fieldtype: "Select",
			options: ["Open", "Overdue", "All"],
			default: "Open",
			change: refresh,
		});
		this.f_level = this.page.add_field({
			fieldname: "level",
			label: __("Level"),
			fieldtype: "Select",
			options: ["", "Company", "Department", "Team", "User"],
			change: refresh,
		});
		this.f_dept = this.page.add_field({
			fieldname: "department",
			label: __("Department"),
			fieldtype: "Link",
			options: "Department",
			change: refresh,
		});
		this.f_person = this.page.add_field({
			fieldname: "person",
			label: __("Responsible"),
			fieldtype: "Link",
			options: "User",
			change: refresh,
		});
	}

	load() {
		frappe
			.call({ method: "phamos.okr_addon.prototype_2360.get_review_data", type: "GET" })
			.then((r) => {
				this.data = r.message;
				this.render();
			});
	}

	filtered() {
		const show = this.f_show.get_value() || "Open";
		const level = this.f_level.get_value();
		const dept = this.f_dept.get_value();
		const person = this.f_person.get_value();
		const today = this.data.today;
		const okrs = this.data.okrs.filter((o) => {
			if (show === "Open" && o.target_date && o.target_date < today) return false;
			if (show === "Overdue" && o.pace !== "Overdue") return false;
			if (level && o.okr_type !== level) return false;
			if (dept && o.department !== dept) return false;
			if (person && o.responsible_person !== person) return false;
			return true;
		});
		const names = new Set(okrs.map((o) => o.name));
		const krs = this.data.krs.filter((k) => names.has(k.okr));
		return { okrs, krs, names };
	}

	render() {
		if (!this.data) return;
		const f = this.filtered();
		this.render_strip(f);
		const view = this.body.find(".okrp-view").empty();
		if (!f.okrs.length) {
			view.html(
				`<div class="text-muted" style="padding: 40px; text-align: center">${__(
					"No OKRs match these filters."
				)}</div>`
			);
		} else if (this.variant === "B") {
			view.append(this.tree_table(f));
		} else if (this.variant === "C") {
			view.append(this.pace_board(f));
		} else {
			view.append(this.org_chart(f));
		}
		this.switcher
			.find(".okrp-switch-label")
			.text(`${this.variant} (${VARIANTS[this.variant]})`);
	}

	render_strip(f) {
		const count = (list, pace) => list.filter((x) => x.pace === pace).length;
		const tiles = [
			[__("OKRs"), f.okrs.length, "var(--text-color)"],
			[__("On pace"), count(f.okrs, "On pace"), PACE["On pace"].colour],
			[__("Behind"), count(f.okrs, "Behind"), PACE.Behind.colour],
			[__("Overdue KRs"), count(f.krs, "Overdue"), PACE.Overdue.colour],
			[
				__("No update in 14 days"),
				f.okrs.filter((o) => o.stale).length,
				"var(--text-muted)",
			],
		];
		this.body
			.find(".okrp-strip")
			.html(
				tiles
					.map(
						([label, value, colour]) =>
							`<div class="okrp-tile"><div class="okrp-tile-label">${label}</div><div class="okrp-tile-value" style="color:${colour}">${value}</div></div>`
					)
					.join("")
			);
	}

	children_of(f) {
		const kids = {};
		const roots = [];
		const sorted = [...f.okrs].sort(
			(a, b) => a.level - b.level || (a.title > b.title ? 1 : -1)
		);
		for (const o of sorted) {
			if (o.parent_okr && f.names.has(o.parent_okr))
				(kids[o.parent_okr] = kids[o.parent_okr] || []).push(o);
			else roots.push(o);
		}
		return { kids, roots };
	}

	bar(o) {
		const p = PACE[o.pace] || PACE["No date"];
		const tick =
			o.elapsed != null
				? `<i class="okrp-tick" style="left:${o.elapsed}%" title="${__("Time used")}: ${
						o.elapsed
				  }%"></i>`
				: "";
		return `<div class="okrp-bar" title="${__("Progress")} ${o.progress}% (${__("stored")}: ${
			o.stored_progress ?? "-"
		}%)"><span style="width:${Math.min(o.progress, 100)}%;background:${
			p.colour
		}"></span>${tick}</div>`;
	}

	pill(pace) {
		return `<span class="indicator-pill ${(PACE[pace] || PACE["No date"]).pill}">${__(
			pace
		)}</span>`;
	}

	open_link(o) {
		return `<a href="/app/okr/${encodeURIComponent(o.name)}" class="okrp-title">${esc(
			o.title
		)}</a>`;
	}

	// Variant A: org chart. Cards top-down, children under their parent.
	org_chart(f) {
		const { kids, roots } = this.children_of(f);
		const node = (o) => `
			<li>
				<div class="okrp-card" style="border-top-color:${(PACE[o.pace] || PACE["No date"]).colour}">
					<div class="okrp-card-head"><span class="okrp-level">${esc(o.okr_type)}</span>${this.pill(
			o.pace
		)}</div>
					${this.open_link(o)}
					<div class="okrp-meta">${esc(o.responsible_name || "")}${
			o.department ? " · " + esc(o.department) : ""
		}</div>
					${this.bar(o)}
					<div class="okrp-meta">${o.progress}% · ${o.kr_count} KR · ${
			o.target_date ? frappe.datetime.str_to_user(o.target_date) : __("no date")
		}</div>
				</div>
				${kids[o.name] ? `<ul>${kids[o.name].map(node).join("")}</ul>` : ""}
			</li>`;
		return $(`<div class="okrp-org"><ul>${roots.map(node).join("")}</ul></div>`);
	}

	// Variant B: tree table. One line per OKR, indented, with its KRs folded under it.
	tree_table(f) {
		const { kids, roots } = this.children_of(f);
		const krs_by_okr = {};
		for (const k of f.krs) (krs_by_okr[k.okr] = krs_by_okr[k.okr] || []).push(k);
		const rows = [];
		const walk = (o, depth) => {
			const open = this.expanded.has(o.name);
			rows.push(`
				<tr class="okrp-okr-row">
					<td style="padding-left:${12 + depth * 22}px">
						<a class="okrp-toggle" data-name="${esc(o.name)}">${
				krs_by_okr[o.name] ? (open ? "▾" : "▸") : "·"
			}</a>
						${this.open_link(o)}
					</td>
					<td>${esc(o.okr_type)}</td>
					<td>${esc(o.department || "")}</td>
					<td>${esc(o.responsible_name || "")}</td>
					<td style="width:160px">${this.bar(o)}</td>
					<td class="text-right">${o.progress}%</td>
					<td>${this.pill(o.pace)}</td>
					<td>${o.target_date ? frappe.datetime.str_to_user(o.target_date) : ""}</td>
				</tr>`);
			if (open) {
				for (const k of krs_by_okr[o.name] || []) {
					rows.push(`
						<tr class="okrp-kr-row">
							<td style="padding-left:${40 + depth * 22}px">${esc(k.kr_title)}${
						k.linked_okrs.length
							? ` <span class="text-muted">(${__("from")} ${
									k.linked_okrs.length
							  } ${__("child OKR")})</span>`
							: ""
					}</td>
							<td colspan="3" class="text-muted">${k.current ?? "-"} / ${k.target ?? "-"}</td>
							<td>${this.bar({ ...k, progress: k.percent, elapsed: null, stored_progress: null })}</td>
							<td class="text-right">${k.percent}%</td>
							<td>${this.pill(k.pace)}</td>
							<td>${k.due_date ? frappe.datetime.str_to_user(k.due_date) : ""}</td>
						</tr>`);
				}
			}
			for (const c of kids[o.name] || []) walk(c, depth + 1);
		};
		roots.forEach((o) => walk(o, 0));
		const table = $(`
			<table class="table okrp-table">
				<thead><tr><th>${__("OKR")}</th><th>${__("Level")}</th><th>${__("Department")}</th><th>${__(
			"Responsible"
		)}</th><th>${__("Progress")}</th><th></th><th>${__("Status")}</th><th>${__(
			"Target"
		)}</th></tr></thead>
				<tbody>${rows.join("")}</tbody>
			</table>`);
		table.on("click", ".okrp-toggle", (e) => {
			const name = $(e.currentTarget).attr("data-name");
			this.expanded.has(name) ? this.expanded.delete(name) : this.expanded.add(name);
			this.render();
		});
		return table;
	}

	// Variant C: pace board. Columns by status, so the review starts with what needs attention.
	pace_board(f) {
		const columns = ["Overdue", "Behind", "On pace", "Done", "No date"];
		const krs_by_okr = {};
		for (const k of f.krs) (krs_by_okr[k.okr] = krs_by_okr[k.okr] || []).push(k);
		const card = (o) => {
			const late = (krs_by_okr[o.name] || []).filter(
				(k) => k.pace === "Overdue" || k.pace === "Behind"
			);
			return `
				<div class="okrp-card okrp-board-card">
					<div class="okrp-card-head"><span class="okrp-level">${esc(
						o.okr_type
					)}</span><span class="text-muted">${
				o.days_left != null
					? o.days_left < 0
						? `${-o.days_left} ${__("d late")}`
						: `${o.days_left} ${__("d left")}`
					: ""
			}</span></div>
					${this.open_link(o)}
					<div class="okrp-meta">${esc(o.responsible_name || "")}${
				o.department ? " · " + esc(o.department) : ""
			}</div>
					${this.bar(o)}
					${late.map((k) => `<div class="okrp-late">${this.pill(k.pace)} ${esc(k.kr_title)}</div>`).join("")}
				</div>`;
		};
		return $(
			`<div class="okrp-board">${columns
				.map((c) => {
					const items = f.okrs
						.filter((o) => o.pace === c)
						.sort((a, b) => a.level - b.level);
					return `<div class="okrp-col"><div class="okrp-col-head">${this.pill(
						c
					)} <span class="text-muted">${items.length}</span></div>${items
						.map(card)
						.join("")}</div>`;
				})
				.join("")}</div>`
		);
	}

	make_switcher() {
		const keys = Object.keys(VARIANTS);
		const go = (step) => {
			this.variant = keys[(keys.indexOf(this.variant) + step + keys.length) % keys.length];
			const url = new URL(window.location.href);
			url.searchParams.set("variant", this.variant);
			window.history.replaceState(null, "", url);
			this.render();
		};
		this.switcher = $(
			`<div class="okrp-switch"><button class="okrp-prev">←</button><span class="okrp-switch-label"></span><button class="okrp-next">→</button></div>`
		).appendTo(this.wrapper);
		this.switcher.find(".okrp-prev").on("click", () => go(-1));
		this.switcher.find(".okrp-next").on("click", () => go(1));
		$(document).on("keydown.okrp", (e) => {
			if (frappe.get_route_str() !== "okr-review-prototype") return;
			if ($(e.target).is("input, textarea, select, [contenteditable]")) return;
			if (e.key === "ArrowLeft") go(-1);
			if (e.key === "ArrowRight") go(1);
		});
	}

	add_styles() {
		if (document.getElementById("okrp-styles")) return;
		$(`<style id="okrp-styles">
			.okrp { padding-bottom: 80px; }
			.okrp-strip { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; margin: 12px 0 20px; }
			.okrp-tile { background: var(--subtle-fg); border-radius: 8px; padding: 10px 14px; }
			.okrp-tile-label { font-size: 12px; color: var(--text-muted); }
			.okrp-tile-value { font-size: 22px; font-weight: 600; }
			.okrp-bar { position: relative; height: 8px; border-radius: 4px; background: var(--gray-200); margin: 6px 0; }
			.okrp-bar span { display: block; height: 100%; border-radius: 4px; }
			.okrp-tick { position: absolute; top: -3px; width: 2px; height: 14px; background: var(--text-color); }
			.okrp-card { background: var(--card-bg); border: 1px solid var(--border-color); border-top: 3px solid var(--gray-400); border-radius: 8px; padding: 8px 10px; text-align: left; width: 210px; }
			.okrp-card-head { display: flex; justify-content: space-between; align-items: center; font-size: 11px; margin-bottom: 4px; }
			.okrp-level { text-transform: uppercase; letter-spacing: .04em; color: var(--text-muted); }
			.okrp-title { font-weight: 600; display: block; }
			.okrp-meta { font-size: 12px; color: var(--text-muted); }
			.okrp-org { overflow-x: auto; padding: 10px 0; }
			.okrp-org ul { display: flex; justify-content: center; padding-top: 18px; position: relative; margin: 0; padding-left: 0; }
			.okrp-org > ul { padding-top: 0; }
			.okrp-org li { list-style: none; display: flex; flex-direction: column; align-items: center; position: relative; padding: 18px 8px 0; }
			.okrp-org > ul > li { padding-top: 0; }
			.okrp-org li::before, .okrp-org li::after { content: ""; position: absolute; top: 0; right: 50%; width: 50%; height: 18px; border-top: 1px solid var(--gray-400); }
			.okrp-org li::after { right: auto; left: 50%; border-left: 1px solid var(--gray-400); }
			.okrp-org li:only-child::before, .okrp-org li:only-child::after { display: none; }
			.okrp-org li:only-child { padding-top: 0; }
			.okrp-org li:first-child::before, .okrp-org li:last-child::after { border: 0 none; }
			.okrp-org li:last-child::before { border-right: 1px solid var(--gray-400); }
			.okrp-org ul ul::before { content: ""; position: absolute; top: 0; left: 50%; height: 18px; border-left: 1px solid var(--gray-400); }
			.okrp-org > ul > li::before, .okrp-org > ul > li::after { display: none; }
			.okrp-table td, .okrp-table th { vertical-align: middle; }
			.okrp-table .okrp-title { display: inline; }
			.okrp-kr-row td { background: var(--subtle-fg); font-size: 12px; }
			.okrp-toggle { display: inline-block; width: 16px; cursor: pointer; color: var(--text-muted); }
			.okrp-board { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; }
			.okrp-col { background: var(--subtle-fg); border-radius: 8px; padding: 8px; min-height: 200px; }
			.okrp-col-head { margin-bottom: 8px; }
			.okrp-board-card { width: auto; margin-bottom: 8px; }
			.okrp-late { font-size: 11px; margin-top: 4px; }
			.okrp-switch { position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%); z-index: 1050; display: flex; align-items: center; gap: 10px; background: #1f272e; color: #fff; border-radius: 999px; padding: 6px 10px; box-shadow: 0 4px 14px rgba(0,0,0,.25); font-size: 13px; }
			.okrp-switch button { background: transparent; border: 0; color: #fff; font-size: 16px; padding: 0 6px; cursor: pointer; }
			.okrp-switch-label::before { content: "PROTOTYPE · "; opacity: .6; }
		</style>`).appendTo(document.head);
	}
}
