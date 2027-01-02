// The report flow: four steps, each one optional.
//   1 Type and priority: what kind of report, how urgent (first, so the user decides what
//     this is before anything else; PM decision 2026-11-15, #1900)
//   2 Screenshot: draw on it, black things out, or leave it out; add more images (a file,
//     pasted or dropped, or captured from other tabs through the floating bar), each drawn on the same way
//   3 What happened: title and description
//   4 A few questions: 2 or 3 that fit the report, from the AI model (never for test results, nor
//     when reports go to another system)
//   5 Check and send: shows the answers as bullets to confirm; they become the Issue's "Validation"
// Loaded on demand (Desk: phriend_flow.bundle.js, cockpits: a dynamic import), so pages
// don't carry html2canvas until someone wants to report something.

import { Annotator } from "./annotator";
import { SVG } from "./ball";
import { capture, to_data_url } from "./capture";
import { drop_draft, new_id } from "./drafts";
import { can_float, open_float } from "./float_bar";
import { FLOW_CSS } from "./flow_css";
import { call } from "./request";
import { Sender } from "./send";
import { IS_MAC, format, from_event, problem } from "./shortcut";
import { browser_name, escape_html, sleep } from "./util";

// The steps, in their order. The screenshot is taken at the click whatever comes first.
const STEP = { kind: 0, shot: 1, text: 2, ask: 3, check: 4 };
const LAST_STEP = STEP.check;
// how long the AI model may take before the flow goes on without it
const ASK_TIMEOUT_MS = 25000;
// images a report may add besides the page screenshot (api.MAX_IMAGES)
const MAX_IMAGES = 5;
// the page keeps the focus this long at most while it is drawn
const HOLD_FOCUS_MS = 2500;
// longest side of an added image, in pixels: a photo of 4000 px would only make the report slow
const MAX_IMAGE_SIDE = 2400;

// picture / crossed-out picture for the "Leave out" / "Use the screenshot" button
const ICON_SHOT = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 16 L9 11 L13 14 L16 12 L21 16"/></svg>';
const ICON_NO_SHOT = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M4 4 L20 20"/></svg>';

// a window with an arrow out of it, for "Minimize" (the report shrinks to the floating bar)
const ICON_FLOAT = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 4 h6 v6 M20 4 L11 13"/><path d="M18 14 v4 a2 2 0 0 1 -2 2 H6 a2 2 0 0 1 -2 -2 V8 a2 2 0 0 1 2 -2 h4"/></svg>';

// a camera, for "Add screenshot" in the row of images (the same as "Minimize": the report waits in
// the floating bar while the user goes to the page to capture)
const ICON_CAMERA = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 8 h3 l2-3 h6 l2 3 h3 v11 H4 z"/><circle cx="12" cy="13" r="3.5"/></svg>';

// [value stored on the Issue, label, hint]
const TYPES = [
	["Bug", "Bug", "Something is broken"],
	["Improvement", "Improvement", "It could be better"], // not "Idea": that reads as a cockpit Idea (#1924)
	["Question", "Question", "I'm not sure how"],
	["Other", "Something else", "None of these"],
];
// "Test result": proof of a test, posted as a comment on a GitLab issue (not an ERPNext Issue).
// For everyone with Phriend in Desk and the cockpits, never on the portal; the chip shows once
// the server says so.
const TEST = "Test";
const TEST_TYPE = [TEST, "Test result", "Post to a GitLab issue"];
const TEST_RESULTS = [
	["Passed", "Passed"],
	["Failed", "Failed"],
	["Note", "Just a note"],
];
// The team's status labels, one per issue (api.STATUS_LABELS; the server checks them)
const STATUS_LABELS = ["Working", "Ready for Dev", "PM Review", "Testing", "Ready for Production", "Testing on Production"];
const PRIORITIES = ["Low", "Medium", "High", "Urgent"];
// the ball again, small, for the header; its own gradient id, because the big ball (hidden
// while the flow is open) can't lend its gradient to another drawing
const MINI_SVG = SVG.replace("<svg ", '<svg class="mini" ').replace(/phriend-grad/g, "phriend-grad-mini");

// the state of "A few questions" for one report text
function new_ask(key) {
	return { key, loading: Boolean(key), refreshing: false, questions: [], rejected: [], removed: [], more: "", skipped: false, none_left: false, failed: false, missing: false };
}

// a cross, for "Not relevant" on a question
const ICON_REMOVE = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6 L18 18 M18 6 L6 18"/></svg>';

export function open_report(options) {
	return new Flow(options);
}

// "Minimize": Chrome and Edge float the bar in its own window; elsewhere it sits in every ERP tab,
// which needs the tabs to talk to each other
function can_minimize() {
	return can_float() || typeof BroadcastChannel === "function";
}

// This page's screenshot as a data URL: another tab's floating bar asked for it (tab_bridge.js)
// layers: the report dialogs open on it, which belong in the picture
export async function capture_page(key, layers) {
	const { canvas } = await capture(key, layers);
	const url = to_data_url(canvas);
	if (!url) throw new Error("The screenshot is too large");
	return url;
}

let flows_opened = 0;

class Flow {
	constructor({ phriend, ctx, draft }) {
		this.phriend = phriend;
		// before every element id and group name: several reports can be open at once (#2617)
		this.uid = `ph${++flows_opened}`;
		this.__ = phriend.__;
		this.ctx = ctx;
		this.step = 0;
		const { id, user, canvas, images, from_failed, has_screenshot, ask, ...text } = draft || {};
		this.id = id || new_id();
		this.values = {
			title: "",
			comment: "",
			report_type: "Bug",
			priority: "Medium",
			gitlab_issue: "",
			test_result: "Passed",
			test_status: "", // "" = leave the issue's status label as it is
			...text,
		};
		this.include_screenshot = has_screenshot !== false;
		this.images = []; // added images: { annotator, box, thumb }
		this.bar = null; // the floating bar while the report floats above the tabs (float_bar.js)
		this.bar_busy = false; // a capture or paste is being taken in on the bar
		this.active = 0; // shown on the screenshot step: 0 the page screenshot, n the nth added image
		this.touched = new Set(); // steps the user changed something in
		// "A few questions": asked once per report text (key). Each question keeps its answer: pick, the
		// chosen option counted from 1, and own, what was typed. rejected: the texts marked not relevant.
		this.ask = ask || new_ask(null);
		if (draft && (draft.title || draft.comment)) this.touched.add(STEP.text);
		// Until the page is drawn the focus stays where it was: a menu or date picker of the page
		// would close when it goes (#2617). The first click or key in the report takes it at once.
		this.held_focus = canvas ? null : { target: null };
		this.sender = phriend.sender || (phriend.sender = new Sender(phriend));
		// reopened after a failure: the report is back in the flow (and its text in the draft)
		if (from_failed) this.sender.take(from_failed);

		this.add_styles();
		this.render();
		this.opened_at = Date.now();
		this.below = phriend.visible_layers(); // the reports under this one: part of its screenshot
		phriend.add_flow(this);
		this.previous_focus = document.activeElement;
		this.show(draft && (draft.title || draft.comment) ? STEP.text : STEP.kind);
		if (canvas) this.use_screenshot(canvas);
		else this.start_capture();
		(images || []).forEach((image) => this.add_image_canvas(image));
		this.load_reported();
		this.load_test_target();
	}

	is_test() {
		return this.values.report_type === TEST;
	}

	add_styles() {
		const shadow = this.phriend.ball.shadow;
		if (shadow.querySelector("style[data-flow]")) return;
		const style = document.createElement("style");
		style.setAttribute("data-flow", "");
		style.textContent = FLOW_CSS;
		shadow.appendChild(style);
	}

	// ------------------------------------------------------------------ DOM

	render() {
		const __ = this.__;
		const where = this.ctx.where || this.ctx.page_title || "";
		const chip = ([value, label, hint], hidden = false) =>
			`<button type="button" class="chip" data-type="${value}"${hidden ? " hidden" : ""}><span>${escape_html(__(label))}</span><small>${escape_html(__(hint))}</small></button>`;
		const types = TYPES.map((type) => chip(type)).join("") + chip(TEST_TYPE, true);
		const priorities = PRIORITIES.map(
			(value) => `<button type="button" class="chip slim" data-priority="${value}">${escape_html(__(value))}</button>`
		).join("");
		const results = TEST_RESULTS.map(
			([value, label]) =>
				`<button type="button" class="chip slim" data-test-result="${value}">${escape_html(__(label))}</button>`
		).join("");

		this.layer = document.createElement("div");
		this.layer.className = "overlay";
		this.layer.innerHTML = `
			<div class="panel" role="dialog" aria-modal="true" aria-labelledby="${this.uid}-title">
				<header>
					${MINI_SVG.replace(/phriend-grad-mini/g, `${this.uid}-grad`)}
					<div class="heading">
						<h2 id="${this.uid}-title"></h2>
						<p>${escape_html(__("About: {0}", [where]))}</p>
					</div>
					<div class="dots">${Object.values(STEP)
						.map((i) => `<button type="button" class="dot" data-dot="${i}"></button>`)
						.join("")}</div>
					<span class="sr-only" data-announce aria-live="polite"></span>
					${can_minimize() ? `<button type="button" class="btn with-icon float-btn" data-float title="${escape_html(__("Shrink this report to a small box that stays above every tab, to capture other ERP tabs"))}">${ICON_FLOAT}${escape_html(__("Minimize"))}</button>` : ""}
					<button type="button" class="icon-btn" data-close aria-label="${escape_html(__("Close"))}" title="${escape_html(__("Close"))}">
						<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6 L18 18 M18 6 L6 18"/></svg>
					</button>
				</header>
				<main>
					<section class="pane" data-pane="0">
						<p class="field" id="${this.uid}-type-label">${escape_html(__("Type"))}</p>
						<div class="chips" role="radiogroup" aria-labelledby="${this.uid}-type-label" data-group="report_type">${types}</div>
						<div class="gap"></div>
						<div data-priority-box>
							<p class="field" id="${this.uid}-priority-label">${escape_html(__("How urgent is it?"))}</p>
							<div class="chips" role="radiogroup" aria-labelledby="${this.uid}-priority-label" data-group="priority">${priorities}</div>
						</div>
						<div data-test-box hidden>
							<label class="field" for="${this.uid}-in-gitlab">${escape_html(__("GitLab issue you tested"))}</label>
							<input class="input" id="${this.uid}-in-gitlab" maxlength="300" autocomplete="off" placeholder="${escape_html(__("e.g. #1862, phamos/phamos#1862 or the issue's link"))}">
							<p class="reported-empty" data-test-from></p>
							<div class="gap"></div>
							<p class="field" id="${this.uid}-result-label">${escape_html(__("Result"))}</p>
							<div class="chips" role="radiogroup" aria-labelledby="${this.uid}-result-label" data-group="test_result">${results}</div>
							<div class="gap"></div>
							<label class="field" for="${this.uid}-in-status">${escape_html(__("Set status on the issue"))}</label>
							<select class="input" id="${this.uid}-in-status">
								<option value="">${escape_html(__("Don't change"))}</option>
								${STATUS_LABELS.map((s) => `<option value="${escape_html(s)}">${escape_html(s)}</option>`).join("")}
							</select>
						</div>
						<section class="reported" data-reported aria-live="polite">
							<p class="reported-empty">${escape_html(__("Looking for earlier reports…"))}</p>
						</section>
					</section>
					<section class="pane" data-pane="1" hidden>
						<div class="shots">
							<div class="shot"><div class="skeleton"><span class="spinner"></span>${escape_html(__("Taking a screenshot of the page…"))}</div></div>
						</div>
						<div class="shot-strip" data-strip></div>
						<input type="file" accept="image/png,image/jpeg,image/webp,image/gif" multiple hidden data-file>
						<div class="shot-bar">
							<span class="grow" data-shot-hint>${escape_html(__("Draw an arrow to the problem, box it, write on it, or black out private data."))}</span>
							<button type="button" class="btn with-icon" data-toggle-shot hidden></button>
						</div>
					</section>
					<section class="pane" data-pane="2" hidden>
						<label class="field" for="${this.uid}-in-title" data-title-label></label>
						<input class="input" id="${this.uid}-in-title" maxlength="120" autocomplete="off">
						<div class="gap"></div>
						<label class="field" for="${this.uid}-in-comment" data-comment-label></label>
						<textarea class="input" id="${this.uid}-in-comment" rows="6"></textarea>
					</section>
					<section class="pane" data-pane="${STEP.ask}" hidden aria-live="polite"></section>
					<section class="pane" data-pane="${STEP.check}" hidden></section>
					<section class="pane" data-pane="duplicates" hidden aria-live="polite"></section>
				</main>
				<footer>
					<button type="button" class="link shortcut-link" data-shortcut hidden></button>
					<button type="button" class="btn" data-back>${escape_html(__("Back"))}</button>
					<span class="grow"></span>
					<span class="hint" data-hint></span>
					<button type="button" class="btn" data-skip hidden>${escape_html(__("Skip"))}</button>
					<button type="button" class="btn primary" data-next></button>
				</footer>
			</div>`;
		this.phriend.ball.layer.appendChild(this.layer);

		const $ = (selector) => this.layer.querySelector(selector);
		this.el = {
			panel: $(".panel"),
			title: $(`#${this.uid}-title`),
			shot: $(".shot"),
			shots: $(".shots"),
			strip: $("[data-strip]"),
			file: $("[data-file]"),
			shot_pane: $('[data-pane="1"]'),
			shot_hint: $("[data-shot-hint]"),
			toggle_shot: $("[data-toggle-shot]"),
			in_title: $(`#${this.uid}-in-title`),
			in_comment: $(`#${this.uid}-in-comment`),
			title_label: $("[data-title-label]"),
			comment_label: $("[data-comment-label]"),
			in_gitlab: $(`#${this.uid}-in-gitlab`),
			in_status: $(`#${this.uid}-in-status`),
			test_box: $("[data-test-box]"),
			test_from: $("[data-test-from]"),
			priority_box: $("[data-priority-box]"),
			reported: $("[data-reported]"),
			test_chip: $(`[data-type="${TEST}"]`),
			summary: $(`[data-pane="${STEP.check}"]`),
			ask: $(`[data-pane="${STEP.ask}"]`),
			duplicates: $('[data-pane="duplicates"]'),
			dots: $(".dots"),
			footer: $("footer"),
			back: $("[data-back]"),
			hint: $("[data-hint]"),
			announce: $("[data-announce]"),
			next: $("[data-next]"),
			skip: $("[data-skip]"),
			shortcut: $("[data-shortcut]"),
		};
		this.el.in_title.value = this.values.title;
		this.el.in_comment.value = this.values.comment;
		this.el.in_gitlab.value = this.values.gitlab_issue;
		this.el.in_status.value = STATUS_LABELS.includes(this.values.test_status) ? this.values.test_status : "";
		// a draft of a test result (sent, failed, reopened): its chip shows at once
		if (this.is_test() && this.el.test_chip) this.el.test_chip.hidden = false;
		this.footer_html = this.el.footer.innerHTML;
		this.bind();
		this.sync_choices();
		this.sync_mode();
		this.render_strip();
	}

	// A test result asks for the GitLab issue and the result instead of urgency, and its text
	// step speaks of the test.
	sync_mode() {
		const __ = this.__;
		const test = this.is_test();
		this.el.priority_box.hidden = test;
		this.el.test_box.hidden = !test;
		if (test) this.el.reported.hidden = true;
		else if (!this.reported_unavailable) this.el.reported.hidden = false;
		this.el.title_label.textContent = test ? __("What did you test?") : __("In a few words");
		this.el.in_title.placeholder = test
			? __("e.g. DAP: Stop asks for the GitLab issue")
			: __("e.g. Save does nothing on a new lead");
		this.el.comment_label.textContent = test
			? __("Steps and what you saw")
			: __("What did you do, and what did you expect?");
		this.el.in_comment.placeholder = test
			? __("e.g. Started a timer on #1862, clicked Stop, the dialog showed the issue. As expected.")
			: __("e.g. I filled in the company name and clicked Save. Nothing happened.");
	}

	// Whether this user may post test results, and the GitLab issue to suggest (the running
	// DAP timer's, else the last one). Quiet on failure: the chip simply doesn't show.
	async load_test_target() {
		if (!this.el.test_chip) return;
		let result;
		try {
			result = await call("phamos.phriend.api.get_test_target", {}, this.phriend.host.csrf_token());
		} catch (e) {
			return;
		}
		if (!this.layer.isConnected || !result || !result.allowed) return;
		this.el.test_chip.hidden = false;
		const target = result.target;
		if (target && !this.values.gitlab_issue) {
			const __ = this.__;
			this.values.gitlab_issue = target.reference;
			this.el.in_gitlab.value = target.reference;
			this.el.test_from.classList.remove("warn");
			this.el.test_from.textContent =
				target.from === "timer"
					? __("From your running timer: {0}", [target.label])
					: __("The issue of your last test result");
		}
	}

	bind() {
		const layer = this.layer;
		// a click next to the panel closes it, but not the end of a drag that started on the screenshot
		let down_on_layer = false;
		layer.addEventListener("pointerdown", (e) => {
			this.release_focus();
			down_on_layer = e.target === layer;
		});
		layer.addEventListener("click", (e) => {
			const t = e.target.closest("button");
			if (!t) {
				if (e.target === layer && down_on_layer) this.close();
				return;
			}
			if (t.hasAttribute("data-close")) this.close();
			else if (t.hasAttribute("data-float")) this.float_report();
			else if (t.hasAttribute("data-dot")) {
				if (t.dataset.image) this.select_image(Number(t.dataset.image));
				this.show(Number(t.dataset.dot));
			}
			else if (t.dataset.pickImage) this.select_image(Number(t.dataset.pickImage));
			else if (t.dataset.removeImage) this.remove_image(Number(t.dataset.removeImage));
			else if (t.hasAttribute("data-add-image")) this.el.file.click();
			else if (t.hasAttribute("data-back")) this.go(-1);
			else if (t.hasAttribute("data-next")) this.step === LAST_STEP ? this.send() : this.go(1);
			else if (t.hasAttribute("data-skip")) this.step === STEP.ask ? this.skip_questions() : this.skip_screenshot();
			else if (t.dataset.askOption) this.pick_answer(Number(t.dataset.askQuestion), Number(t.dataset.askOption));
			else if (t.dataset.askRemove) this.remove_question(Number(t.dataset.askRemove));
			else if (t.hasAttribute("data-ask-other")) this.other_questions();
			else if (t.hasAttribute("data-toggle-shot")) this.toggle_screenshot();
			else if (t.dataset.type) this.choose("report_type", t.dataset.type, STEP.kind);
			else if (t.dataset.priority) this.choose("priority", t.dataset.priority, STEP.kind);
			else if (t.dataset.testResult) this.choose("test_result", t.dataset.testResult, STEP.kind);
			else if (t.hasAttribute("data-discard")) this.close(true);
			else if (t.hasAttribute("data-keep")) this.restore_footer();
			else if (t.hasAttribute("data-shortcut")) this.edit_shortcut();
			else if (t.hasAttribute("data-sc-off")) this.save_shortcut("Off");
			else if (t.hasAttribute("data-sc-default")) this.save_shortcut("");
			else if (t.hasAttribute("data-sc-cancel")) this.stop_editing_shortcut();
			else if (t.hasAttribute("data-find-duplicates") || t.hasAttribute("data-dup-retry")) this.show_duplicates();
			else if (t.hasAttribute("data-dup-back")) this.hide_duplicates();
			else if (t.hasAttribute("data-dup-merge")) this.show_merge(Number(t.dataset.dupMerge));
			else if (t.hasAttribute("data-dup-not")) this.dismiss_group(Number(t.dataset.dupNot));
			else if (t.hasAttribute("data-dup-review")) this.review_group(Number(t.dataset.dupReview));
			else if (t.hasAttribute("data-merge-back")) this.back_to_groups();
			else if (t.hasAttribute("data-merge-go")) this.do_merge();
		});
		// the duplicates view: ticks in a group, and the choices on the merge screen
		layer.addEventListener("change", (e) => this.duplicates_input(e));
		layer.addEventListener("input", (e) => this.duplicates_input(e));
		const typing = (key, step) => (e) => {
			this.values[key] = e.target.value;
			this.touched.add(step);
			this.update_footer();
		};
		this.el.in_title.addEventListener("input", typing("title", STEP.text));
		this.el.in_comment.addEventListener("input", typing("comment", STEP.text));
		this.el.in_gitlab.addEventListener("input", (e) => {
			typing("gitlab_issue", STEP.kind)(e);
			this.el.test_from.classList.remove("warn");
			this.el.test_from.textContent = "";
		});
		this.el.in_status.addEventListener("change", (e) => {
			this.values.test_status = e.target.value;
			this.touched.add(STEP.kind);
			this.update_footer();
		});
		this.el.in_title.addEventListener("keydown", (e) => {
			if (e.key === "Enter" && !e.ctrlKey && !e.metaKey && !e.isComposing) {
				e.preventDefault();
				this.el.in_comment.focus();
			}
		});
		// Keys typed inside Phriend reach its fields first, then stop at the host element, so the
		// page's own shortcuts (Desk's Ctrl+S, …) never see them. Keys with the focus elsewhere
		// on the page are caught before the page gets them.
		const host = this.phriend.ball.host;
		// Only the report on top listens; a minimized one never does: the keys are the bar's (in this
		// page outside Chrome) and the page's.
		const on_top = () => this.phriend.active_flow() === this;
		this.on_host_key = (e) => {
			// keys on the ball and its menu are theirs (Escape closes the menu, not the report)
			if (on_top() && !e.composedPath().includes(this.phriend.ball.root)) this.keydown(e);
			e.stopPropagation();
		};
		this.on_page_key = (e) => {
			if (!on_top()) return;
			if (e.composedPath().includes(host)) return;
			if (this.held_focus) {
				e.preventDefault(); // not typed into the page's field, which still has the focus
				this.release_focus();
			}
			this.keydown(e);
			if (e.key !== "Tab") e.stopPropagation();
		};
		host.addEventListener("keydown", this.on_host_key);
		document.addEventListener("keydown", this.on_page_key, true);
		// the canvas tracks the pointer: count a drawing as a change on the screenshot step
		this.el.shots.addEventListener("pointerup", () => {
			const a = this.active_annotator();
			if (a && a.has_drawing()) {
				this.touched.add(STEP.shot);
				this.update_footer();
			}
		});
		// more images: chosen, pasted (anywhere while the flow is open) or dropped on the step
		this.el.file.addEventListener("change", () => {
			this.add_images([...this.el.file.files]);
			this.el.file.value = "";
		});
		// what had the focus here, for when a report on top of this one is gone
		layer.addEventListener("focusin", (e) => (this.last_focus = e.target));
		this.on_paste = (e) => {
			if (!on_top()) return;
			// text pasted into a field stays text, even when the clipboard has a picture of it too
			// (Excel and Word put both there)
			const target = e.composedPath()[0];
			const field = target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA");
			if (field && e.clipboardData && [...e.clipboardData.types].includes("text/plain")) return;
			const files = [...((e.clipboardData && e.clipboardData.items) || [])]
				.filter((item) => item.kind === "file" && item.type.startsWith("image/"))
				.map((item) => item.getAsFile())
				.filter(Boolean);
			if (!files.length || !this.layer.isConnected || this.in_duplicates || this.bar) return;
			e.preventDefault();
			this.add_images(files);
		};
		document.addEventListener("paste", this.on_paste, true);
		const pane = this.el.shot_pane;
		pane.addEventListener("dragover", (e) => {
			if (!e.dataTransfer || ![...e.dataTransfer.types].includes("Files")) return;
			e.preventDefault();
			pane.classList.add("dropping");
		});
		pane.addEventListener("dragleave", (e) => {
			if (!pane.contains(e.relatedTarget)) pane.classList.remove("dropping");
		});
		pane.addEventListener("drop", (e) => {
			pane.classList.remove("dropping");
			if (!e.dataTransfer || !e.dataTransfer.files.length) return;
			e.preventDefault();
			this.add_images([...e.dataTransfer.files]);
		});
	}

	keydown(e) {
		if (!this.layer.isConnected) return;
		if (this.phriend.recording) return this.record_shortcut(e);
		if (this.in_duplicates) {
			// the duplicates view: Escape goes back to the report, Tab stays in the panel
			if (e.key === "Escape") {
				e.preventDefault();
				e.stopPropagation();
				if (this.merge) this.back_to_groups();
				else this.hide_duplicates();
			} else if (e.key === "Tab") {
				this.trap_focus(e);
			}
			return;
		}
		const asking = !this.el.back.isConnected; // "Discard this report?" is showing
		if (e.key === "Escape") {
			e.preventDefault();
			e.stopPropagation();
			if (asking) this.restore_footer(); // Escape means "Keep editing" there
			else if (!this.shot_selection_cleared()) this.close(); // a first Escape only drops the selection
		} else if (!asking && this.step === STEP.shot && this.shot_key(e)) {
			e.preventDefault();
		} else if (!asking && this.step === STEP.kind && this.chip_key(e)) {
			e.preventDefault();
		} else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
			e.preventDefault();
			e.stopPropagation();
			// what the main button does: on to the next step, send on the summary; nothing while
			// "Discard this report?" is asked
			if (this.el.back.isConnected) this.step === LAST_STEP ? this.send() : this.go(1);
		} else if (e.key === "Tab") {
			this.trap_focus(e);
		}
	}

	// True when Escape on the screenshot step dropped a selected drawing
	shot_selection_cleared() {
		const a = this.step === STEP.shot && this.active_annotator();
		return Boolean(a) && a.clear_selection();
	}

	// On the screenshot step: Cmd/Ctrl+Z undoes, a letter picks a tool (shown in the tooltips),
	// Delete or Backspace removes the selected drawing, the arrow keys nudge it (Shift: ten times).
	// Not while typing on the screenshot. True when the key was used.
	shot_key(e) {
		const a = this.active_annotator();
		if (!a || a.editing) return false;
		const mod = IS_MAC ? e.metaKey : e.ctrlKey;
		if (mod && !e.altKey && !e.shiftKey && String(e.key).toLowerCase() === "z") {
			a.undo();
			return true;
		}
		if (e.ctrlKey || e.metaKey || e.altKey) return false;
		if (e.key === "Delete" || e.key === "Backspace") return a.delete_selected();
		if (String(e.key).startsWith("Arrow")) return a.nudge(e.key, e.shiftKey);
		return a.select_tool_by_key(String(e.key).toLowerCase());
	}

	// Type and urgency behave as radio groups: arrow keys move the choice, Enter goes on.
	chip_key(e) {
		const chip = this.phriend.ball.shadow.activeElement;
		const group = chip && chip.closest && chip.closest("[data-group]");
		if (!group || e.ctrlKey || e.metaKey || e.altKey) return false;
		if (e.key === "Enter") {
			chip.click();
			this.go(1);
			return true;
		}
		const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
		if (!step) return false;
		const chips = [...group.querySelectorAll(".chip")];
		const next = chips[(chips.indexOf(chip) + step + chips.length) % chips.length];
		next.click();
		next.focus();
		return true;
	}

	trap_focus(e) {
		const focusable = [...this.layer.querySelectorAll("button, input, select, textarea, summary, a[href]")].filter(
			(el) => !el.hidden && !el.closest("[hidden]") && el.offsetParent !== null
		);
		if (!focusable.length) return;
		const active = this.phriend.ball.shadow.activeElement;
		const first = focusable[0];
		const last = focusable[focusable.length - 1];
		if (e.shiftKey && (active === first || !this.layer.contains(active))) {
			e.preventDefault();
			last.focus();
		} else if (!e.shiftKey && (active === last || !this.layer.contains(active))) {
			e.preventDefault();
			first.focus();
		}
	}

	// ---------------------------------------------------------------- steps

	// The steps this report goes through: "A few questions" unless the server says no (boot) or it is a test result
	active_steps() {
		const features = this.phriend.host.features || {};
		const ask = Boolean(features.clarifying_questions) && !this.is_test();
		return Object.values(STEP).filter((s) => s !== STEP.ask || ask);
	}

	// one step on (1) or back (-1), past the steps this report leaves out
	go(delta) {
		if (this.step === STEP.ask && delta > 0) this.ask.skipped = false; // Next keeps the answers
		const steps = this.active_steps();
		const at = steps.indexOf(this.step);
		const i = at < 0 ? steps.findIndex((s) => s > this.step) - (delta > 0 ? 1 : 0) : at;
		this.show(steps[Math.max(0, Math.min(steps.length - 1, i + delta))]);
	}

	show(step) {
		const __ = this.__;
		step = Math.max(0, Math.min(LAST_STEP, step));
		const steps = this.active_steps();
		if (!steps.includes(step)) step = STEP.check; // only "A few questions" can be left out
		// nobody gets past the questions without seeing them, also not with the dots or after changing the text
		if (step === STEP.check && steps.includes(STEP.ask) && (this.ask.key !== this.ask_key() || this.ask.loading || this.ask.refreshing)) {
			step = STEP.ask;
		}
		// every question needs an answer, unless it was removed or the questions were skipped
		if (step === STEP.check && steps.includes(STEP.ask) && this.unanswered().length) {
			step = STEP.ask;
			this.ask.missing = true;
		}
		this.step = step;
		this.layer.querySelectorAll(".pane").forEach((pane) => (pane.hidden = pane.dataset.pane !== String(step)));
		this.layer.querySelectorAll(".dot").forEach((dot) => {
			const s = Number(dot.dataset.dot);
			const n = steps.indexOf(s);
			dot.hidden = n < 0;
			dot.classList.toggle("on", s <= step);
			dot.setAttribute("aria-current", s === step ? "step" : "false");
			const name = __("Step {0} of {1}: {2}", [n + 1, steps.length, this.step_title(s)]);
			dot.setAttribute("aria-label", name);
			dot.title = name;
		});
		this.el.title.textContent = this.step_title(step);
		// for screen readers, which don't notice the heading change
		this.el.announce.textContent = __("Step {0} of {1}: {2}", [steps.indexOf(step) + 1, steps.length, this.step_title(step)]);
		if (step === STEP.shot && this.annotator && this.active === 0) this.shot_seen = true;
		if (step === STEP.ask) this.load_questions();
		if (step === STEP.check) this.render_summary();
		this.update_footer();

		const focus = {
			[STEP.kind]: this.layer.querySelector(".chip.on"),
			[STEP.text]: this.el.in_title,
			[STEP.ask]: this.ask.missing && this.el.ask.querySelector(".ask-q.missing [data-ask-own]"),
		}[step];
		this.phriend.sync_flows(); // another step, another height: Phriend stands beside it
		const target = focus || this.el.next;
		if (this.held_focus) this.held_focus.target = target;
		else setTimeout(() => target.focus({ preventScroll: true }), 0);
	}

	// On top again: the focus goes back to where the user was in this report
	resume() {
		const field = this.last_focus && this.last_focus.isConnected ? this.last_focus : this.el.next;
		field.focus({ preventScroll: true });
	}

	release_focus() {
		const held = this.held_focus;
		this.held_focus = null;
		if (!held || !held.target || this.phriend.active_flow() !== this || this.layer.contains(this.phriend.ball.shadow.activeElement)) return;
		held.target.focus({ preventScroll: true });
	}

	step_title(step) {
		const __ = this.__;
		return {
			[STEP.kind]: __("What kind of report?"),
			[STEP.shot]: __("Show what you mean"),
			[STEP.text]: __("What happened?"),
			[STEP.ask]: __("A few questions"),
			[STEP.check]: __("Check and send"),
		}[step];
	}

	update_footer() {
		if (!this.el.back.isConnected) return; // the discard question is showing
		const __ = this.__;
		this.el.back.hidden = this.step === 0;
		// Sending happens on the summary only (PM, 2026-11-15): every report passes "Check and
		// send", so nobody sends something they haven't seen.
		// Cmd/Ctrl+Enter does what the main button does, on every step
		const enter = IS_MAC ? "⌘↩" : "Ctrl+Enter";
		this.el.hint.textContent = this.step === LAST_STEP ? __("{0} sends", [enter]) : __("{0} next", [enter]);
		// the user's own shortcut, changeable here (PM, 2026-11-15); on the first step, where the
		// footer has room and everyone passes
		this.el.shortcut.hidden = this.step !== STEP.kind;
		const keys = format(this.phriend.shortcut);
		this.el.shortcut.textContent = keys ? __("Shortcut: {0} · Change", [keys]) : __("Shortcut: off · Change");
		// The screenshot step: "Next" keeps the screenshot, "Skip" goes on without it (PM,
		// 2026-11-15). Only while there is a screenshot to leave out.
		const on_shot = this.step === STEP.shot;
		const on_ask = this.step === STEP.ask && this.ask.questions.length > 0 && !this.ask.loading && !this.ask.refreshing;
		this.el.skip.hidden = !(on_ask || (on_shot && this.active === 0 && this.include_screenshot && !this.capture_failed));
		this.el.skip.textContent = on_ask ? __("Skip questions") : __("Skip");
		// always "Next": every step is optional anyway, and a label that changes while typing
		// moves the button (UX review of !1162)
		const confirming = this.answers().length > 0;
		const send_label = this.is_test()
			? __("Post to GitLab")
			: confirming
				? __("Confirm and send")
				: __("Send to Phriend");
		this.el.next.disabled = this.step === STEP.ask && (this.ask.loading || this.ask.refreshing);
		this.el.next.textContent = this.step === LAST_STEP ? send_label : __("Next");
	}

	choose(key, value, step) {
		this.values[key] = value;
		this.touched.add(step);
		this.sync_choices();
		if (key === "report_type") this.sync_mode();
		this.update_footer();
	}

	sync_choices() {
		// one Tab stop per group (the chosen chip); arrow keys move within it (chip_key)
		const mark = (selector, key, value) =>
			this.layer.querySelectorAll(selector).forEach((b) => {
				const on = b.dataset[key] === value;
				b.classList.toggle("on", on);
				b.setAttribute("role", "radio");
				b.setAttribute("aria-checked", on ? "true" : "false");
				b.tabIndex = on ? 0 : -1;
			});
		mark("[data-type]", "type", this.values.report_type);
		mark("[data-priority]", "priority", this.values.priority);
		mark("[data-test-result]", "testResult", this.values.test_result);
	}

	// the title the server uses when it's left empty (shown greyed out): where it happened
	built_title() {
		return this.ctx.where || this.ctx.page_title || this.ctx.route || "";
	}

	render_summary() {
		const __ = this.__;
		const v = this.values;
		const ctx = this.ctx;
		const c = ctx.context || {};
		const shot = this.screenshot_canvas();
		const waiting = this.include_screenshot && !this.annotator && !this.capture_failed;
		if (shot) this.shot_seen = true; // the thumbnail below shows it
		const count = (shot ? 1 : 0) + this.images.length;
		const pictures =
			count > 1
				? __("{0} images", [count])
				: shot
					? __("with screenshot")
					: count
						? __("1 image")
						: waiting
							? __("screenshot still being taken…")
							: __("no screenshot");
		const thumb = (i) =>
			`<button type="button" class="to-step" data-dot="${STEP.shot}" data-image="${i}" title="${escape_html(__("Change"))}"><img class="thumb" data-thumb="${i}" alt="${escape_html(i ? __("Image {0}", [i]) : __("Screenshot"))}"></button>`;
		const errors = (c.recent_errors || []).length;
		const failed = (c.failed_requests || []).length;
		const problems = [
			errors ? (errors === 1 ? __("1 error") : __("{0} errors", [errors])) : "",
			failed ? (failed === 1 ? __("1 failed call") : __("{0} failed calls", [failed])) : "",
		].filter(Boolean).join(", ");
		const test = this.is_test();
		const answers = this.answers();
		const facts = [
			...(test ? [[__("GitLab issue"), v.gitlab_issue.trim() || __("not set yet")]] : []),
			...(test ? [[__("Status"), v.test_status ? `→ ${v.test_status}` : __("unchanged")]] : []),
			[__("Page"), ctx.where || ctx.page_title || ctx.route],
			[__("Address"), ctx.page_url],
			[__("Browser"), c.browser],
			[__("Window"), c.viewport],
			[__("Version"), version_of(c.versions)],
			[__("Problems on the page"), problems || __("None")],
		].filter(([, value]) => value);

		this.el.summary.innerHTML = `
			<div class="summary">
				<div>
					<button type="button" class="to-step" data-dot="${STEP.text}" title="${escape_html(__("Change"))}">
						<h3 class="${v.title.trim() ? "" : "built"}">${escape_html(v.title.trim() || this.built_title())}</h3>
					</button>
					<button type="button" class="to-step" data-dot="${STEP.kind}" title="${escape_html(__("Change"))}">
						<p class="meta">${escape_html(
							[
								__(type_label(v.report_type)),
								test ? __(result_label(v.test_result)) : __(v.priority),
								pictures,
							].join(" · ")
						)}</p>
					</button>
					${v.comment.trim() ? `<button type="button" class="to-step" data-dot="${STEP.text}" title="${escape_html(__("Change"))}"><p class="comment">${escape_html(v.comment.trim())}</p></button>` : ""}
					${answers.length ? this.answers_html(answers) : ""}
					<p class="facts-title">${escape_html(__("Phriend adds this for you"))}</p>
					${facts.map(([k, val]) => `<div class="fact"><span>${escape_html(k)}</span><span>${escape_html(val)}</span></div>`).join("")}
					<details><summary>${escape_html(__("Everything that is sent"))}</summary><pre></pre></details>
				</div>
				<div>${shot ? thumb(0) : ""}${
					this.images.length ? `<div class="thumbs">${this.images.map((_, n) => thumb(n + 1)).join("")}</div>` : ""
				}</div>
			</div>`;
		this.el.summary.querySelector("pre").textContent = JSON.stringify(this.args_without_screenshot(), null, 2);
		if (shot) this.el.summary.querySelector('[data-thumb="0"]').src = shot.toDataURL("image/jpeg", 0.7);
		this.images.forEach(({ annotator }, n) => {
			this.el.summary.querySelector(`[data-thumb="${n + 1}"]`).src = annotator.result().toDataURL("image/jpeg", 0.7);
		});
	}

	// ----------------------------------------------------------- screenshot

	// The promise is set at once, so send() always waits for it. The capture only starts while
	// the flow is still open: it may change the page for a moment (capture.js), and the flow
	// covers the page while it does.
	start_capture() {
		const key = this.ctx.ref_doctype || String(this.ctx.route || "").split("/")[0] || "page";
		this.capturing = (async () => {
			await sleep(180); // let the panel appear first: drawing the page holds up the browser
			if (!this.layer.isConnected) throw new Error("closed before the screenshot");
			return capture(key, this.below);
		})();
		this.capturing.then(
			({ canvas }) => this.layer.isConnected && this.use_screenshot(canvas),
			(e) => {
				console.warn("Phriend could not take a screenshot", e);
				this.capture_failed = true;
				if (this.layer.isConnected) this.show_no_screenshot();
			}
		).finally(() => this.release_focus());
		setTimeout(() => this.release_focus(), HOLD_FOCUS_MS);
	}

	use_screenshot(canvas) {
		this.annotator = new Annotator(this.el.shot, canvas, this.__);
		this.page_thumb = thumbnail(canvas);
		this.sync_screenshot_state(); // also right when "Skip" was pressed before it was ready
		this.render_strip();
		// seen only when it is the one shown, not behind an added image
		if (this.step === STEP.shot && this.active === 0) this.shot_seen = true;
		if (this.step === STEP.check) this.render_summary(); // it said "still being taken"
		this.update_footer();
	}

	show_no_screenshot() {
		const __ = this.__;
		this.el.shot.innerHTML = `<div class="no-shot"><strong>${escape_html(
			__("No screenshot this time.")
		)}</strong><span>${escape_html(__("Describe what you see in the next step instead."))}</span></div>`;
		this.el.shot_hint.textContent = "";
		this.render_strip();
		this.update_footer(); // nothing to skip any more
	}

	toggle_screenshot() {
		this.include_screenshot = !this.include_screenshot;
		this.touched.add(STEP.shot);
		this.sync_screenshot_state();
		this.render_strip();
		this.update_footer();
	}

	// "Skip" on the screenshot step: on to the next step, without the screenshot. Coming back,
	// "Use the screenshot" brings it back.
	skip_screenshot() {
		if (this.include_screenshot) this.toggle_screenshot();
		this.show(STEP.shot + 1);
	}

	sync_screenshot_state() {
		const __ = this.__;
		const on = this.include_screenshot;
		const wrap = this.el.shot.querySelector(".annotator");
		// left out: dimmed, and nothing to draw on
		if (wrap) wrap.classList.toggle("off", !on);
		// the button and the hint speak of the page screenshot; an added image is taken out with its ×
		this.el.toggle_shot.hidden = !this.annotator || this.active !== 0;
		if (this.active !== 0) {
			this.el.shot_hint.textContent = __("Draw on this image, or black out private data.");
			return;
		}
		if (this.capture_failed) {
			this.el.shot_hint.textContent = "";
			return;
		}
		this.el.toggle_shot.innerHTML = `${on ? ICON_NO_SHOT : ICON_SHOT}<span>${escape_html(
			on ? __("Leave out the screenshot") : __("Use the screenshot")
		)}</span>`;
		this.el.shot_hint.textContent = on
			? __("Draw an arrow to the problem, box it, write on it, or black out private data.")
			: __("The report goes out without a screenshot.");
	}

	screenshot_canvas() {
		if (!this.include_screenshot || !this.annotator) return null;
		return this.annotator.result();
	}

	// the drawing tools work on what is shown: the page screenshot (while it is used) or an image
	active_annotator() {
		if (this.active) return this.images[this.active - 1].annotator;
		return this.include_screenshot ? this.annotator : null;
	}

	// ------------------------------------------------------- added images

	// The row under the screenshot: the page screenshot, the added images (each with ×), and
	// "Upload image". A click shows that one to draw on.
	render_strip() {
		const __ = this.__;
		const item = (i, label, url, off) => {
			const on = this.active === i;
			const image = url ? `<img alt="" src="${url}">` : `<span>${escape_html(label)}</span>`;
			// the page screenshot's × leaves it out, as "Leave out the screenshot" does; "Use the screenshot" brings it back
			const removable = i || (this.include_screenshot && this.annotator && !this.capture_failed);
			const remove = removable
				? `<button type="button" class="strip-remove" data-remove-image="${i}" aria-label="${escape_html(__("Remove {0}", [label]))}" title="${escape_html(__("Remove"))}">×</button>`
				: "";
			return `<span class="strip-item"><button type="button" class="strip-thumb${on ? " on" : ""}${off ? " off" : ""}" data-pick-image="${i}" aria-pressed="${on}" aria-label="${escape_html(label)}" title="${escape_html(label)}">${image}</button>${remove}</span>`;
		};
		const page = item(0, __("Screenshot"), this.page_thumb, !this.include_screenshot || this.capture_failed);
		const added = this.images.map(({ thumb }, n) => item(n + 1, __("Image {0}", [n + 1]), thumb)).join("");
		const room = this.images.length < MAX_IMAGES;
		const add = room
			? `<button type="button" class="strip-add" data-add-image title="${escape_html(__("From a file, or paste ({0}) or drop it here", [IS_MAC ? "⌘V" : "Ctrl+V"]))}"><span aria-hidden="true">+</span>${escape_html(__("Upload image"))}</button>`
			: `<span class="strip-note">${escape_html(__("Up to {0} images", [MAX_IMAGES]))}</span>`;
		const take = room && can_minimize()
			? `<button type="button" class="strip-add strip-take" data-float title="${escape_html(__("Go to another page or ERP tab and take a screenshot there. The report waits in a small box."))}">${ICON_CAMERA}${escape_html(__("Add screenshot"))}</button>`
			: "";
		this.el.strip.innerHTML = page + added + add + take;
	}

	select_image(i) {
		const a = this.active_annotator();
		if (a) a.clear_selection();
		this.active = Math.max(0, Math.min(this.images.length, i));
		this.el.shot.hidden = this.active !== 0;
		this.images.forEach(({ box }, n) => (box.hidden = this.active !== n + 1));
		if (this.step === STEP.shot && this.active === 0 && this.annotator) this.shot_seen = true;
		this.sync_screenshot_state();
		this.render_strip();
		this.update_footer();
	}

	// Files from the picker, the clipboard or a drop: each becomes an image to draw on. Shows the
	// screenshot step with the last one, so nothing is added unseen.
	async add_images(files) {
		const __ = this.__;
		const images = files.filter((file) => file && String(file.type).startsWith("image/"));
		const room = MAX_IMAGES - this.images.length;
		let added = 0;
		let problem = files.length > images.length ? __("Only images can be added.") : "";
		if (images.length > room) problem = __("Up to {0} images", [MAX_IMAGES]);
		for (const file of images.slice(0, Math.max(0, room))) {
			let canvas;
			try {
				canvas = await image_canvas(file);
			} catch (e) {
				console.warn("Phriend could not read an image", e);
				problem = __("That image could not be read.");
				continue;
			}
			if (!this.layer.isConnected || this.images.length >= MAX_IMAGES) return;
			this.add_image_canvas(canvas);
			added += 1;
		}
		if (added) {
			this.touched.add(STEP.shot);
			if (this.step !== STEP.shot) this.show(STEP.shot);
			this.select_image(this.images.length);
		}
		if (problem) {
			this.el.shot_hint.textContent = problem;
			this.el.announce.textContent = problem;
		}
	}

	// ---------------------------------------------------------- floating bar

	// "Minimize": the dialog steps away and a small window above all tabs takes over, so the user
	// can go to other ERP tabs for screenshots. The ERP tab in front draws itself: no permission,
	// no picker. Other sites can't be captured (the browser would ask to share the screen; users
	// did not want that, #2328). "Open" brings the dialog back.
	async float_report() {
		if (this.bar) return;
		const __ = this.__;
		// one bar at a time: a report minimized earlier comes back
		for (const flow of [...this.phriend.flows]) if (flow.bar) flow.leave_bar();
		const bar = await this.open_bar();
		if (!bar) {
			this.el.announce.textContent = __("The floating window could not be opened.");
			return;
		}
		if (!this.layer.isConnected) return bar.close(); // closed meanwhile
		this.bar = bar;
		this.layer.style.display = "none";
		this.phriend.sync_flows();
		if (bar.in_page) this.start_relay();
		this.update_bar();
	}

	// Back from the bar, closed from here rather than with its own "Open"
	leave_bar() {
		const bar = this.bar;
		this.unfloat();
		bar.close();
	}

	// The floating bar's window, with its buttons wired to the report
	open_bar() {
		return open_float({
			__: this.__,
			theme_from: this.phriend.ball.host,
			in_page: can_float() ? null : this.phriend.ball.shadow,
			max: MAX_IMAGES,
			on_capture: () => this.bar_capture(),
			on_images: (files) => this.bar_images(files),
			on_open: () => this.unfloat(),
			on_discard: () => {
				this.bar = null;
				this.layer.style.display = "";
				this.close(true);
			},
		});
	}

	// "Capture": the ERP tab in front draws itself (this one or another, tab_bridge.js), then the
	// bar asks which part to keep and lends it the image's drawing box, to draw on as in the
	// dialog. Another site in front: the bar says it can't be captured.
	async bar_capture() {
		if (!this.bar || this.bar_busy || this.images.length >= MAX_IMAGES) return;
		const __ = this.__;
		const bar = this.bar;
		this.bar_busy = true;
		this.update_bar({ hint: __("Taking the screenshot…") });
		let screen = null;
		let problem = "";
		try {
			const url = await this.phriend.tabs.capture_front();
			if (url) screen = await data_url_canvas(url);
		} catch (e) {
			console.warn("Phriend could not capture the ERP tab", e);
			problem = (e && e.message) || String(e);
		}
		this.bar_busy = false;
		if (this.bar !== bar) return;
		if (problem) return this.update_bar({ hint: __("Could not capture: {0}", [problem]), warn: true });
		if (!screen) return this.update_bar({ hint: __("Only ERP tabs can be captured. Go to one and Capture."), warn: true });
		this.update_bar();
		const canvas = await bar.crop(screen);
		if (!canvas || this.bar !== bar || this.images.length >= MAX_IMAGES) return this.update_bar();
		this.add_image_canvas(canvas);
		this.touched.add(STEP.shot);
		const image = this.images[this.images.length - 1];
		const result = await bar.edit(image.box, image.annotator);
		// the drawing box comes back to the dialog, drawings and all
		image.box.hidden = true;
		this.el.shots.appendChild(image.box);
		const index = this.images.indexOf(image) + 1;
		if (result === "remove" && index) this.remove_image(index);
		else if (image.annotator.has_drawing()) this.touched.add(STEP.shot);
		// the bar was closed while drawing: the dialog is back, show what it shows
		if (this.bar !== bar && this.layer.isConnected) this.select_image(this.active);
		this.update_bar(result === "remove" ? {} : { hint: __("Added. Next tab, or Open to send.") });
	}

	// Screenshots pasted or dropped on the bar: the same as on the dialog, said on the bar
	async bar_images(files) {
		if (!this.bar || this.bar_busy) return;
		const __ = this.__;
		const before = this.images.length;
		this.bar_busy = true;
		this.update_bar();
		try {
			await this.add_images(files);
		} finally {
			this.bar_busy = false;
		}
		const added = this.images.length - before;
		// add_images says what went wrong on the dialog's hint
		if (added) this.update_bar({ hint: __("Added. Next tab, or Open to draw and send.") });
		else this.update_bar({ hint: this.el.shot_hint.textContent, warn: true });
	}

	unfloat() {
		if (!this.bar) return;
		this.bar = null;
		this.end_relay();
		if (!this.layer.isConnected) return;
		this.layer.style.display = "";
		this.phriend.bring_to_top(this);
		this.show(STEP.shot);
		this.select_image(this.images.length);
		window.focus(); // best effort: Chrome may keep the tab the user is on
	}

	update_bar(extra = {}) {
		if (!this.bar) return;
		this.bar.update({
			count: this.images.length,
			busy: this.bar_busy,
			...extra,
		});
		if (this.relay_id) this.post_minimized();
	}

	// ---- outside Chrome: the bar in every ERP tab. This tab keeps the report; the others send
	// it their screenshots (remote_bar below), and their Open and Discard come here.

	start_relay() {
		this.relay_id = `${this.phriend.tabs.tab}-${Date.now().toString(36)}`;
		this.phriend.minimized = this;
		this.on_relay_gone = () => this.phriend.tabs.post({ type: "report-end", report: this.relay_id });
		window.addEventListener("pagehide", this.on_relay_gone);
	}

	end_relay() {
		if (!this.relay_id) return;
		this.phriend.tabs.post({ type: "report-end", report: this.relay_id });
		window.removeEventListener("pagehide", this.on_relay_gone);
		if (this.phriend.minimized === this) this.phriend.minimized = null;
		this.relay_id = null;
	}

	post_minimized() {
		this.phriend.tabs.post({ type: "report-min", report: this.relay_id, count: this.images.length, title: document.title });
	}

	// A message from another ERP tab's bar (index.js passes them on)
	relay(message) {
		if (!this.relay_id || !this.bar) return;
		if (message.type === "report-who") return this.post_minimized();
		if (message.report !== this.relay_id) return;
		const bar = this.bar;
		if (message.type === "report-add") this.add_relayed(message);
		else if (message.type === "report-open") {
			this.unfloat();
			bar.close();
		} else if (message.type === "report-discard") {
			this.end_relay();
			this.bar = null;
			bar.close();
			this.layer.style.display = "";
			this.close(true);
		}
	}

	// A screenshot from another tab's bar, with what was drawn on it there
	async add_relayed({ url, shapes }) {
		if (this.images.length >= MAX_IMAGES) return;
		let canvas;
		try {
			canvas = await data_url_canvas(url);
		} catch (e) {
			return console.warn("Phriend could not read a screenshot from another tab", e);
		}
		if (!this.layer.isConnected || this.images.length >= MAX_IMAGES) return;
		this.add_image_canvas(canvas);
		const { annotator } = this.images[this.images.length - 1];
		(shapes || []).forEach((shape) => annotator.shapes.push(shape));
		annotator.redraw();
		this.touched.add(STEP.shot);
		this.update_bar({ hint: this.__("Added from another tab.") });
	}

	add_image_canvas(canvas) {
		const box = document.createElement("div");
		box.className = "shot";
		box.hidden = true;
		this.el.shots.appendChild(box);
		this.images.push({ annotator: new Annotator(box, canvas, this.__), box, thumb: thumbnail(canvas) });
		this.render_strip();
	}

	remove_image(i) {
		if (i === 0) {
			this.select_image(0);
			if (this.include_screenshot) this.toggle_screenshot();
			if (this.step === STEP.check) this.render_summary();
			return;
		}
		const image = this.images[i - 1];
		if (!image) return;
		image.box.remove();
		this.images.splice(i - 1, 1);
		this.touched.add(STEP.shot);
		// the one shown went: its neighbour on the left; one further left: the same one again.
		// Set before select_image, which clears the selection of the one shown (gone, if it was this)
		this.active = this.active === i ? i - 1 : this.active > i ? this.active - 1 : this.active;
		this.select_image(this.active);
		if (this.step === STEP.check) this.render_summary();
	}

	// ----------------------------------------------------------------- send

	args_without_screenshot() {
		const v = this.values;
		const ctx = this.ctx;
		if (this.is_test()) {
			return {
				gitlab_issue: v.gitlab_issue.trim(),
				result: v.test_result,
				status: v.test_status || "",
				title: v.title.trim(),
				comment: v.comment.trim(),
				route: ctx.route || "",
				page_url: ctx.page_url,
				page_title: ctx.where || ctx.page_title || "",
				context: ctx.context,
			};
		}
		return {
			title: v.title.trim(),
			comment: v.comment.trim(),
			report_type: v.report_type,
			priority: v.priority,
			route: ctx.route || "",
			page_url: ctx.page_url,
			page_title: ctx.where || ctx.page_title || "",
			ref_doctype: ctx.ref_doctype || null,
			ref_docname: ctx.ref_docname || null,
			context: ctx.context,
			validation: this.answers(),
			// skipped or left unanswered: asked again when someone creates the GitLab issue
			questions: this.answers().length ? [] : this.ask.questions.map(({ text, options }) => ({ text, options })),
			question_feedback: this.question_feedback(),
		};
	}

	// ------------------------------------------------------ a few questions

	ask_key() {
		const v = this.values;
		return JSON.stringify([v.title.trim(), v.comment.trim(), v.report_type]);
	}

	// what the server needs to know about the report for the questions
	about_report() {
		const v = this.values;
		return {
			title: v.title.trim(),
			comment: v.comment.trim(),
			report_type: v.report_type,
			route: this.ctx.route || "",
			ref_doctype: this.ctx.ref_doctype || null,
			ref_docname: this.ctx.ref_docname || null,
		};
	}

	// A call that gives up after a while: null then, and on any failure
	async try_call(method, args) {
		try {
			const result = call(method, args, this.phriend.host.csrf_token());
			return await Promise.race([result, sleep(ASK_TIMEOUT_MS).then(() => null)]);
		} catch (e) {
			console.warn("Phriend: the questions step could not reach the server", e);
			return null;
		}
	}

	// The questions for the report as it is now: asked again only when its text or type changed.
	async load_questions() {
		const key = this.ask_key();
		if (this.ask.key === key) return this.render_ask();
		const ask = new_ask(key);
		this.ask = ask;
		this.render_ask();
		const result = await this.fetch_questions({});
		if (!this.layer.isConnected || this.ask !== ask) return; // closed, or the text changed meanwhile
		ask.loading = false;
		ask.questions = result || [];
		this.render_ask();
		this.update_footer();
	}

	// [{text, options, pick, own}] from the server: the model's, else the built-in ones; null when unreachable
	async fetch_questions(extra) {
		// only a screenshot the user has seen, as for sending it
		const shot = this.include_screenshot && this.annotator && this.shot_seen ? to_data_url(this.annotator.result()) : null;
		const method = "phamos.phriend.api.get_clarifying_questions";
		const about = { ...this.about_report(), ...extra };
		const result =
			(await this.try_call(method, { ...about, screenshot: shot })) ||
			(await this.try_call(method, { ...about, use_ai: 0 })); // the built-in questions
		// null: the server could not be reached (not the same as "no other questions")
		if (!result) return null;
		return (result.questions || []).map((q) => ({ ...q, pick: 0, own: "" }));
	}

	// "Other questions": the answered ones stay, the others count as not relevant and new ones fill up to 3
	async other_questions() {
		const ask = this.ask;
		if (ask.loading || ask.refreshing) return;
		const keep = ask.questions.filter((q) => q.pick || q.own.trim());
		ask.rejected.push(...ask.questions.filter((q) => !keep.includes(q)).map((q) => q.text));
		ask.questions = keep;
		ask.missing = false; // the new questions aren't marked before the next Next
		ask.refreshing = true;
		ask.none_left = false;
		ask.failed = false;
		this.render_ask();
		this.update_footer();
		const fresh = await this.fetch_questions({ keep: keep.map((q) => q.text), rejected: ask.rejected });
		if (!this.layer.isConnected || this.ask !== ask) return;
		ask.refreshing = false;
		ask.failed = !fresh;
		ask.questions.push(...(fresh || []));
		ask.none_left = Boolean(fresh) && !fresh.length;
		this.render_ask();
		this.update_footer();
		const first = this.el.ask.querySelector(`[data-ask-own="${keep.length}"]`) || this.el.ask.querySelector("[data-ask-other]");
		if (first) first.focus({ preventScroll: false });
	}

	// "Not relevant": the question goes, and is never asked again for this report
	remove_question(i) {
		const ask = this.ask;
		const [q] = ask.questions.splice(i, 1);
		if (q) {
			ask.rejected.push(q.text);
			ask.removed.push(q.text); // kept with the report, so Phriend asks it less (question_feedback)
		}
		this.render_ask();
		this.update_footer();
		const next = this.el.ask.querySelector(`[data-ask-remove="${Math.min(i, ask.questions.length - 1)}"]`);
		(next || this.el.ask.querySelector("[data-ask-other]")).focus();
	}

	render_ask() {
		const __ = this.__;
		const a = this.ask;
		if (a.loading) {
			this.el.ask.innerHTML = `<p class="reported-empty"><span class="spinner"></span>${escape_html(__("Phriend is reading your report…"))}</p>`;
			return;
		}
		const other = a.refreshing
			? `<p class="reported-empty"><span class="spinner"></span>${escape_html(__("Phriend is thinking again…"))}</p>`
			: `<div class="ask-other">
				${a.none_left ? `<p class="reported-empty">${escape_html(__("No other questions came up."))}</p>` : ""}
				${a.failed ? `<p class="reported-empty">${escape_html(__("Phriend could not be reached. Try again."))}</p>` : ""}
				<button type="button" class="btn ask-other-btn" data-ask-other>${escape_html(__("Other questions"))}</button>
				<span class="reported-empty">${escape_html(__("Not the right questions? Phriend thinks again."))}</span>
			</div>`;
		if (!a.questions.length) {
			this.el.ask.innerHTML = `<p class="reported-empty">${escape_html(
				a.rejected.length ? __("No questions left.") : __("Questions are not available right now. You can send your report without them.")
			)}</p><div class="gap"></div>${other}`;
			return;
		}
		this.el.ask.innerHTML = `
			<p class="ask-intro">${escape_html(__("The work is checked against your answers. Remove a question with × or Not relevant if it doesn't fit."))}</p>
			<p class="ask-missing" data-ask-missing role="alert" hidden>${escape_html(__("Answer each question, remove it with ×, or press Skip questions."))}</p>
			${a.questions
				.map(
					(q, i) => `
				<div class="ask-q">
					<div class="ask-head">
						<label class="field" id="${this.uid}-ask-${i}" for="${this.uid}-in-own-${i}">${escape_html(q.text)}<span class="ask-required" aria-hidden="true"> *</span></label>
						<button type="button" class="ask-remove" data-ask-remove="${i}" title="${escape_html(__("Not relevant: remove this question"))}" aria-label="${escape_html(__("Not relevant: remove {0}", [q.text]))}">${ICON_REMOVE}</button>
					</div>
					<div class="chips" role="group" aria-labelledby="${this.uid}-ask-${i}">${q.options
						.map(
							(o, j) =>
								`<button type="button" class="chip slim" data-ask-question="${i}" data-ask-option="${j + 1}">${escape_html(o)}</button>`
						)
						.join("")}<button type="button" class="chip slim ask-not-relevant" data-ask-remove="${i}" title="${escape_html(__("Not relevant: remove this question"))}">${escape_html(__("Not relevant"))}</button></div>
					<input class="input" id="${this.uid}-in-own-${i}" data-ask-own="${i}" maxlength="500" autocomplete="off" aria-required="true" placeholder="${escape_html(q.options.length ? __("Or in your own words") : __("Your answer"))}">
				</div>`
				)
				.join("")}
			${other}
			<div class="gap"></div>
			<label class="field" for="${this.uid}-in-more">${escape_html(__("Anything else?"))}</label>
			<input class="input" id="${this.uid}-in-more" maxlength="1000" autocomplete="off">`;
		this.el.ask.querySelectorAll("[data-ask-own]").forEach((input) => {
			const q = a.questions[Number(input.dataset.askOwn)];
			input.value = q.own || "";
			input.addEventListener("input", (e) => {
				q.own = e.target.value;
				this.sync_answers();
			});
		});
		const more = this.el.ask.querySelector(`#${this.uid}-in-more`);
		more.value = a.more;
		more.addEventListener("input", (e) => (a.more = e.target.value));
		this.sync_answers();
	}

	// option is counted from 1, so a data attribute of "0" never reads as "no option"
	pick_answer(question, option) {
		const q = this.ask.questions[question];
		if (!q) return;
		q.pick = q.pick === option ? 0 : option; // a second click takes it back
		this.ask.skipped = false;
		this.sync_answers();
	}

	sync_answers() {
		// after a Next with questions left open: those are marked until they have an answer
		const open = this.ask.missing ? this.unanswered() : [];
		this.el.ask.querySelectorAll(".ask-q").forEach((box, i) => box.classList.toggle("missing", open.includes(this.ask.questions[i])));
		const note = this.el.ask.querySelector("[data-ask-missing]");
		if (note) note.hidden = !open.length;
		this.el.ask.querySelectorAll("[data-ask-option]").forEach((b) => {
			const q = this.ask.questions[Number(b.dataset.askQuestion)];
			const on = Boolean(q) && q.pick === Number(b.dataset.askOption);
			b.classList.toggle("on", on);
			b.setAttribute("aria-pressed", on ? "true" : "false");
		});
	}

	// the questions without an option picked or an own answer; none once the questions were skipped
	unanswered() {
		const a = this.ask;
		if (a.skipped || a.loading || a.refreshing) return [];
		return a.questions.filter((q) => !q.pick && !(q.own || "").trim());
	}

	skip_questions() {
		this.ask.skipped = true;
		this.show(STEP.check);
	}

	// [{q, a}], the chosen option and what was typed: nothing when skipped or for a test result
	answers() {
		const a = this.ask;
		if (a.skipped || a.loading || a.refreshing || a.key !== this.ask_key() || !this.active_steps().includes(STEP.ask)) return [];
		const out = a.questions
			.map((q) => ({
				q: q.text,
				a: [q.pick ? q.options[q.pick - 1] : "", (q.own || "").trim()].filter(Boolean).join(", "),
			}))
			.filter((row) => row.a);
		if (a.more.trim()) out.push({ q: this.__("Anything else?"), a: a.more.trim() });
		return out;
	}

	// The questions removed with × and the ones answered, for the next reports from this page; null when none
	question_feedback() {
		const a = this.ask;
		if (a.loading || a.refreshing || a.key !== this.ask_key() || !this.active_steps().includes(STEP.ask)) return null;
		const answered = a.skipped ? [] : a.questions.filter((q) => q.pick || (q.own || "").trim()).map((q) => q.text);
		return answered.length || a.removed.length ? { answered, removed: a.removed } : null;
	}

	answers_html(answers) {
		const __ = this.__;
		return `<div class="answers">
			<p class="field">${escape_html(__("Validation: did we get this right?"))}</p>
			<ul>${answers.map(({ q, a }) => `<li>${escape_html(q)} → <b>${escape_html(a)}</b></li>`).join("")}</ul>
			<button type="button" class="link" data-dot="${STEP.ask}">${escape_html(__("Change answers"))}</button>
		</div>`;
	}

	send() {
		if (this.is_test() && !this.values.gitlab_issue.trim()) {
			// nowhere to post it: back to the field, with a word why
			this.show(STEP.kind);
			this.el.test_from.classList.add("warn");
			this.el.test_from.textContent = this.__("Enter the GitLab issue first.");
			setTimeout(() => this.el.in_gitlab.focus(), 0);
			return;
		}
		const args = this.args_without_screenshot();
		// Only a screenshot the user has seen goes out: on the screenshot step or as the thumbnail
		// on the summary. One still being taken, or not looked at, stays here (GDPR review of
		// !1162: an unseen screenshot can't have been blacked out).
		const include = this.include_screenshot && !this.capture_failed && Boolean(this.annotator) && this.shot_seen;
		// the added images were all shown when they were added (add_images)
		const added = this.images.map(({ annotator }) => annotator);
		const flow = this;
		const report = {
			id: this.id,
			draft: {
				id: this.id,
				title: this.values.title,
				comment: this.values.comment,
				report_type: this.values.report_type,
				priority: this.values.priority,
				gitlab_issue: this.values.gitlab_issue,
				test_result: this.values.test_result,
				test_status: this.values.test_status,
				has_screenshot: include,
				ask: this.ask,
			},
			test: this.is_test(),
			canvas: null, // the screenshot with the drawing, kept for "Edit" after a failure
			images: [], // the added images with their drawings, kept the same way
			// encodes the screenshot after the flow closed, so closing feels instant
			async args() {
				const canvas = include && flow.annotator ? flow.annotator.result() : null;
				report.canvas = canvas;
				report.images = added.map((a) => a.result());
				flow.annotator = null;
				flow.images = [];
				return {
					...args,
					context: JSON.stringify(args.context),
					screenshot: canvas ? to_data_url(canvas) : null,
					images: report.images.map(to_data_url).filter(Boolean),
				};
			},
		};
		this.close(true, true);
		this.sender.send(report);
	}

	// ---------------------------------------------------------------- close

	is_dirty() {
		return (
			this.values.title.trim() ||
			this.values.comment.trim() ||
			(this.annotator && this.annotator.has_drawing()) ||
			this.images.length
		);
	}

	close(force = false, sent = false) {
		if (this.phriend.recording) return this.stop_editing_shortcut();
		if (!force && this.is_dirty()) return this.ask_discard();
		const ball = this.phriend.ball;
		if (this.bar) {
			const bar = this.bar;
			this.bar = null;
			bar.close();
			this.layer.style.display = "";
		}
		this.end_relay();
		ball.host.removeEventListener("keydown", this.on_host_key);
		document.removeEventListener("keydown", this.on_page_key, true);
		document.removeEventListener("paste", this.on_paste, true);
		if (!sent) {
			this.annotator = null;
			this.images = [];
		}
		if (!sent) {
			// closed without sending: a draft kept from an earlier failure goes too (the user
			// confirmed that when there was text; with none there is nothing to lose)
			drop_draft(this.id, this.phriend.host.user);
			this.phriend.sync_pending();
		}
		this.phriend.recording = false;
		const finish = () => {
			this.layer.remove();
			this.phriend.remove_flow(this);
		};
		// Sent while the screenshot is still being taken: the panel goes at once, the dimmed
		// page stays until the capture is done (it may shift the page for a moment).
		if (sent && this.capturing && !this.annotator && !this.capture_failed) {
			this.el.panel.remove();
			this.capturing.then(finish, finish);
		} else {
			finish();
		}
		const below = this.phriend.active_flow();
		if (below && below !== this) {
			below.resume();
		} else if (this.previous_focus && this.previous_focus.focus) {
			try {
				this.previous_focus.focus({ preventScroll: true });
			} catch (e) {
				// the element is gone
			}
		}
	}

	// ------------------------------------------------------------- reported

	// The open reports about this page or record, on the first step: someone may have reported
	// it already (PM, 2026-11-15). Each opens in a new tab, so the report in progress stays.
	async load_reported() {
		const __ = this.__;
		const box = this.layer.querySelector("[data-reported]");
		let result;
		try {
			result = await call(
				"phamos.phriend.api.get_open_reports",
				{ route: this.ctx.route || "", ref_doctype: this.ctx.ref_doctype || "", ref_docname: this.ctx.ref_docname || "" },
				this.phriend.host.csrf_token()
			);
		} catch (e) {
			this.reported_unavailable = true;
			box.hidden = true; // not worth a message: reporting still works
			return;
		}
		if (!box.isConnected) return;
		const reports = (result && result.reports) || [];
		// Where the reports about this place stand, in the Implementation Cockpit (#1671)
		const cockpit = this.phriend.host.open_status
			? `<button type="button" class="link reported-cockpit" data-reported-cockpit>${escape_html(__("See their status"))} ↗</button>`
			: "";
		// on the Issue list only: look for duplicates among all open Phriend reports
		const find = this.can_find_duplicates()
			? `<button type="button" class="btn small red" data-find-duplicates>${escape_html(__("Identify duplicates"))}</button>`
			: "";
		const actions = find || cockpit ? `<span class="reported-actions">${find}${cockpit}</span>` : "";
		const bind_cockpit = () => {
			const link = box.querySelector("[data-reported-cockpit]");
			if (link) link.addEventListener("click", () => this.phriend.host.open_status(this.ctx));
		};
		if (!reports.length) {
			box.innerHTML = `<p class="reported-empty">${escape_html(__("No open reports about this page yet."))}${actions}</p>`;
			bind_cockpit();
			return;
		}
		const items = reports.map((r) => this.report_row(r)).join("");
		const more =
			result.count > reports.length && this.phriend.host.open_reports
				? `<button type="button" class="link reported-all" data-reported-all>${escape_html(__("Show all {0}", [result.count]))}</button>`
				: "";
		box.innerHTML = `
			<p class="reported-head">${escape_html(__("Already reported here"))} <span class="reported-count">${escape_html(String(result.count))}</span>${actions}</p>
			<ul>${items}</ul>${more}`;
		const all = box.querySelector("[data-reported-all]");
		if (all) all.addEventListener("click", () => this.phriend.host.open_reports());
		bind_cockpit();
	}

	// One report as a row, in columns that line up across rows: type, title, reporter, age, status.
	// Opens in a new tab, so the report in progress stays.
	// pick: a tick box in front, for choosing what to merge (ticked at first)
	report_row(r, pick = false) {
		const __ = this.__;
		const by = r.gitlab ? `${r.reported_by} · GitLab ${r.gitlab}` : r.reported_by;
		const box = pick
			? `<input type="checkbox" class="dup-pick" data-pick="${escape_html(r.name)}" checked aria-label="${escape_html(__("Select {0}", [r.name]))}">`
			: "";
		return `<li>${box}<a href="${escape_html(this.phriend.host.issue_url(r.name))}" target="_blank" rel="noopener">
			<span class="reported-type"><span>${escape_html(__(type_label(r.type)))}</span></span>
			<span class="reported-title" title="${escape_html(r.title)}">${escape_html(r.title)}</span>
			<span class="reported-by" title="${escape_html(by)}">${escape_html(by)}</span>
			<span class="reported-when">${escape_html(r.when)}</span>
			<span class="reported-status">${escape_html(r.status)}</span>
		</a></li>`;
	}

	// ----------------------------------------------------------- duplicates

	// Only on the Issue list in Desk: that is where the reports are triaged.
	can_find_duplicates() {
		const ctx = this.ctx;
		const app = ctx.context && ctx.context.app;
		return app === "Desk" && ctx.ref_doctype === "Issue" && !ctx.ref_docname && !String(ctx.route || "").startsWith("Form");
	}

	// "Identify duplicates": the open Phriend reports that look the same or contradict each other,
	// in place of the first step. Nothing is changed; Back returns to the report.
	async show_duplicates() {
		const __ = this.__;
		this.in_duplicates = true;
		this.merge = null;
		this.dup_banner = null;
		this.layer.querySelectorAll(".pane").forEach((pane) => (pane.hidden = pane !== this.el.duplicates));
		this.el.dots.hidden = true;
		this.groups_footer();
		this.el.duplicates.innerHTML = `<p class="reported-empty"><span class="spinner"></span>${escape_html(__("Checking the open Phriend reports…"))}</p>`;
		setTimeout(() => this.el.footer.querySelector("[data-dup-back]").focus({ preventScroll: true }), 0);

		const run = (this.duplicates_run = (this.duplicates_run || 0) + 1);
		let result;
		try {
			result = await call("phamos.phriend.duplicates.find_duplicates", {}, this.phriend.host.csrf_token());
		} catch (e) {
			if (run !== this.duplicates_run || !this.in_duplicates) return;
			this.el.duplicates.innerHTML = `<p class="reported-empty warn">${escape_html(
				e.message && e.kind === "server" ? e.message : __("That didn't work. Try again.")
			)}<button type="button" class="btn small" data-dup-retry>${escape_html(__("Try again"))}</button></p>`;
			return;
		}
		if (run !== this.duplicates_run || !this.in_duplicates) return; // Back was pressed meanwhile
		this.dup_result = { checked: 0, capped: false, groups: [], ...(result || {}) };
		this.render_duplicates();
	}

	groups_footer() {
		const __ = this.__;
		this.el.title.textContent = __("Possible duplicates");
		this.el.announce.textContent = __("Possible duplicates");
		this.el.footer.innerHTML = `<button type="button" class="btn" data-dup-back>${escape_html(__("Back"))}</button><span class="grow"></span>`;
	}

	// The groups. Looks the same: tick what really is, then merge, or say it's not the same.
	// Contradicting: can't be merged, a person decides (Send for review).
	render_duplicates() {
		const __ = this.__;
		const { checked, capped, groups } = this.dup_result;
		const count = groups.length === 1 ? __("1 group found") : __("{0} groups found", [groups.length]);
		const summary = groups.length
			? __("{0} open Phriend reports checked · {1}", [checked, count])
			: __("No duplicates found in {0} open Phriend reports.", [checked]);
		const note = capped ? ` ${__("Only the newest {0} were checked.", [checked])}` : "";
		const kinds = {
			same: ["same", __("Looks the same")],
			contradicting: ["conflict", __("Contradicting")],
		};
		const html = groups
			.map((g, i) => {
				const [cls, label] = kinds[g.kind] || kinds.same;
				const same = g.kind !== "contradicting";
				const actions = same
					? `<button type="button" class="btn small" data-dup-not="${i}">${escape_html(__("Not the same"))}</button>
						<button type="button" class="btn small primary" data-dup-merge="${i}">${escape_html(__("Merge selected"))}</button>`
					: `<button type="button" class="btn small primary" data-dup-review="${i}">${escape_html(__("Send for review"))}</button>`;
				return `<div class="reported dup-group${same ? " pickable" : ""}" data-group="${i}">
					<p class="dup-head"><strong>${escape_html(g.title || "")}</strong><span class="dup-kind ${cls}">${escape_html(label)}</span></p>
					<ul>${(g.issues || []).map((r) => this.report_row(r, same)).join("")}</ul>
					${g.reason ? `<p class="dup-why">${escape_html(g.reason)}</p>` : ""}
					<div class="dup-actions">${actions}</div>
				</div>`;
			})
			.join("");
		const banner = this.dup_banner
			? `<p class="dup-banner${this.dup_banner.ok ? "" : " warn"}">${escape_html(this.dup_banner.text)}${
					this.dup_banner.issue
						? ` <a href="${escape_html(this.phriend.host.issue_url(this.dup_banner.issue))}" target="_blank" rel="noopener">${escape_html(__("Open {0}", [this.dup_banner.issue]))} ↗</a>`
						: ""
			  }</p>`
			: "";
		this.el.duplicates.innerHTML = `${banner}<p class="dup-summary">${escape_html(summary + note)}</p>${html}`;
	}

	// The ticked Issues of a group (the rows, as the server sent them)
	picked(i) {
		const group = this.dup_result.groups[i];
		const box = this.el.duplicates.querySelector(`[data-group="${i}"]`);
		if (!group || !box) return [];
		const names = [...box.querySelectorAll(".dup-pick:checked")].map((el) => el.dataset.pick);
		return group.issues.filter((r) => names.includes(r.name));
	}

	duplicates_input(e) {
		if (!this.in_duplicates) return;
		const t = e.target;
		if (t.classList.contains("dup-pick")) {
			// Merge selected needs two ticks
			const box = t.closest("[data-group]");
			const button = box && box.querySelector("[data-dup-merge]");
			if (button) button.disabled = box.querySelectorAll(".dup-pick:checked").length < 2;
		} else if (this.merge && t.name === `${this.uid}-merge-mode`) {
			this.merge.mode = t.value;
			this.sync_merge();
		} else if (this.merge && t.hasAttribute("data-merge-keep")) {
			this.merge.keep = t.value;
			this.sync_merge();
		} else if (this.merge && t.hasAttribute("data-merge-title")) {
			this.merge.title = t.value;
		}
	}

	// Removes Issues (merged, or decided on) from the groups; a group with fewer than two goes.
	drop_from_groups(names) {
		this.dup_result.groups = this.dup_result.groups
			.map((g) => ({ ...g, issues: g.issues.filter((r) => !names.includes(r.name)) }))
			.filter((g) => g.issues.length >= 2);
	}

	// one call for a group's action; the outcome shows as a line above the groups
	async group_call(method, args, done) {
		const __ = this.__;
		this.el.duplicates.querySelectorAll(".dup-actions button").forEach((b) => (b.disabled = true));
		try {
			const result = await call(method, args, this.phriend.host.csrf_token());
			if (!this.in_duplicates) return;
			this.dup_banner = { ok: true, ...done(result || {}) };
		} catch (e) {
			if (!this.in_duplicates) return;
			this.dup_banner = { ok: false, text: e.kind === "server" && e.message ? e.message : __("That didn't work. Try again.") };
		}
		this.render_duplicates();
	}

	dismiss_group(i) {
		const __ = this.__;
		const names = this.dup_result.groups[i].issues.map((r) => r.name);
		this.group_call("phamos.phriend.duplicates.mark_not_duplicates", { issues: names }, () => {
			this.drop_from_groups(names);
			return { text: __("Got it. These won't be suggested together again.") };
		});
	}

	review_group(i) {
		const __ = this.__;
		const group = this.dup_result.groups[i];
		const names = group.issues.map((r) => r.name);
		this.group_call("phamos.phriend.duplicates.request_review", { issues: names, reason: group.reason || "" }, (r) => {
			this.drop_from_groups(names);
			return {
				text: r.assigned_to
					? __("Sent for review to {0}. A comment is on each Issue.", [r.assigned_to])
					: __("A comment is on each Issue. Set “Assign To” in Phriend Settings to send it to someone."),
			};
		});
	}

	// ---------------------------------------------------------------- merge

	// The merge screen, for the ticked Issues of a group: keep one (the one with a GitLab issue,
	// else the oldest) or merge all into a new one.
	show_merge(i) {
		const issues = this.picked(i);
		if (issues.length < 2) return;
		const by_age = [...issues].sort((a, b) => String(a.creation).localeCompare(String(b.creation)));
		const keep = (issues.find((r) => r.gitlab) || by_age[0]).name;
		this.merge = { group: i, issues, mode: "keep", keep, title: this.dup_result.groups[i].title || "", busy: false };
		this.render_merge();
	}

	render_merge() {
		const __ = this.__;
		const m = this.merge;
		const label = (r) => `${r.name} · ${r.title}${r.gitlab ? ` (${__("has GitLab {0}", [r.gitlab])})` : ""}`;
		this.el.title.textContent = __("Merge {0} issues", [m.issues.length]);
		this.el.announce.textContent = this.el.title.textContent;
		this.el.duplicates.innerHTML = `
			<p class="dup-summary">${escape_html(m.issues.map((r) => r.name).join(" · "))}</p>
			<label class="merge-opt" data-opt="keep">
				<input type="radio" name="${this.uid}-merge-mode" value="keep">
				<span><strong>${escape_html(__("Keep one, merge the others into it"))}</strong>
				<small>${escape_html(__("Comments and screenshots stay on their Issues and are linked."))}</small></span>
			</label>
			<select class="input merge-field" data-merge-keep aria-label="${escape_html(__("Issue to keep"))}">
				${m.issues.map((r) => `<option value="${escape_html(r.name)}">${escape_html(__("Keep: {0}", [label(r)]))}</option>`).join("")}
			</select>
			<label class="merge-opt" data-opt="new">
				<input type="radio" name="${this.uid}-merge-mode" value="new">
				<span><strong>${escape_html(__("Merge all into a new Issue"))}</strong>
				<small>${escape_html(__("The new Issue gets all descriptions and links to the merged ones."))}</small></span>
			</label>
			<input class="input merge-field" data-merge-title maxlength="120" aria-label="${escape_html(__("Title of the new Issue"))}" placeholder="${escape_html(__("Title of the new Issue"))}">
			<p class="merge-result" data-merge-result></p>`;
		this.el.duplicates.querySelector(`[name="${this.uid}-merge-mode"][value="${m.mode}"]`).checked = true;
		this.el.duplicates.querySelector("[data-merge-keep]").value = m.keep;
		this.el.duplicates.querySelector("[data-merge-title]").value = m.title;
		this.el.footer.innerHTML = `
			<button type="button" class="btn" data-merge-back>${escape_html(__("Back"))}</button>
			<span class="grow"></span>
			<span class="hint warn" data-merge-msg></span>
			<button type="button" class="btn primary" data-merge-go>${escape_html(__("Merge"))}</button>`;
		this.sync_merge();
		setTimeout(() => this.el.duplicates.querySelector(`[name="${this.uid}-merge-mode"]:checked`).focus({ preventScroll: true }), 0);
	}

	// what the chosen option will do, in a line, before Merge is pressed
	sync_merge() {
		const __ = this.__;
		const m = this.merge;
		const pane = this.el.duplicates;
		const keep = m.mode === "keep";
		pane.querySelectorAll(".merge-opt").forEach((el) => el.classList.toggle("on", el.dataset.opt === m.mode));
		pane.querySelector("[data-merge-keep]").disabled = !keep;
		pane.querySelector("[data-merge-title]").disabled = keep;
		const closing = keep ? m.issues.filter((r) => r.name !== m.keep) : m.issues;
		const into = keep ? m.keep : __("the new Issue");
		const reporters = [...new Set(closing.map((r) => r.reported_by).filter(Boolean))];
		pane.querySelector("[data-merge-result]").textContent = [
			__("{0} → Merged, “Merged into {1}”.", [closing.map((r) => r.name).join(", "), into]),
			reporters.length ? __("{0}: told where to follow it.", [reporters.join(", ")]) : "",
		]
			.filter(Boolean)
			.join(" ");
	}

	back_to_groups() {
		this.merge = null;
		this.groups_footer();
		this.render_duplicates();
		setTimeout(() => this.el.footer.querySelector("[data-dup-back]").focus({ preventScroll: true }), 0);
	}

	async do_merge() {
		const __ = this.__;
		const m = this.merge;
		if (!m || m.busy) return;
		const msg = this.el.footer.querySelector("[data-merge-msg]");
		const go = this.el.footer.querySelector("[data-merge-go]");
		if (m.mode === "new" && !m.title.trim()) {
			msg.textContent = __("Give the new Issue a title.");
			this.el.duplicates.querySelector("[data-merge-title]").focus();
			return;
		}
		m.busy = true;
		go.disabled = true;
		go.textContent = __("Merging…");
		msg.textContent = "";
		const names = m.issues.map((r) => r.name);
		let result;
		try {
			result = await call(
				"phamos.phriend.duplicates.merge_issues",
				{ issues: names, keep: m.mode === "keep" ? m.keep : null, title: m.mode === "new" ? m.title.trim() : null },
				this.phriend.host.csrf_token()
			);
		} catch (e) {
			if (this.merge !== m) return;
			m.busy = false;
			go.disabled = false;
			go.textContent = __("Merge");
			msg.textContent = e.kind === "server" && e.message ? e.message : __("That didn't work. Try again.");
			return;
		}
		if (this.merge !== m) return;
		// the merged ones leave the groups; the one kept stays open
		this.drop_from_groups(names);
		this.dup_banner = {
			ok: true,
			text: __("Merged into {0}: {1}.", [result.name, (result.merged || []).join(", ")]),
			issue: result.name,
		};
		this.back_to_groups();
	}

	hide_duplicates() {
		this.in_duplicates = false;
		this.merge = null;
		this.el.dots.hidden = false;
		this.restore_footer();
		this.show(STEP.kind);
	}

	// ------------------------------------------------------------- shortcut

	edit_shortcut() {
		const __ = this.__;
		const fallback = format(this.phriend.host.default_shortcut);
		this.phriend.recording = true;
		this.el.footer.innerHTML = `
			<span class="confirm grow" data-sc-msg aria-live="polite">${escape_html(__("Press the new keys…"))}</span>
			<button type="button" class="btn" data-sc-off>${escape_html(__("Turn off"))}</button>
			${fallback ? `<button type="button" class="btn" data-sc-default>${escape_html(__("Use the default ({0})", [fallback]))}</button>` : ""}
			<button type="button" class="btn ghost" data-sc-cancel>${escape_html(__("Cancel"))}</button>`;
		setTimeout(() => this.el.footer.querySelector("[data-sc-cancel]").focus(), 0);
	}

	record_shortcut(e) {
		if (e.key === "Escape") {
			e.preventDefault();
			e.stopPropagation();
			return this.stop_editing_shortcut();
		}
		// Tab, Enter and Space reach the buttons ("Turn off", "Use the default", "Cancel"), so
		// the editor works from the keyboard; none of them can be a shortcut anyway
		const plain = !e.ctrlKey && !e.metaKey && !e.altKey;
		if (e.key === "Tab") return this.trap_focus(e);
		if (plain && (e.key === "Enter" || e.key === " ")) return;
		e.preventDefault();
		e.stopPropagation();
		if (this.saving_shortcut || ["Shift", "Control", "Alt", "Meta"].includes(e.key)) return;
		const text = from_event(e);
		if (!text) return;
		const why = problem(text);
		if (why) return this.shortcut_message(this.shortcut_problem(why, text));
		this.save_shortcut(text);
	}

	// The reasons problem() in shortcut.js gives, in words; the server says the same.
	shortcut_problem(why, text) {
		const __ = this.__;
		const keys = format(text) || text;
		return {
			modifier: __("Use Cmd/Ctrl together with a letter, a digit or F1 to F12."),
			alt: __("Alt/Option is not possible: it types characters such as @ or € on many keyboards."),
			reserved: __("{0} belongs to the browser or the system (copy, paste, undo, tabs…).", [keys]),
		}[why];
	}

	async save_shortcut(value) {
		const __ = this.__;
		if (this.saving_shortcut) return; // one save at a time: a second key press waits
		this.saving_shortcut = true;
		this.shortcut_message(__("Saving…"));
		try {
			const now = await call("phamos.phriend.api.set_my_shortcut", { shortcut: value }, this.phriend.host.csrf_token());
			this.phriend.set_shortcut(now || "");
			this.stop_editing_shortcut();
		} catch (error) {
			this.shortcut_message(error.message || __("That didn't work. Try again."));
		} finally {
			this.saving_shortcut = false;
		}
	}

	shortcut_message(text) {
		const el = this.el.footer.querySelector("[data-sc-msg]");
		if (el) el.textContent = text;
	}

	stop_editing_shortcut() {
		this.phriend.recording = false;
		this.restore_footer();
	}

	ask_discard() {
		const __ = this.__;
		this.el.footer.innerHTML = `
			<span class="confirm grow">${escape_html(__("Discard this report? What you wrote and drew is lost."))}</span>
			<button type="button" class="btn" data-keep>${escape_html(__("Keep editing"))}</button>
			<button type="button" class="btn danger" data-discard>${escape_html(__("Discard"))}</button>`;
		setTimeout(() => this.el.footer.querySelector("[data-keep]").focus(), 0);
	}

	restore_footer() {
		this.el.footer.innerHTML = this.footer_html;
		this.el.back = this.layer.querySelector("[data-back]");
		this.el.hint = this.layer.querySelector("[data-hint]");
		this.el.next = this.layer.querySelector("[data-next]");
		this.el.skip = this.layer.querySelector("[data-skip]");
		this.el.shortcut = this.layer.querySelector("[data-shortcut]");
		this.update_footer();
		this.el.next.focus();
	}
}

// A small picture of a canvas, for the row of images (a data URL)
function thumbnail(canvas) {
	const height = 96;
	const scale = Math.min(1, height / (canvas.height || 1));
	const small = document.createElement("canvas");
	small.width = Math.max(1, Math.round(canvas.width * scale));
	small.height = Math.max(1, Math.round(canvas.height * scale));
	small.getContext("2d").drawImage(canvas, 0, 0, small.width, small.height);
	return small.toDataURL("image/jpeg", 0.8);
}

// ---- the bar of a report minimized in another ERP tab (outside Chrome; index.js shows it).
// Its screenshots are taken and drawn on here, then sent to the report's tab.

let remote = null; // { bar, report, title, busy }

// state: { report, count, title } from "report-min"; null (with report) from "report-end"
export async function remote_bar(phriend, state, ended_report = null) {
	if (!state) {
		if (remote && (!ended_report || remote.report === ended_report)) {
			remote.bar.close();
			remote = null;
		}
		return;
	}
	if (phriend.open && !remote) return; // a report of this tab's own is open
	if (remote && remote.report !== state.report) {
		remote.bar.close();
		remote = null;
	}
	if (!remote) {
		const r = { report: state.report, title: state.title, busy: false, bar: null };
		remote = r;
		r.bar = await open_float({
			__: phriend.__,
			theme_from: phriend.ball.host,
			in_page: phriend.ball.shadow,
			max: MAX_IMAGES,
			on_capture: () => remote_capture(phriend, r),
			on_images: (files) => remote_images(phriend, r, files),
			on_open: () => {
				phriend.tabs.post({ type: "report-open", report: r.report });
				phriend.ball.say(escape_html(phriend.__("Your report is open in the tab \"{0}\".", [r.title])), 6000);
				if (remote === r) remote = null;
			},
			on_discard: () => {
				phriend.tabs.post({ type: "report-discard", report: r.report });
				if (remote === r) remote = null;
			},
		});
		if (remote !== r) return r.bar && r.bar.close(); // ended meanwhile
	}
	remote.title = state.title;
	remote.count = state.count;
	if (!remote.busy) remote.bar.update({ count: state.count });
}

async function remote_capture(phriend, r) {
	if (r.busy || r.count >= MAX_IMAGES) return;
	const __ = phriend.__;
	r.busy = true;
	r.bar.update({ count: r.count, busy: true, hint: __("Taking the screenshot…") });
	try {
		const page = phriend.host.page_context() || {};
		const key = page.ref_doctype || String(page.route || "").split("/")[0] || "page";
		const screen = await data_url_canvas(await capture_page(key, phriend.visible_layers()));
		const canvas = await r.bar.crop(screen);
		if (!canvas) return;
		const box = document.createElement("div");
		box.className = "shot";
		const annotator = new Annotator(box, canvas, __);
		const result = await r.bar.edit(box, annotator);
		box.remove();
		if (result !== "done" || remote !== r) return;
		const url = to_data_url(canvas);
		if (!url) throw new Error("The screenshot is too large");
		phriend.tabs.post({ type: "report-add", report: r.report, url, shapes: annotator.shapes.map((shape) => ({ ...shape })) });
		r.hint = __("Added. Next tab, or Open to send.");
	} catch (e) {
		console.warn("Phriend could not capture this tab", e);
		r.hint = __("Could not capture: {0}", [(e && e.message) || String(e)]);
		r.warn = true;
	} finally {
		r.busy = false;
		if (remote === r) r.bar.update({ count: r.count, hint: r.hint || "", warn: r.warn || false });
		r.hint = "";
		r.warn = false;
	}
}

async function remote_images(phriend, r, files) {
	for (const file of files.filter((f) => f && String(f.type).startsWith("image/"))) {
		try {
			const url = to_data_url(await image_canvas(file));
			if (url) phriend.tabs.post({ type: "report-add", report: r.report, url, shapes: [] });
		} catch (e) {
			console.warn("Phriend could not read an image", e);
		}
	}
}

// A data URL (another tab's screenshot) as a canvas, at most MAX_IMAGE_SIDE pixels on its longest side
function data_url_canvas(url) {
	return new Promise((resolve, reject) => {
		const img = new Image();
		img.onload = () => {
			const w = img.naturalWidth;
			const h = img.naturalHeight;
			if (!w || !h) return reject(new Error("The screenshot is empty"));
			const scale = Math.min(1, MAX_IMAGE_SIDE / Math.max(w, h));
			const canvas = document.createElement("canvas");
			canvas.width = Math.round(w * scale);
			canvas.height = Math.round(h * scale);
			canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
			resolve(canvas);
		};
		img.onerror = () => reject(new Error("The screenshot could not be read"));
		img.src = url;
	});
}

// An image file as a canvas, at most MAX_IMAGE_SIDE pixels on its longest side
function image_canvas(file) {
	return new Promise((resolve, reject) => {
		const url = URL.createObjectURL(file);
		const img = new Image();
		img.onload = () => {
			URL.revokeObjectURL(url);
			const w = img.naturalWidth;
			const h = img.naturalHeight;
			if (!w || !h) return reject(new Error("The image is empty"));
			const scale = Math.min(1, MAX_IMAGE_SIDE / Math.max(w, h));
			const canvas = document.createElement("canvas");
			canvas.width = Math.round(w * scale);
			canvas.height = Math.round(h * scale);
			const ctx = canvas.getContext("2d");
			// a transparent PNG gets white behind it, as JPEG has no transparency
			ctx.fillStyle = "#ffffff";
			ctx.fillRect(0, 0, canvas.width, canvas.height);
			ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
			resolve(canvas);
		};
		img.onerror = () => {
			URL.revokeObjectURL(url);
			reject(new Error("Not an image the browser can read"));
		};
		img.src = url;
	});
}

function type_label(value) {
	const type = [...TYPES, TEST_TYPE].find(([v]) => v === value);
	return type ? type[1] : value;
}

function result_label(value) {
	const result = TEST_RESULTS.find(([v]) => v === value);
	return result ? result[1] : value;
}

function version_of(versions) {
	if (!versions) return "";
	if (versions.phamos) return `phamos ${versions.phamos}`;
	return versions.frappe ? `Frappe ${versions.frappe}` : "";
}


// for checking a capture from the browser console: (await phriend_flow.capture("page")).canvas
export { capture } from "./capture";
