// PROTOTYPE for phamos/phamos#2363 (OKR review mode). Throwaway: do not merge.
// Question: which layout fits a regular OKR review? Five variants on the existing OKR Review page,
// switchable with ?variant=A|B|C|D|E (empty = the page as it is today), the bar at the bottom, or the
// left and right arrow keys. ?data=site shows this site's OKRs instead of the sample data.
// Nothing is saved: updates live in the browser until a reload. The "Saved in this test" list shows them.

const OKRP_VARIANTS = {
	"": "Page today",
	A: "My updates",
	B: "One by one",
	C: "Review desk",
	D: "Gaps board",
	E: "Overview + desk",
};
const OKRP_DUE_DAYS = 7;
const okrp_esc = (value) => frappe.utils.escape_html(value == null ? "" : String(value));
const okrp_num = (value) =>
	value == null || value === "" ? "–" : format_number(flt(value), null, flt(value) % 1 ? 1 : 0);
const okrp_date = (value) => (value ? frappe.datetime.str_to_user(value) : "–");

class OkrReviewPrototype {
	constructor(review) {
		this.review = review;
		this.drafts = {};
		this.log = [];
		this.reviewed = new Set();
		this.add_styles();
		this.$view = $(`<div class="okrp"></div>`).appendTo(review.page.main).hide();
		this.$log = $(`<div class="okrp-log"></div>`).appendTo(review.page.main).hide();
		this.make_bar();
		this.bind();
	}

	get variant() {
		return this.review.state.variant in OKRP_VARIANTS ? this.review.state.variant : "";
	}

	// Returns true when a variant was drawn, so the page skips its own view.
	render() {
		const active = Boolean(this.variant);
		const source = this.review.state.data === "site" ? "site" : "sample";
		if (active && this.source !== source) this.load_data(source);
		this.render_bar();
		this.review.$body.toggle(!active);
		this.review.page.page_form.toggle(!active);
		this.$view.toggle(active);
		this.$log.toggle(active);
		if (!active) return false;
		this.$view.html(this[`variant_${this.variant}`]());
		this.show_count();
		this.render_log();
		return true;
	}

	// ---------------------------------------------------------------- data

	load_data(source) {
		this.source = source;
		const raw = source === "site" ? this.review.data : okrp_sample();
		this.today = this.review.data.today;
		this.okrs = raw.okrs.map((okr) => ({ ...okr }));
		this.krs = raw.krs.map((kr) => ({ ...kr, history: [...(kr.history || [])] }));
		this.okr_by_name = Object.fromEntries(this.okrs.map((okr) => [okr.name, okr]));
		this.kr_by_id = Object.fromEntries(this.krs.map((kr) => [kr.id, kr]));
		this.people = [
			...new Map(
				this.okrs
					.filter((okr) => okr.responsible_person)
					.map((okr) => [okr.responsible_person, okr.responsible_name])
			),
		].sort((x, y) => x[1].localeCompare(y[1]));
		this.departments = [
			...new Set(this.okrs.map((okr) => okr.department).filter(Boolean)),
		].sort();
		const me =
			this.people.find(([user]) => user === frappe.session.user) ||
			this.people.find(([user]) => this.krs_of_person(user).length);
		const department = this.departments.includes("Sales") ? "Sales" : this.departments[0];
		this.a = { person: me ? me[0] : "" };
		this.b = { index: 0, person: this.a.person, queue: null, result: {} };
		this.c = { scope: department ? `d:${department}` : "", order: "urgent", okr: null };
		this.e = { screen: "overview", scope: this.c.scope, order: "urgent", okr: null };
		this.drafts = {};
		this.log = [];
		this.reviewed.clear();
	}

	days_since(date) {
		return date ? frappe.datetime.get_day_diff(this.today, date) : null;
	}

	is_due(kr) {
		const days = this.days_since(kr.last_check_in);
		return days === null || days >= OKRP_DUE_DAYS;
	}

	ago(kr) {
		const days = this.days_since(kr.last_check_in);
		if (days === null) return "never updated";
		return days === 0 ? "updated today" : `updated ${days} day${days === 1 ? "" : "s"} ago`;
	}

	by_urgency(x, y) {
		return (
			OKR_REVIEW_STATUS[x.status].order - OKR_REVIEW_STATUS[y.status].order ||
			String(x.target_date || "9999").localeCompare(String(y.target_date || "9999"))
		);
	}

	krs_of(okr) {
		return this.krs.filter((kr) => kr.okr === okr.name);
	}

	// Open key results that a person can update by hand, most urgent first. "" = everyone's.
	krs_of_person(person) {
		return this.krs
			.filter(
				(kr) =>
					!kr.fed &&
					kr.status !== "done" &&
					(!person || this.okr_by_name[kr.okr].responsible_person === person)
			)
			.sort((x, y) => this.by_urgency(x, y));
	}

	percent(kr, value) {
		const span = flt(kr.target) - flt(kr.baseline);
		if (!span) return flt(value) >= flt(kr.target) ? 100 : 0;
		return Math.min(Math.max(((flt(value) - flt(kr.baseline)) / span) * 100, 0), 100);
	}

	status_of(percent, due, time_used) {
		if (percent >= 100) return "done";
		if (!due) return "no date";
		if (due < this.today) return "overdue";
		return percent < (time_used || 0) - 10 ? "behind" : "on track";
	}

	draft(kr) {
		return (
			this.drafts[kr.id] || {
				current: kr.current ?? "",
				confidence: kr.confidence || "",
				note: "",
				unchanged: false,
			}
		);
	}

	set_draft(id, changes) {
		this.drafts[id] = { ...this.draft(this.kr_by_id[id]), ...changes };
	}

	is_changed(kr) {
		const d = this.drafts[kr.id];
		return Boolean(
			d &&
				(d.unchanged ||
					d.note.trim() ||
					(d.current !== "" && flt(d.current) !== flt(kr.current)) ||
					(d.confidence !== "" && flt(d.confidence) !== flt(kr.confidence)))
		);
	}

	// The save of the real page would call check_in (okr.py); here it changes the copy in memory.
	save(krs) {
		const changed = krs.filter((kr) => this.is_changed(kr));
		const wrong = changed.find((kr) => {
			const { confidence } = this.drafts[kr.id];
			return confidence !== "" && (flt(confidence) < 1 || flt(confidence) > 100);
		});
		if (wrong) {
			frappe.show_alert({
				message: okrp_esc(`${wrong.title}: confidence is 1 to 100 %`),
				indicator: "red",
			});
			return false;
		}
		changed.forEach((kr) => this.save_one(kr));
		return true;
	}

	save_one(kr) {
		const d = this.drafts[kr.id];
		const okr = this.okr_by_name[kr.okr];
		const before = { current: kr.current, confidence: kr.confidence, percent: kr.percent };
		const note = d.note.trim();
		kr.current = d.current === "" ? kr.current : flt(d.current);
		kr.confidence = d.confidence === "" ? kr.confidence : flt(d.confidence);
		kr.percent = this.percent(kr, kr.current);
		kr.status = this.status_of(kr.percent, kr.target_date, okr.time_used);
		kr.last_check_in = this.today;
		if (note) kr.notes = note;
		kr.history.unshift({
			date: this.today,
			current: kr.current,
			confidence: kr.confidence,
			note,
		});
		// Simplified: the OKRs above this one keep their values in the prototype
		const siblings = this.krs_of(okr);
		const change = (kr.percent - before.percent) / siblings.length;
		okr.progress = Math.min(Math.max(okr.progress + change, 0), 100);
		okr.confidence =
			siblings.reduce((sum, row) => sum + flt(row.confidence), 0) / siblings.length;
		okr.status = this.status_of(okr.progress, okr.target_date, okr.time_used);
		const what = d.unchanged
			? "no change"
			: `value ${okrp_num(before.current)} → ${okrp_num(kr.current)}, ` +
			  `confidence ${okrp_num(before.confidence)} → ${okrp_num(kr.confidence)} %`;
		this.log.unshift(`${okr.title} › ${kr.title}: ${what}${note ? `, "${note}"` : ""}`);
		delete this.drafts[kr.id];
	}

	// ---------------------------------------------------------------- shared bits

	options(list, selected) {
		return list
			.map(
				([value, label]) =>
					`<option value="${okrp_esc(value)}" ${
						value === selected ? "selected" : ""
					}>${okrp_esc(label)}</option>`
			)
			.join("");
	}

	select(key, list) {
		const [variant, field] = key.split(".");
		return `<select class="form-control input-xs" data-set="${key}">${this.options(
			list,
			this[variant][field]
		)}</select>`;
	}

	pill(status) {
		return this.review.pill(status);
	}

	bar(item, time_used = null) {
		const color = OKR_REVIEW_STATUS[item.status].color;
		return this.review.bar(item.percent ?? item.progress, color, time_used);
	}

	input(kr, field) {
		return `<input type="number" step="any" class="form-control input-xs" data-kr="${okrp_esc(
			kr.id
		)}" data-field="${field}" value="${okrp_esc(
			this.draft(kr)[field]
		)}" aria-label="${field}">`;
	}

	note(kr, rows = 1) {
		return `<textarea rows="${rows}" class="form-control input-xs" data-kr="${okrp_esc(
			kr.id
		)}" data-field="note" aria-label="note" placeholder="What changed?">${okrp_esc(
			this.draft(kr).note
		)}</textarea>`;
	}

	same_button(kr) {
		const on = this.draft(kr).unchanged;
		return `<button class="btn btn-xs ${
			on ? "btn-primary" : "btn-default"
		}" data-same="${okrp_esc(kr.id)}" aria-pressed="${on}">No change</button>`;
	}

	// The input cells of a key result row, the same in A and C
	input_cells(kr, note_rows) {
		return `
			<td><div class="okrp-value">${this.input(kr, "current")}<span>/ ${okrp_num(
			kr.target
		)}</span></div></td>
			<td><div class="okrp-value">${this.input(kr, "confidence")}<span>%</span></div></td>
			<td>${this.note(kr, note_rows)}</td>`;
	}

	// ---------------------------------------------------------------- A: one list, save once

	variant_A() {
		const krs = this.krs_of_person(this.a.person);
		const due = krs.filter((kr) => this.is_due(kr));
		const recent = krs.filter((kr) => !this.is_due(kr));
		const row = (kr) => `
			<tr class="${this.is_changed(kr) ? "okrp-changed" : ""}" data-row="${okrp_esc(kr.id)}">
				<td><b>${okrp_esc(kr.title)}</b>
					<div class="okrp-muted">${okrp_esc(this.okr_by_name[kr.okr].title)}</div></td>
				<td>${this.pill(kr.status)}<div class="okrp-muted">due ${okrp_date(kr.target_date)}</div></td>
				${this.input_cells(kr, 1)}
				<td>${this.same_button(kr)}<div class="okrp-muted">${this.ago(kr)}</div></td>
			</tr>`;
		const table = (rows) => `
			<table class="table okrp-table">
				<colgroup><col style="width:25%"><col style="width:13%"><col style="width:15%">
					<col style="width:11%"><col style="width:21%"><col style="width:15%"></colgroup>
				<thead><tr><th>Key result</th><th>Status</th><th>Current / target</th>
					<th>Confidence</th><th>Note</th><th></th></tr></thead>
				<tbody>${rows.map(row).join("")}</tbody>
			</table>`;
		return `
			<div class="okrp-head">
				<label>Viewing as ${this.select("a.person", this.people)}</label>
				<span class="okrp-muted">${due.length} of ${krs.length} key results need an update</span>
			</div>
			${due.length ? table(due) : `<div class="okr-review-empty">All key results are up to date.</div>`}
			${
				recent.length
					? `<h5 class="okrp-muted">Updated in the last ${OKRP_DUE_DAYS} days</h5>${table(
							recent
					  )}`
					: ""
			}
			<div class="okrp-foot">
				<button class="btn btn-primary btn-sm" data-act="save-a">Save all</button>
				<span class="okrp-muted" data-count></span>
			</div>`;
	}

	// ---------------------------------------------------------------- B: one key result per screen

	// The queue is fixed when the review starts, so a save doesn't reorder it
	b_queue() {
		if (!this.b.queue) {
			this.b.queue = this.krs_of_person(this.b.person).map((kr) => kr.id);
			this.b.index = 0;
			this.b.result = {};
		}
		return this.b.queue;
	}

	variant_B() {
		const queue = this.b_queue();
		const head = `<div class="okrp-head"><label>Key results of ${this.select("b.person", [
			["", "Everyone"],
			...this.people,
		])}</label></div>`;
		if (this.b.index >= queue.length) return head + this.b_end(queue);
		const dots = queue
			.map(
				(id, i) =>
					`<i class="${i === this.b.index ? "now" : this.b.result[id] || ""}"></i>`
			)
			.join("");
		return `${head}<div class="okrp-dots">${dots}</div>${this.b_step(queue)}`;
	}

	b_end(queue) {
		const count = (result) =>
			Object.values(this.b.result).filter((value) => value === result).length;
		return `<div class="okrp-step text-center">
			<h3>${queue.length ? "Review done" : "No open key results"}</h3>
			<p>${count("saved")} updated, ${count("skipped")} skipped</p>
			<button class="btn btn-default btn-sm" data-act="restart-b">Start again</button>
		</div>`;
	}

	b_step(queue) {
		const kr = this.kr_by_id[queue[this.b.index]];
		const okr = this.okr_by_name[kr.okr];
		const confidence = this.draft(kr).confidence || 70;
		const history = kr.history
			.slice(0, 3)
			.map(
				(h) =>
					`<li><b>${okrp_date(h.date)}</b>: ${okrp_num(
						h.current
					)}, confidence ${okrp_num(h.confidence)} %${
						h.note ? `<br>${okrp_esc(h.note)}` : ""
					}</li>`
			)
			.join("");
		return `
			<div class="okrp-step">
				<div class="okrp-muted">${this.b.index + 1} of ${queue.length} · ${okrp_esc(okr.title)} ·
					${okrp_esc(okr.responsible_name || "no responsible person")}</div>
				<h3>${okrp_esc(kr.title)} ${this.pill(kr.status)}</h3>
				${this.bar(kr, okr.time_used)}
				<div class="okrp-muted">Start ${okrp_num(kr.baseline)} · target ${okrp_num(kr.target)} ·
					due ${okrp_date(kr.target_date)} · ${this.ago(kr)}</div>
				<div class="okrp-big">
					<label>Current value${this.input(kr, "current")}</label>
					<label>Confidence <b data-conf>${okrp_num(confidence)} %</b>
						<input type="range" min="1" max="100" value="${okrp_esc(confidence)}"
							data-kr="${okrp_esc(kr.id)}" data-field="confidence"></label>
				</div>
				<label class="okrp-full">Note${this.note(kr, 3)}</label>
				${history ? `<ul class="okrp-history">${history}</ul>` : ""}
				<div class="okrp-foot">
					<button class="btn btn-default btn-sm" data-act="back-b">Back</button>
					<button class="btn btn-default btn-sm" data-act="skip-b">Skip</button>
					<button class="btn btn-default btn-sm" data-act="same-b">No change</button>
					<button class="btn btn-primary btn-sm" data-act="save-b">Save and next</button>
				</div>
			</div>`;
	}

	step_b(result) {
		this.b.result[this.b.queue[this.b.index]] = result;
		this.b.index += 1;
	}

	// ---------------------------------------------------------------- C: queue left, one OKR right

	c_queue(s = this.c) {
		const kind = s.scope.slice(0, 1);
		const value = s.scope.slice(2);
		const okrs = this.okrs.filter(
			(okr) =>
				(okr.status !== "done" || this.reviewed.has(okr.name)) &&
				(!kind ||
					(kind === "d" && okr.department === value) ||
					(kind === "p" && okr.responsible_person === value))
		);
		if (s.order === "tree") return okrs;
		// The order stays as it was at the start, also when a save changes a status
		s.rank ||= Object.fromEntries(
			[...this.okrs]
				.sort((x, y) => this.by_urgency(x, y))
				.map((okr, index) => [okr.name, index])
		);
		return okrs.sort((x, y) => s.rank[x.name] - s.rank[y.name]);
	}

	depth(okr) {
		let depth = 0;
		let parent = this.okr_by_name[okr.parent_okr];
		while (parent && depth < 6) {
			depth += 1;
			parent = this.okr_by_name[parent.parent_okr];
		}
		return depth;
	}

	variant_C() {
		const queue = this.c_queue();
		const okr = queue.find((item) => item.name === this.c.okr) || queue[0];
		this.c.okr = okr?.name;
		const done = queue.filter((item) => this.reviewed.has(item.name)).length;
		const scopes = [
			["", "All OKRs"],
			...this.departments.map((name) => [`d:${name}`, `Department: ${name}`]),
			...this.people.map(([user, name]) => [`p:${user}`, `Person: ${name}`]),
		];
		const orders = [
			["urgent", "Most urgent first"],
			["tree", "Company first (tree)"],
		];
		const list = queue
			.map((item) => {
				const indent = this.c.order === "tree" ? 10 + this.depth(item) * 14 : 10;
				return `<button class="okrp-item ${item === okr ? "active" : ""}"
					data-okr="${okrp_esc(item.name)}" style="padding-left:${indent}px">
					<span><b>${okrp_esc(item.title)}</b>${
					this.reviewed.has(item.name) ? ` <span class="okrp-ok">✓</span>` : ""
				}</span>
					<span class="okrp-muted">${this.pill(item.status)} ${okrp_esc(
					item.responsible_name || ""
				)}</span></button>`;
			})
			.join("");
		return `
			<div class="okrp-head">
				<label>Review ${this.select("c.scope", scopes)}</label>
				<label>Order ${this.select("c.order", orders)}</label>
				<span class="okrp-muted">${done} of ${queue.length} reviewed</span>
			</div>
			<div class="okrp-desk">
				<div class="okrp-queue">${list}</div>
				<div class="okrp-panel">${okr ? this.c_panel(okr, queue) : "No OKRs in this review."}</div>
			</div>`;
	}

	c_row(kr) {
		const note = kr.history[0]?.note || kr.notes;
		const info = `<td><b>${okrp_esc(kr.title)}</b> ${this.pill(kr.status)}${this.bar(kr)}
			<div class="okrp-muted">${this.ago(kr)}${note ? `: ${okrp_esc(note)}` : ""}</div></td>`;
		if (kr.fed)
			return `<tr>${info}<td>${okrp_num(kr.percent)} %</td><td>${okrp_num(
				kr.confidence
			)} %</td><td colspan="2" class="okrp-muted">Calculated from child OKRs</td></tr>`;
		return `<tr class="${this.is_changed(kr) ? "okrp-changed" : ""}" data-row="${okrp_esc(
			kr.id
		)}">${info}${this.input_cells(kr, 2)}<td>${this.same_button(kr)}</td></tr>`;
	}

	c_panel(okr, queue) {
		const parent = this.okr_by_name[okr.parent_okr];
		const krs = this.krs_of(okr);
		const percent = (value) => (value ? `${Math.round(value)} %` : "–");
		const table = `
			<table class="table okrp-table">
				<colgroup><col style="width:34%"><col style="width:19%"><col style="width:13%">
					<col style="width:20%"><col style="width:14%"></colgroup>
				<thead><tr><th>Key result</th><th>Current / target</th><th>Confidence</th>
					<th>Note</th><th></th></tr></thead>
				<tbody>${krs.map((kr) => this.c_row(kr)).join("")}</tbody>
			</table>`;
		return `
			<div class="okrp-muted">${okrp_esc(okr.okr_type || "")}${
			parent ? ` · part of ${okrp_esc(parent.title)}` : ""
		}</div>
			<h3>${okrp_esc(okr.title)} ${this.pill(okr.status)}</h3>
			<div class="okrp-facts">
				<span>${okrp_esc(okr.responsible_name || "No responsible person")}</span>
				<span>Progress <b>${Math.round(okr.progress)} %</b></span>
				<span>Time used <b>${percent(okr.time_used)}</b></span>
				<span>Confidence <b>${percent(okr.confidence)}</b></span>
				<span>Due <b>${okrp_date(okr.target_date)}</b></span>
			</div>
			${this.bar(okr, okr.time_used)}
			${krs.length ? table : `<div class="okr-review-empty">This OKR has no key results.</div>`}
			<div class="okrp-foot">
				<button class="btn btn-default btn-sm" data-act="prev-c"
					${queue.indexOf(okr) ? "" : "disabled"}>Previous</button>
				<button class="btn btn-default btn-sm" data-act="skip-c">Skip</button>
				<button class="btn btn-primary btn-sm" data-act="save-c">Save and next</button>
				<span class="okrp-muted" data-count></span>
			</div>`;
	}

	move_c(step) {
		const queue = this.c_queue();
		const index = queue.findIndex((okr) => okr.name === this.c.okr) + step;
		if (index >= queue.length) {
			frappe.show_alert({
				message: "That was the last OKR of this review.",
				indicator: "green",
			});
			return;
		}
		this.c.okr = queue[Math.max(index, 0)].name;
	}

	// ---------------------------------------------------------------- D: who and what needs attention

	missing(krs) {
		return krs.filter((kr) => !kr.fed && kr.status !== "done" && this.is_due(kr));
	}

	variant_D() {
		const total = (status) => this.krs.filter((kr) => kr.status === status).length;
		const tile = (label, value, color) => `
			<div class="okr-review-tile"><div class="okr-review-tile-label">${label}</div>
				<div class="okr-review-tile-value" style="color:${color}">${value}</div></div>`;
		const rows = [null, ...this.departments].map((name) => this.d_row(name)).join("");
		const worst = this.krs
			.filter((kr) => kr.status === "overdue" || (kr.confidence && kr.confidence < 50))
			.sort((x, y) => flt(x.confidence) - flt(y.confidence))
			.slice(0, 5)
			.map((kr) => {
				const okr = this.okr_by_name[kr.okr];
				return `<li><a href="#" data-goto="${okrp_esc(okr.name)}">${okrp_esc(
					okr.title
				)} › ${okrp_esc(kr.title)}</a> ${this.pill(kr.status)}
					<span class="okrp-muted">confidence ${okrp_num(kr.confidence)} %, ${this.ago(kr)}</span></li>`;
			})
			.join("");
		return `
			<div class="okrp-tiles">
				${tile("Update missing", this.missing(this.krs).length, "var(--text-color)")}
				${tile("Overdue key results", total("overdue"), OKR_REVIEW_STATUS.overdue.color)}
				${tile("Behind", total("behind"), OKR_REVIEW_STATUS.behind.color)}
				${tile("On track", total("on track"), OKR_REVIEW_STATUS["on track"].color)}
			</div>
			<table class="table okrp-table">
				<colgroup><col style="width:18%"><col style="width:9%"><col style="width:9%">
					<col style="width:9%"><col style="width:9%"><col style="width:15%"><col style="width:31%"></colgroup>
				<thead><tr><th>Department</th><th>Overdue</th><th>Behind</th><th>On track</th>
					<th>Done</th><th>Confidence</th><th>No update for ${OKRP_DUE_DAYS} days</th></tr></thead>
				<tbody>${rows}</tbody>
			</table>
			${worst ? `<h5>Look at these first</h5><ul class="okrp-worst">${worst}</ul>` : ""}`;
	}

	// Key results per department; null = OKRs without a department, such as the company's
	d_row(department) {
		const okrs = this.okrs.filter((okr) => (okr.department || null) === department);
		if (!okrs.length) return "";
		const krs = okrs.flatMap((okr) => this.krs_of(okr));
		const cells = ["overdue", "behind", "on track", "done"]
			.map((status) => {
				const count = krs.filter((kr) => kr.status === status).length;
				const pill = OKR_REVIEW_STATUS[status].pill;
				return `<td>${
					count
						? `<span class="indicator-pill ${pill} no-indicator-dot">${count}</span>`
						: `<span class="okrp-muted">0</span>`
				}</td>`;
			})
			.join("");
		const name = department
			? `<a href="#" data-dept="${okrp_esc(department)}"><b>${okrp_esc(department)}</b></a>`
			: "<b>No department</b>";
		return `<tr><td>${name}</td>${cells}<td>${this.d_confidence(krs)}</td>
			<td>${this.d_people(krs) || `<span class="okrp-ok">All up to date</span>`}</td></tr>`;
	}

	d_confidence(krs) {
		const average = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;
		const rated = krs.filter((kr) => flt(kr.confidence));
		if (!rated.length) return "–";
		const text = `${Math.round(average(rated.map((kr) => flt(kr.confidence))))} %`;
		const pairs = rated.filter((kr) => kr.history.length > 1);
		if (!pairs.length) return text;
		const change = Math.round(
			average(
				pairs.map((kr) => flt(kr.history[0].confidence) - flt(kr.history[1].confidence))
			)
		);
		if (!change) return `${text} <span class="okrp-muted">→ steady</span>`;
		return change > 0
			? `${text} <span class="okrp-ok">↑ ${change}</span>`
			: `${text} <span class="okr-review-late">↓ ${-change}</span>`;
	}

	d_people(krs) {
		const people = {};
		for (const kr of this.missing(krs)) {
			const okr = this.okr_by_name[kr.okr];
			const user = okr.responsible_person || "";
			people[user] ||= { name: okr.responsible_name || "Nobody responsible", count: 0 };
			people[user].count += 1;
		}
		return Object.entries(people)
			.map(([user, { name, count }]) =>
				user
					? `<a href="#" data-person="${okrp_esc(user)}">${okrp_esc(
							name
					  )} (${count})</a>`
					: `<span class="okrp-muted">${name} (${count})</span>`
			)
			.join(", ");
	}

	// ---------------------------------------------------------------- E: overview (D) opens a review desk (C) with A's rows

	// Muted status word; only overdue gets a colour
	e_status(status) {
		return status === "overdue"
			? `<span class="okr-review-late">overdue</span>`
			: `<span class="okrp-muted">${okrp_esc(status)}</span>`;
	}

	e_open(scope, okr = null) {
		Object.assign(this.e, { screen: "review", scope, okr, rank: null });
		window.scrollTo(0, 0);
	}

	variant_E() {
		return this.e.screen === "review" ? this.e_review() : this.e_overview();
	}

	e_overview() {
		const rows = [null, ...this.departments].map((name) => this.e_row(name)).join("");
		const missing = this.missing(this.krs).length;
		const first = this.krs
			.filter((kr) => kr.status === "overdue" || (kr.confidence && kr.confidence < 50))
			.sort((x, y) => flt(x.confidence) - flt(y.confidence))
			.slice(0, 5)
			.map((kr) => {
				const okr = this.okr_by_name[kr.okr];
				return `<li><a href="#" data-eopen="" data-eokr="${okrp_esc(okr.name)}">${okrp_esc(
					okr.title
				)} › ${okrp_esc(kr.title)}</a> ${this.e_status(kr.status)}
					<span class="okrp-muted">· confidence ${okrp_num(kr.confidence)} % · ${this.ago(kr)}</span></li>`;
			})
			.join("");
		const me = this.people.find(([user]) => user === this.a.person);
		return `
			<div class="okrp-head">
				<h4 class="okrp-title">OKR overview</h4>
				<span class="okrp-muted">${
					missing
						? `${missing} key results without an update for ${OKRP_DUE_DAYS} days`
						: "All key results are up to date"
				}</span>
				<span class="okrp-grow"></span>
				<a href="#" data-eopen="">All OKRs</a>
				${
					me
						? `<button class="btn btn-default btn-sm" data-eopen="p:${okrp_esc(
								me[0]
						  )}">Review my OKRs</button>`
						: ""
				}
			</div>
			<table class="table okrp-table">
				<colgroup><col style="width:20%"><col style="width:9%"><col style="width:9%">
					<col style="width:9%"><col style="width:9%"><col style="width:12%"><col style="width:32%"></colgroup>
				<thead><tr><th>Department</th><th>Overdue</th><th>Behind</th><th>On track</th>
					<th>Done</th><th>Confidence</th><th>No update for ${OKRP_DUE_DAYS} days</th></tr></thead>
				<tbody>${rows}</tbody>
			</table>
			${
				first
					? `<h5 class="okrp-muted">Look at these first</h5><ul class="okrp-worst">${first}</ul>`
					: ""
			}
			<div class="okrp-muted" style="margin-top:8px">Viewing as ${okrp_esc(
				me ? me[1] : "nobody"
			)} (change it in A)</div>`;
	}

	// One department; null = OKRs without a department, such as the company's
	e_row(department) {
		const okrs = this.okrs.filter((okr) => (okr.department || null) === department);
		if (!okrs.length) return "";
		const krs = okrs.flatMap((okr) => this.krs_of(okr));
		const cells = ["overdue", "behind", "on track", "done"]
			.map((status) => {
				const count = krs.filter((kr) => kr.status === status).length;
				if (!count) return `<td class="okrp-muted">0</td>`;
				return status === "overdue"
					? `<td class="okr-review-late"><b>${count}</b></td>`
					: `<td>${count}</td>`;
			})
			.join("");
		const name = department
			? `<a href="#" data-eopen="d:${okrp_esc(department)}">${okrp_esc(department)}</a>`
			: `<span class="okrp-muted">No department</span>`;
		const people = this.d_people(krs).replace(/data-person="/g, 'data-eopen="p:');
		return `<tr><td>${name}</td>${cells}<td>${this.d_confidence(krs)}</td>
			<td>${people || `<span class="okrp-muted">All up to date</span>`}</td></tr>`;
	}

	e_review() {
		const queue = this.c_queue(this.e);
		const okr = queue.find((item) => item.name === this.e.okr) || queue[0];
		this.e.okr = okr?.name;
		const done = queue.filter((item) => this.reviewed.has(item.name)).length;
		const scopes = [
			["", "All OKRs"],
			...this.departments.map((name) => [`d:${name}`, `Department: ${name}`]),
			...this.people.map(([user, name]) => [`p:${user}`, `Person: ${name}`]),
		];
		const orders = [
			["urgent", "Most urgent first"],
			["tree", "Company first (tree)"],
		];
		const list = queue
			.map((item) => {
				const indent = this.e.order === "tree" ? 10 + this.depth(item) * 14 : 10;
				return `<button class="okrp-item ${item === okr ? "active" : ""}"
					data-eokr="${okrp_esc(item.name)}" style="padding-left:${indent}px">
					<span>${okrp_esc(item.title)}${
					this.reviewed.has(item.name) ? ` <span class="okrp-ok">✓</span>` : ""
				}</span>
					<span class="okrp-muted">${okrp_esc(item.responsible_name || "Nobody")} · ${this.e_status(
					item.status
				)}</span></button>`;
			})
			.join("");
		return `
			<div class="okrp-head">
				<a href="#" data-act="overview-e">← Overview</a>
				${this.select("e.scope", scopes)}
				${this.select("e.order", orders)}
				<span class="okrp-grow"></span>
				<span class="okrp-muted">${done} of ${queue.length} reviewed</span>
			</div>
			<div class="okrp-desk">
				<div class="okrp-queue">${list}</div>
				<div class="okrp-panel">${okr ? this.e_panel(okr) : "No OKRs in this review."}</div>
			</div>`;
	}

	e_panel(okr) {
		const parent = this.okr_by_name[okr.parent_okr];
		const krs = this.krs_of(okr);
		const due = this.days_since(okr.target_date);
		const when =
			due === null
				? "no due date"
				: due > 0
				? `<span class="okr-review-late">due ${due} days ago</span>`
				: `due ${okrp_date(okr.target_date)}`;
		const facts = [
			okrp_esc(okr.responsible_name || "No responsible person"),
			parent ? `part of ${okrp_esc(parent.title)}` : okrp_esc(okr.okr_type || ""),
			when,
			`progress ${Math.round(okr.progress)} %`,
			`confidence ${okr.confidence ? `${Math.round(okr.confidence)} %` : "–"}`,
		].filter(Boolean);
		const table = `
			<table class="table okrp-table">
				<colgroup><col style="width:28%"><col style="width:19%"><col style="width:14%">
					<col style="width:26%"><col style="width:13%"></colgroup>
				<thead><tr><th>Key result</th><th>Current / target</th><th>Confidence</th>
					<th>Note</th><th></th></tr></thead>
				<tbody>${krs.map((kr) => this.e_kr(kr)).join("")}</tbody>
			</table>`;
		return `
			<h4 class="okrp-title">${okrp_esc(okr.title)}</h4>
			<div class="okrp-muted" style="margin-bottom:10px">${facts.join(" · ")}</div>
			${krs.length ? table : `<div class="okr-review-empty">This OKR has no key results.</div>`}
			<div class="okrp-foot">
				<button class="btn btn-primary btn-sm" data-act="save-e">Save and next</button>
				<a href="#" data-act="skip-e">Skip</a>
				<span class="okrp-muted" data-count></span>
			</div>`;
	}

	// A's row: title with the last note in grey, then the inputs
	e_kr(kr) {
		const note = kr.history[0]?.note || kr.notes;
		const status = ["overdue", "behind"].includes(kr.status)
			? ` · ${this.e_status(kr.status)}`
			: "";
		const info = `<td>${okrp_esc(kr.title)}<div class="okrp-muted">${this.ago(kr)}${
			note ? `: ${okrp_esc(note)}` : ""
		}${status}</div></td>`;
		if (kr.fed)
			return `<tr>${info}<td>${okrp_num(kr.percent)} %</td><td>${okrp_num(
				kr.confidence
			)} %</td><td colspan="2" class="okrp-muted">Calculated from child OKRs</td></tr>`;
		return `<tr class="${this.is_changed(kr) ? "okrp-changed" : ""}" data-row="${okrp_esc(
			kr.id
		)}">${info}${this.input_cells(kr, 1)}<td>${this.same_button(kr)}</td></tr>`;
	}

	move_e(step) {
		const queue = this.c_queue(this.e);
		const index = queue.findIndex((okr) => okr.name === this.e.okr) + step;
		if (index >= queue.length) {
			frappe.show_alert({
				message: __("That was the last OKR of this review."),
				indicator: "green",
			});
			return;
		}
		this.e.okr = queue[Math.max(index, 0)].name;
	}

	save_e() {
		const okr = this.okr_by_name[this.e.okr];
		if (!okr || !this.save(this.krs_of(okr))) return;
		this.reviewed.add(okr.name);
		this.move_e(1);
	}

	// ---------------------------------------------------------------- events

	show_count() {
		const count = this.krs.filter((kr) => this.is_changed(kr)).length;
		this.$view.find("[data-count]").text(count ? `${count} not saved yet` : "");
	}

	bind() {
		this.$view.on("input", "[data-field]", (e) => {
			const { kr, field } = e.target.dataset;
			const id = CSS.escape(kr);
			this.set_draft(kr, { [field]: e.target.value, unchanged: false });
			if (e.target.type === "range")
				this.$view.find("[data-conf]").text(`${e.target.value} %`);
			this.$view
				.find(`[data-same="${id}"]`)
				.removeClass("btn-primary")
				.addClass("btn-default")
				.attr("aria-pressed", false);
			this.$view
				.find(`tr[data-row="${id}"]`)
				.toggleClass("okrp-changed", this.is_changed(this.kr_by_id[kr]));
			this.show_count();
		});
		this.$view.on("click", "[data-same]", (e) => {
			const id = e.currentTarget.dataset.same;
			const on = !this.draft(this.kr_by_id[id]).unchanged;
			delete this.drafts[id];
			if (on) this.set_draft(id, { unchanged: true });
			this.render();
		});
		this.$view.on("change", "[data-set]", (e) => {
			const [variant, key] = e.target.dataset.set.split(".");
			this[variant][key] = e.target.value;
			if (variant === "b") this.b.queue = null;
			if (variant === "c") this.c.okr = null;
			if (variant === "e") this.e.okr = null;
			this.render();
		});
		this.$view.on("click", "[data-okr]", (e) => {
			this.c.okr = e.currentTarget.dataset.okr;
			this.render();
		});
		// The gaps board leads to the review desk (department, key result) or the person's list
		const link = (selector, change) =>
			this.$view.on("click", selector, (e) => {
				e.preventDefault();
				this.go(change(e.currentTarget.dataset));
			});
		link("[data-dept]", ({ dept }) => {
			Object.assign(this.c, { scope: `d:${dept}`, okr: null });
			return "C";
		});
		link("[data-goto]", ({ goto }) => {
			Object.assign(this.c, { scope: "", okr: goto });
			return "C";
		});
		link("[data-person]", ({ person }) => {
			this.a.person = person;
			return "A";
		});
		// E: a link on the overview opens the review; a list entry picks the OKR
		this.$view.on("click", "[data-eopen], [data-eokr]", (e) => {
			e.preventDefault();
			const { eopen, eokr } = e.currentTarget.dataset;
			if (eopen !== undefined) this.e_open(eopen, eokr || null);
			else this.e.okr = eokr;
			this.render();
		});
		this.$view.on("click", "[data-act]", (e) => {
			e.preventDefault();
			this.act(e.currentTarget.dataset.act);
		});
		$(document).on("keydown.okrp", (e) => this.on_key(e));
	}

	on_key(e) {
		if (frappe.get_route_str() !== "okr-review") return;
		if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
			if (["A", "B", "C", "E"].includes(this.variant))
				this.act(`save-${this.variant.toLowerCase()}`);
			return;
		}
		if (e.ctrlKey || e.metaKey || e.altKey) return;
		if ($(e.target).is("input, textarea, select, [contenteditable]")) return;
		if (e.key === "ArrowRight") this.cycle(1);
		if (e.key === "ArrowLeft") this.cycle(-1);
	}

	act(action) {
		const actions = {
			"save-a": () => this.save_a(),
			"save-b": () => this.save_b(false),
			"same-b": () => this.save_b(true),
			"skip-b": () => {
				delete this.drafts[this.b.queue[this.b.index]];
				this.step_b("skipped");
			},
			"back-b": () => (this.b.index = Math.max(this.b.index - 1, 0)),
			"restart-b": () => (this.b.queue = null),
			"save-c": () => this.save_c(),
			"skip-c": () => this.move_c(1),
			"prev-c": () => this.move_c(-1),
			"save-e": () => this.save_e(),
			"skip-e": () => this.move_e(1),
			"overview-e": () => (this.e.screen = "overview"),
			reset: () => (this.source = null),
		};
		actions[action]();
		this.render();
	}

	save_a() {
		const krs = this.krs_of_person(this.a.person).filter((kr) => this.is_changed(kr));
		if (!krs.length) {
			frappe.show_alert(__("Nothing to save yet. Change a value or choose No change."));
			return;
		}
		if (this.save(krs))
			frappe.show_alert({ message: `Saved: ${krs.length} (test only)`, indicator: "green" });
	}

	save_b(unchanged) {
		const kr = this.kr_by_id[this.b.queue[this.b.index]];
		if (!kr) return;
		if (unchanged) {
			delete this.drafts[kr.id];
			this.set_draft(kr.id, { unchanged: true });
		}
		if (!this.is_changed(kr)) {
			frappe.show_alert(__("Nothing changed. Choose No change or Skip."));
			return;
		}
		if (this.save([kr])) this.step_b("saved");
	}

	save_c() {
		const okr = this.okr_by_name[this.c.okr];
		if (!okr || !this.save(this.krs_of(okr))) return;
		this.reviewed.add(okr.name);
		this.move_c(1);
	}

	render_log() {
		const lines = this.log.map((line) => `<li>${okrp_esc(line)}</li>`).join("");
		this.$log.html(`
			<details ${this.log.length ? "open" : ""}><summary>Saved in this test: ${this.log.length}
				<span class="okrp-muted">(only in this browser tab, gone after a reload)</span></summary>
				<ol>${lines}</ol></details>`);
	}

	// ---------------------------------------------------------------- the bar

	go(variant) {
		this.review.set_state({ variant });
		window.scrollTo(0, 0);
	}

	cycle(step) {
		const keys = Object.keys(OKRP_VARIANTS);
		this.go(keys[(keys.indexOf(this.variant) + step + keys.length) % keys.length]);
	}

	make_bar() {
		this.$bar = $(
			`<div class="okrp-bar" role="toolbar" aria-label="Prototype variants"></div>`
		).appendTo(this.review.page.wrapper);
		this.$bar.on("click", "[data-step]", (e) =>
			this.cycle(Number(e.currentTarget.dataset.step))
		);
		this.$bar.on("click", "[data-go]", (e) => this.go(e.currentTarget.dataset.go));
		this.$bar.on("click", "[data-source]", () =>
			this.review.set_state({ data: this.review.state.data === "site" ? "" : "site" })
		);
		this.$bar.on("click", "[data-reset]", () => this.act("reset"));
	}

	render_bar() {
		const buttons = Object.entries(OKRP_VARIANTS)
			.map(
				([key, label]) =>
					`<button data-go="${key}" class="${key === this.variant ? "on" : ""}">${
						key ? `${key} · ` : ""
					}${label}</button>`
			)
			.join("");
		const data = this.review.state.data === "site" ? "this site" : "sample";
		this.$bar.html(`
			<button data-step="-1" aria-label="Previous variant">←</button>${buttons}
			<button data-step="1" aria-label="Next variant">→</button>
			${
				this.variant
					? `<button data-source class="okrp-src">Data: ${data} ⇄</button>
						<button data-reset class="okrp-src">Reset</button>`
					: ""
			}`);
	}

	add_styles() {
		$("#okrp-style").remove();
		$(`<style id="okrp-style">
			.okrp { padding: var(--padding-md); }
			.okrp-log { margin: 0 15px 90px; padding: 10px 14px; border: 1px dashed var(--gray-400); border-radius: 8px; font-size: var(--text-sm); }
			.okrp-log ol { margin: 8px 0 0; padding-left: 20px; }
			.okrp-muted { color: var(--text-muted); font-size: var(--text-sm); font-weight: normal; }
			.okrp-ok { color: var(--green-600); }
			.okrp-head { display: flex; gap: 16px; align-items: center; flex-wrap: wrap; margin-bottom: 14px; }
			.okrp-head label { display: flex; gap: 8px; align-items: center; margin: 0; white-space: nowrap; }
			.okrp-head select { width: auto; min-width: 170px; }
			.okrp-table { table-layout: fixed; }
			.okrp-table td { vertical-align: top; }
			.okrp-changed { background: var(--yellow-50, #fffbe6); }
			.okrp-value { display: flex; gap: 6px; align-items: center; white-space: nowrap; }
			.okrp-value input { width: 74px; flex: none; }
			.okrp textarea.form-control { resize: vertical; height: auto; min-height: 0; }
			.okrp .indicator-pill { white-space: nowrap; }
			.okrp-foot { display: flex; gap: 8px; align-items: center; margin-top: 14px; }
			.okrp-step { max-width: 620px; margin: 0 auto; padding: 24px 28px; border: 1px solid var(--border-color); border-radius: 12px; background: var(--card-bg); }
			.okrp-step h3, .okrp-panel h3 { margin: 6px 0 10px; font-size: 20px; }
			.okrp-step .okrp-foot { justify-content: flex-end; }
			.okrp-big { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin: 20px 0 10px; }
			.okrp-big input[type=number] { height: 48px; font-size: 24px; margin-top: 4px; }
			.okrp-big input[type=range] { width: 100%; margin-top: 16px; }
			.okrp-full { display: block; }
			.okrp-history { margin: 12px 0 0; padding: 10px 10px 10px 28px; background: var(--subtle-fg); border-radius: 8px; font-size: var(--text-sm); }
			.okrp-dots { display: flex; gap: 6px; justify-content: center; margin-bottom: 14px; }
			.okrp-dots i { width: 26px; height: 5px; border-radius: 3px; background: var(--gray-300); }
			.okrp-dots i.now { background: var(--text-color); }
			.okrp-dots i.saved { background: var(--green-500); }
			.okrp-dots i.skipped { background: var(--orange-300); }
			.okrp-desk { display: grid; grid-template-columns: 240px minmax(0, 1fr); gap: 20px; align-items: start; }
			.okrp-queue { border-right: 1px solid var(--border-color); padding-right: 12px; }
			.okrp-item { display: flex; flex-direction: column; gap: 4px; width: 100%; text-align: left; border: 0; background: none; padding: 8px 10px; border-radius: 8px; }
			.okrp-item:hover { background: var(--subtle-fg); }
			.okrp-item.active { background: var(--gray-200); }
			.okrp-facts { display: flex; gap: 18px; flex-wrap: wrap; font-size: var(--text-sm); }
			.okrp a { text-decoration: underline; text-underline-offset: 3px; }
			.okrp-tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 18px; }
			.okrp-worst { padding-left: 18px; line-height: 2; }
			.okrp-title { margin: 0; font-size: 16px; }
			.okrp-grow { flex: 1; }
			.okrp-desk .okrp-value input { width: 64px; }
			.okrp-desk .btn-xs { white-space: nowrap; }
			.okrp-bar { position: fixed; bottom: 18px; left: 50%; transform: translateX(-50%); z-index: 1020; display: flex; gap: 2px; padding: 5px; border-radius: 999px; background: #171717; box-shadow: 0 4px 16px rgba(0,0,0,.3); white-space: nowrap; max-width: 96vw; overflow-x: auto; }
			.okrp-bar button { border: 0; background: none; color: #ddd; padding: 5px 11px; border-radius: 999px; font-size: 12px; }
			.okrp-bar button:hover { color: #fff; background: #333; }
			.okrp-bar button.on { background: #fff; color: #111; }
			.okrp-bar .okrp-src { color: #ffd666; }
			@media (max-width: 800px) { .okrp-desk { grid-template-columns: 1fr; } }
		</style>`).appendTo("head");
	}
}

// Invented people and numbers; the dates move with today.
function okrp_sample() {
	const day = (offset) => frappe.datetime.add_days(frappe.datetime.get_today(), offset);
	const people = {
		anna: "Anna Berg",
		ben: "Ben Vogt",
		cora: "Cora Lind",
		dora: "Dora Pohl",
		emil: "Emil Roth",
		frida: "Frida Hahn",
	};
	// [id, title, type, department, person, due in days, time used %, parent, key results]
	// key result: [title, start, current, target, confidence, updated days ago, note, value before, confidence before, fed]
	const rows = [
		[
			"c1",
			"Grow phamos profitably",
			"Company",
			null,
			"frida",
			45,
			60,
			null,
			[
				["Sales target reached", 0, 48, 100, 62, 3, "", 45, 68, true],
				["Keep 95 % of customers", 80, 92, 95, 85, 4, "One customer gave notice", 93, 88],
			],
		],
		[
			"s1",
			"Win new customers",
			"Department",
			"Sales",
			"anna",
			-10,
			100,
			"c1",
			[
				[
					"Win 5 customers",
					0,
					3,
					5,
					60,
					16,
					"Waiting for budget approval at two leads",
					2,
					70,
				],
				["50 leads a month", 0, 18, 50, 45, 16, "Trade fair moved to January", 15, 65],
			],
		],
		[
			"s2",
			"Make phamos visible",
			"Team",
			"Sales",
			"ben",
			45,
			60,
			"s1",
			[
				["Publish 10 articles", 0, 4, 10, 70, 9, "Two drafts in review", 3, 70],
				["Speak at 3 events", 0, 2, 3, 80, 9, "", 1, 75],
				[
					"1,000 newsletter readers",
					400,
					620,
					1000,
					55,
					23,
					"Sign-up form was broken for a week",
					600,
					70,
				],
			],
		],
		[
			"s3",
			"Shorten the sales cycle",
			"User",
			"Sales",
			"anna",
			45,
			60,
			"s1",
			[
				[
					"Offer within 3 days (% of cases)",
					40,
					75,
					90,
					80,
					8,
					"Template helps a lot",
					60,
					70,
				],
				["Demo system for 4 industries", 0, 4, 4, 100, 8, "Finished", 3, 90],
			],
		],
		[
			"d1",
			"Release every week without stress",
			"Department",
			"Development",
			"cora",
			45,
			60,
			"c1",
			[
				["12 weekly releases", 0, 8, 12, 85, 2, "", 7, 85],
				["Test coverage 60 %", 35, 41, 60, 50, 2, "Old modules are slow to cover", 40, 60],
			],
		],
		[
			"d2",
			"Fast answers for customers",
			"Team",
			"Development",
			"emil",
			45,
			60,
			"d1",
			[
				["First answer under 4 hours (% of tickets)", 50, 82, 85, 90, 1, "", 78, 85],
				["Close 30 old bugs", 0, 14, 30, 60, 12, "Three need a customer decision", 12, 60],
			],
		],
		[
			"f1",
			"Clean monthly closing",
			"Department",
			"Accounting",
			"dora",
			14,
			85,
			"c1",
			[
				[
					"3 months closed within 5 working days",
					0,
					2,
					3,
					90,
					5,
					"November closed on day 4",
					1,
					85,
				],
				["All bank lines matched (%)", 60, 96, 100, 75, 30, "", 90, 75],
			],
		],
		[
			"h1",
			"A team that stays and grows",
			"Department",
			"Human Resources",
			"frida",
			75,
			20,
			"c1",
			[
				[
					"Hire 2 developers",
					0,
					1,
					2,
					70,
					6,
					"Second candidate in the final round",
					0,
					60,
				],
				["Training plan for every employee (%)", 0, 35, 100, 65, 6, "", 10, 65],
			],
		],
		["h2", "Better onboarding", "Team", "Human Resources", null, 75, 20, "h1", []],
	];
	const okrs = [];
	const krs = [];
	const status = (percent, due, used) => {
		if (percent >= 100) return "done";
		if (due < 0) return "overdue";
		return percent < used - 10 ? "behind" : "on track";
	};
	for (const [
		name,
		title,
		okr_type,
		department,
		person,
		due,
		time_used,
		parent_okr,
		results,
	] of rows) {
		const own = results.map((result, index) => {
			const [kr_title, baseline, current, target, confidence, ago, notes] = result;
			const [old, old_confidence, fed] = result.slice(7);
			const share = ((current - baseline) / (target - baseline)) * 100;
			const percent = Math.min(Math.max(share, 0), 100);
			return {
				id: `${name}-${index}`,
				okr: name,
				title: kr_title,
				baseline,
				current,
				target,
				percent,
				confidence,
				notes,
				fed: Boolean(fed),
				target_date: day(due),
				last_check_in: day(-ago),
				status: status(percent, due, time_used),
				history: [
					{ date: day(-ago), current, confidence, note: notes },
					{ date: day(-ago - 9), current: old, confidence: old_confidence, note: "" },
				],
			};
		});
		const average = (field) =>
			own.length ? own.reduce((sum, kr) => sum + kr[field], 0) / own.length : 0;
		const progress = average("percent");
		okrs.push({
			name,
			title,
			okr_type,
			department,
			responsible_person: person,
			responsible_name: people[person] || "",
			parent_okr,
			target_date: day(due),
			progress,
			confidence: average("confidence"),
			time_used,
			status: status(progress, due, time_used),
		});
		krs.push(...own);
	}
	return { okrs, krs };
}
