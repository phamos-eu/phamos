// The floating bar: a minimized report stays at hand while the user goes to other ERP tabs for
// its screenshots (#2328). In Chrome and Edge it is a small window above every tab (Document
// Picture-in-Picture); in other browsers it sits inside the page, in every ERP tab (flow.js
// passes the report's images between the tabs).
// "Capture" takes the ERP tab in front with no permission (it draws itself, tab_bridge.js); then
// the bar shows the picture big to let the user cut out the part that matters, and draw on it
// with the same tools as the dialog (an Annotator, lent to the bar while editing). Sending stays
// in the report dialog, which "Open" brings back.

import { FLOW_CSS } from "./flow_css";
import { IS_MAC } from "./shortcut";
import { escape_html } from "./util";

// Chrome keeps a floating window at least about this big; it asks for no more
const SIZE = { width: 380, height: 64 };
// the bar while choosing the part to keep: this share of the screen, at most
const CROP_SHARE = 0.7;
// a selection smaller than this (picture pixels) is a click, not a selection
const MIN_SELECTION = 8;

// Whether this browser can open the floating bar as its own window (Chrome, Edge); elsewhere it
// sits inside the page. localStorage "phriend:in-page" = 1 tries the in-page bar in Chrome too.
export function can_float(win = globalThis) {
	if (in_page_forced(win)) return false;
	return Boolean(win && win.documentPictureInPicture && typeof win.documentPictureInPicture.requestWindow === "function");
}

function in_page_forced(win) {
	try {
		return Boolean(win && win.localStorage && win.localStorage.getItem("phriend:in-page"));
	} catch (e) {
		return false; // storage blocked
	}
}

// What the bar says about the images so far
export function count_label(count, max, __) {
	if (!count) return __("No images yet");
	if (count >= max) return __("{0} images (the most)", [count]);
	return count === 1 ? __("1 image") : __("{0} images", [count]);
}

// The part of the picture between two points dragged on its shown copy: picture pixels, kept
// inside the picture. scale: picture pixels per shown pixel. Null when it is too small.
export function crop_rect(a, b, scale, width, height) {
	const clamp = (v, max) => Math.max(0, Math.min(max, v));
	const x1 = clamp(Math.min(a.x, b.x) * scale, width);
	const y1 = clamp(Math.min(a.y, b.y) * scale, height);
	const x2 = clamp(Math.max(a.x, b.x) * scale, width);
	const y2 = clamp(Math.max(a.y, b.y) * scale, height);
	const w = Math.round(x2 - x1);
	const h = Math.round(y2 - y1);
	if (w < MIN_SELECTION || h < MIN_SELECTION) return null;
	return { x: Math.round(x1), y: Math.round(y1), w, h };
}

// The size the bar takes to show a picture for cropping: the picture's shape, within the screen
export function crop_window_size(width, height, screen_w, screen_h) {
	const max_w = Math.round(screen_w * CROP_SHARE);
	const max_h = Math.round(screen_h * CROP_SHARE);
	const chrome = 64; // the row of buttons and the window's title bar
	const scale = Math.min(1, max_w / width, (max_h - chrome) / height);
	return { width: Math.max(SIZE.width, Math.round(width * scale)), height: Math.round(height * scale) + chrome };
}

// Everything under .fbar, so inside Phriend's Shadow DOM the dialog and the ball keep their looks
const CSS = `
html, body { height: 100%; margin: 0; }
.fbar, .fbar * { box-sizing: border-box; }
.fbar { height: 100%; font: 13px/1.3 var(--ph-font); background: var(--ph-bg); color: var(--ph-text); overflow: hidden; color-scheme: light dark; }
.fbar.inpage { position: fixed; left: 50%; bottom: 16px; transform: translateX(-50%); z-index: 2147483001;
	width: ${SIZE.width}px; height: ${SIZE.height}px; max-width: calc(100vw - 24px); max-height: calc(100vh - 24px);
	border: 1px solid var(--ph-border-strong); border-radius: 12px; box-shadow: var(--ph-shadow, 0 12px 40px rgba(0, 0, 0, 0.25)); }
.fbar .row { display: flex; align-items: center; gap: 6px; padding: 8px 10px; }
.fbar .row[data-bar] { min-height: 100%; }
.fbar .grow { flex: 1; min-width: 0; }
.fbar .info { display: flex; flex-direction: column; min-width: 0; }
.fbar .count { font-weight: 600; white-space: nowrap; }
.fbar .hint { color: var(--ph-muted); font-size: 11px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.fbar .hint.warn { color: var(--ph-danger); }
.fbar .row button { display: inline-flex; align-items: center; gap: 5px; height: 30px; padding: 0 10px; border-radius: 8px;
	border: 1px solid var(--ph-border-strong); background: var(--ph-bg); color: var(--ph-text); font: inherit; cursor: pointer; white-space: nowrap; }
.fbar .row button:hover { background: var(--ph-surface); }
.fbar .row button:disabled { opacity: 0.5; cursor: default; }
.fbar .row button.primary { background: var(--ph-accent); color: var(--ph-on-accent); border-color: var(--ph-accent); }
.fbar .row button.danger { background: var(--ph-danger); color: var(--ph-on-danger); border-color: var(--ph-danger); }
.fbar .row button.icon { width: 30px; padding: 0; justify-content: center; }
.fbar button:focus-visible { outline: 2px solid var(--ph-focus); outline-offset: 2px; }
.fbar .crop { display: flex; flex-direction: column; height: 100%; }
.fbar .stage { position: relative; flex: 1; min-height: 0; display: flex; align-items: center; justify-content: center; background: #000; overflow: hidden; }
.fbar .stage canvas { display: block; max-width: 100%; max-height: 100%; cursor: crosshair; touch-action: none; user-select: none; }
.fbar .sel { position: absolute; border: 2px solid #fff; outline: 1px solid #000; box-shadow: 0 0 0 9999px rgba(0, 0, 0, 0.55); pointer-events: none; }
.fbar .edit { display: flex; flex-direction: column; height: 100%; }
.fbar .edit-stage { flex: 1; min-height: 0; padding: 10px 10px 0; }
.fbar .edit-stage > .shot, .fbar .edit-stage .annotator { height: 100%; }
.fbar .edit-stage .canvas-wrap { height: 100%; }
.fbar [hidden] { display: none !important; }
`;

const ICON_CAMERA = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 8 h3 l2-3 h6 l2 3 h3 v11 H4 z"/><circle cx="12" cy="13" r="3.5"/></svg>';
const ICON_CLOSE = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6 L18 18 M18 6 L6 18"/></svg>';

// Where the bar lives: its own window (Chrome, Edge) or Phriend's Shadow DOM in this page.
// { doc, root, resize(w, h), max_size(), close(), on_gone(cb) }
async function window_mount(__, theme_from) {
	let win;
	try {
		// preferInitialWindowPlacement: this size, not the size the last floating window had
		win = await window.documentPictureInPicture.requestWindow({ ...SIZE, preferInitialWindowPlacement: true });
	} catch (e) {
		console.warn("Phriend could not open the floating bar", e);
		return null;
	}
	const doc = win.document;
	doc.title = __("Phriend report");
	const style = doc.createElement("style");
	// the dialog's styles too, for the drawing tools; the bar's own come last
	style.textContent = theme_vars(theme_from) + FLOW_CSS + CSS;
	doc.head.appendChild(style);
	const root = doc.createElement("div");
	root.className = "fbar";
	doc.body.appendChild(root);
	return {
		doc,
		root,
		// Chrome lets a floating window resize itself after a click in it; when it refuses, the
		// user can still make it bigger by hand
		resize(width, height) {
			try {
				win.resizeTo(width, height);
			} catch (e) {
				// refused: keep the size
			}
		},
		max_size: () => ({ width: (win.screen || window.screen).availWidth, height: (win.screen || window.screen).availHeight }),
		close: () => win.close(),
		// the window's own close button, or the tab went away
		on_gone: (cb) => win.addEventListener("pagehide", cb),
	};
}

function page_mount(shadow) {
	if (!shadow.querySelector("style[data-flow]")) {
		const flow_style = document.createElement("style");
		flow_style.setAttribute("data-flow", "");
		flow_style.textContent = FLOW_CSS;
		shadow.appendChild(flow_style);
	}
	if (!shadow.querySelector("style[data-fbar]")) {
		const style = document.createElement("style");
		style.setAttribute("data-fbar", "");
		style.textContent = CSS;
		shadow.appendChild(style);
	}
	const root = document.createElement("div");
	root.className = "fbar inpage";
	shadow.appendChild(root);
	return {
		doc: document,
		root,
		resize(width, height) {
			root.style.width = `${width}px`;
			root.style.height = `${height}px`;
		},
		max_size: () => ({ width: window.innerWidth, height: window.innerHeight }),
		close: () => root.remove(),
		on_gone: () => {},
	};
}

// Opens the bar. Returns null when the browser refused (no click).
//   theme_from: an element whose computed --ph-* colours the bar takes (Phriend's host)
//   in_page: Phriend's Shadow DOM, to put the bar in this page instead of its own window
//   on_capture(): "Capture" was clicked: take the tab, then bar.crop() and bar.edit() it
//   on_images(files): screenshots pasted (Ctrl+V) or dropped on the bar
//   on_open(): "Open", or the bar's window was closed: back to the dialog
//   on_discard(): the user confirmed throwing the report away
export async function open_float({ __, theme_from, in_page = null, max, on_capture, on_images, on_open, on_discard }) {
	const mount = in_page ? page_mount(in_page) : await window_mount(__, theme_from);
	if (!mount) return null;
	const { doc, root } = mount;

	root.innerHTML = `
		<div class="row" data-bar>
			<div class="info grow">
				<span class="count" data-count></span>
				<span class="hint" data-hint aria-live="polite"></span>
			</div>
			<span data-normal>
				<button type="button" data-capture title="${escape_html(__("A screenshot of the tab in front; then choose the part to keep"))}">${ICON_CAMERA}${escape_html(__("Capture"))}</button>
				<button type="button" class="primary" data-open title="${escape_html(__("Back to the report, to draw and send"))}">${escape_html(__("Open"))}</button>
				<button type="button" class="icon" data-close aria-label="${escape_html(__("Discard"))}" title="${escape_html(__("Discard"))}">${ICON_CLOSE}</button>
			</span>
			<span data-confirm hidden>
				<button type="button" data-keep>${escape_html(__("Keep"))}</button>
				<button type="button" class="danger" data-discard>${escape_html(__("Discard"))}</button>
			</span>
		</div>
		<div class="edit" data-edit hidden>
			<div class="edit-stage" data-edit-stage></div>
			<div class="row">
				<span class="hint grow">${escape_html(__("Draw on it, or black out private data."))}</span>
				<button type="button" data-edit-remove>${escape_html(__("Remove"))}</button>
				<button type="button" class="primary" data-edit-done>${escape_html(__("Done"))}</button>
			</div>
		</div>
		<div class="crop" data-crop hidden>
			<div class="stage" data-stage><div class="sel" data-sel hidden></div></div>
			<div class="row">
				<span class="hint grow">${escape_html(__("Drag over the part to keep."))}</span>
				<button type="button" data-crop-cancel>${escape_html(__("Cancel"))}</button>
				<button type="button" data-crop-all>${escape_html(__("Whole page"))}</button>
				<button type="button" class="primary" data-crop-use disabled>${escape_html(__("Use selection"))}</button>
			</div>
		</div>`;
	const $ = (selector) => root.querySelector(selector);
	const el = {
		bar: $("[data-bar]"),
		count: $("[data-count]"),
		hint: $("[data-hint]"),
		capture: $("[data-capture]"),
		normal: $("[data-normal]"),
		confirm: $("[data-confirm]"),
		crop: $("[data-crop]"),
		stage: $("[data-stage]"),
		sel: $("[data-sel]"),
		use: $("[data-crop-use]"),
		edit: $("[data-edit]"),
		edit_stage: $("[data-edit-stage]"),
	};
	const default_hint = () => __("Go to any ERP tab and Capture.");

	let closed = false;
	let leaving = false; // closed by us (Open, Discard, the report sent): no on_open
	let crop_done = null; // resolves the crop() in progress
	let picture = null; // the picture being cropped
	let shown = null; // its copy on screen
	let selection = null; // the part to keep, in picture pixels
	let edit_done = null; // resolves the edit() in progress
	let editing = null; // { box, annotator } of the image being drawn on

	const bar = {
		in_page: Boolean(in_page),
		update({ count, busy = false, hint = "", warn = false }) {
			if (closed) return;
			el.count.textContent = count_label(count, max, __);
			el.capture.disabled = busy || count >= max;
			el.hint.textContent = hint || default_hint();
			el.hint.title = el.hint.textContent; // the whole text, when it is cut short
			el.hint.classList.toggle("warn", warn);
		},
		// Shows the picture to cut out the part to keep. Resolves to a canvas (that part, or the
		// whole picture) or null (Cancel).
		crop(canvas) {
			if (closed) return Promise.resolve(null);
			return new Promise((resolve) => {
				crop_done = resolve;
				show_crop(canvas);
			});
		},
		// Shows an image's drawing box (its Annotator) to draw on, until Done or Remove. The box is
		// the caller's: it is lent here and must be put back. Resolves to "done" or "remove".
		edit(box, annotator) {
			if (closed) return Promise.resolve("done");
			return new Promise((resolve) => {
				edit_done = resolve;
				editing = { box, annotator };
				box.hidden = false;
				el.edit_stage.appendChild(box);
				el.bar.hidden = true;
				el.crop.hidden = true;
				el.edit.hidden = false;
				$("[data-edit-done]").focus();
			});
		},
		close() {
			if (closed) return;
			leaving = true;
			if (crop_done) finish_crop(null);
			if (edit_done) finish_edit("done");
			closed = true;
			mount.close();
		},
	};

	// ---- crop: the bar grows to the picture's shape, the user drags a rectangle on it
	const show_crop = (canvas) => {
		picture = canvas;
		selection = null;
		el.use.disabled = true;
		el.sel.hidden = true;
		shown = doc.createElement("canvas");
		shown.width = canvas.width;
		shown.height = canvas.height;
		shown.getContext("2d").drawImage(canvas, 0, 0);
		bind_drag(shown);
		el.stage.prepend(shown);
		el.bar.hidden = true;
		el.crop.hidden = false;
		const room = mount.max_size();
		const size = crop_window_size(canvas.width, canvas.height, room.width, room.height);
		mount.resize(size.width, size.height);
		el.use.focus();
	};
	const finish_crop = (result) => {
		const done = crop_done;
		crop_done = null;
		if (shown) shown.remove();
		picture = null;
		shown = null;
		selection = null;
		el.crop.hidden = true;
		el.bar.hidden = false;
		// kept: drawing comes next, in the same big window
		if (!closed && !result) mount.resize(SIZE.width, SIZE.height);
		if (done) done(result);
	};
	const finish_edit = (result) => {
		const done = edit_done;
		edit_done = null;
		if (editing) {
			editing.annotator.commit_text();
			editing.annotator.clear_selection();
		}
		editing = null;
		el.edit.hidden = true;
		el.bar.hidden = false;
		if (!closed) mount.resize(SIZE.width, SIZE.height);
		if (done) done(result);
	};
	// the dialog's drawing keys: A P B T X for the tools, Ctrl+Z, Delete, the arrows
	const edit_key = (e) => {
		const a = editing.annotator;
		if (a.editing) return false; // typing a text label
		const mod = IS_MAC ? e.metaKey : e.ctrlKey;
		if (mod && !e.altKey && !e.shiftKey && String(e.key).toLowerCase() === "z") {
			a.undo();
			return true;
		}
		if (e.ctrlKey || e.metaKey || e.altKey) return false;
		if (e.key === "Delete" || e.key === "Backspace") return a.delete_selected();
		if (String(e.key).startsWith("Arrow")) return a.nudge(e.key, e.shiftKey);
		return a.select_tool_by_key(String(e.key).toLowerCase());
	};
	const cut = () => {
		if (!selection) return picture;
		// made in the page, not in the floating window: when that window closes the browser frees
		// its canvases, and the image would draw blank on the first stroke in the dialog
		const out = document.createElement("canvas");
		out.width = selection.w;
		out.height = selection.h;
		out.getContext("2d").drawImage(picture, selection.x, selection.y, selection.w, selection.h, 0, 0, selection.w, selection.h);
		return out;
	};
	const bind_drag = (canvas) => {
		let from = null;
		const point = (e) => {
			const r = canvas.getBoundingClientRect();
			return { x: e.clientX - r.left, y: e.clientY - r.top };
		};
		const draw = (a, b) => {
			const r = canvas.getBoundingClientRect();
			const stage = el.stage.getBoundingClientRect();
			const scale = picture.width / r.width;
			selection = crop_rect(a, b, scale, picture.width, picture.height);
			el.use.disabled = !selection;
			el.sel.hidden = !selection;
			if (!selection) return;
			Object.assign(el.sel.style, {
				left: `${r.left - stage.left + selection.x / scale}px`,
				top: `${r.top - stage.top + selection.y / scale}px`,
				width: `${selection.w / scale}px`,
				height: `${selection.h / scale}px`,
			});
		};
		canvas.addEventListener("pointerdown", (e) => {
			from = point(e);
			canvas.setPointerCapture(e.pointerId);
			draw(from, from);
		});
		canvas.addEventListener("pointermove", (e) => from && draw(from, point(e)));
		canvas.addEventListener("pointerup", (e) => {
			if (!from) return;
			draw(from, point(e));
			from = null;
		});
	};

	const confirming = (on) => {
		el.normal.hidden = on;
		el.confirm.hidden = !on;
		el.hint.textContent = on ? __("Discard this report? What you wrote and drew is lost.") : default_hint();
		el.hint.classList.toggle("warn", on);
		(on ? $("[data-keep]") : el.capture).focus();
	};
	root.addEventListener("click", (e) => {
		const t = e.target.closest("button");
		if (!t) return;
		if (t.hasAttribute("data-capture")) on_capture();
		else if (t.hasAttribute("data-crop-use")) finish_crop(cut());
		else if (t.hasAttribute("data-crop-all")) finish_crop(picture);
		else if (t.hasAttribute("data-crop-cancel")) finish_crop(null);
		else if (t.hasAttribute("data-edit-done")) finish_edit("done");
		else if (t.hasAttribute("data-edit-remove")) finish_edit("remove");
		else if (t.hasAttribute("data-open")) {
			bar.close();
			on_open();
		} else if (t.hasAttribute("data-close")) confirming(true);
		else if (t.hasAttribute("data-keep")) confirming(false);
		else if (t.hasAttribute("data-discard")) {
			bar.close();
			on_discard();
		}
	});
	root.addEventListener("keydown", (e) => {
		if (crop_done) {
			if (e.key === "Escape") finish_crop(null);
			else if (e.key === "Enter" && selection) finish_crop(cut());
		} else if (edit_done) {
			if (edit_key(e)) e.preventDefault();
		} else if (e.key === "Escape" && !el.confirm.hidden) confirming(false);
	});
	// a screenshot taken with the system's key still pastes, and a file still drops
	(in_page ? root : doc).addEventListener("paste", (e) => {
		const files = [...((e.clipboardData && e.clipboardData.items) || [])]
			.filter((item) => item.kind === "file" && item.type.startsWith("image/"))
			.map((item) => item.getAsFile())
			.filter(Boolean);
		if (!files.length || crop_done || edit_done) return;
		e.preventDefault();
		on_images(files);
	});
	root.addEventListener("dragover", (e) => {
		if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) e.preventDefault();
	});
	root.addEventListener("drop", (e) => {
		e.preventDefault();
		const files = [...((e.dataTransfer && e.dataTransfer.files) || [])];
		if (files.length && !crop_done && !edit_done) on_images(files);
	});
	// the window's own close button, or the tab went away: nothing is lost, the dialog comes back
	mount.on_gone(() => {
		closed = true;
		if (crop_done) finish_crop(null);
		if (edit_done) finish_edit("done");
		if (!leaving) on_open();
	});
	return bar;
}

// The --ph-* colours and font as Phriend's host has them now (light or dark), all of them: the
// drawing tools use more than the bar
function theme_vars(element) {
	const computed = element ? getComputedStyle(element) : null;
	const lines = [];
	for (const name of computed || []) {
		if (name.startsWith("--ph-")) lines.push(`${name}: ${computed.getPropertyValue(name).trim()};`);
	}
	return `:root { --ph-font: system-ui, sans-serif; --ph-bg: #fff; --ph-surface: #f7f7f8; --ph-text: #171717; --ph-muted: #6b6b6b;
	--ph-border: #e5e5e5; --ph-border-strong: #d4d4d4; --ph-accent: #171717; --ph-on-accent: #fff; --ph-danger: #c62828;
	--ph-on-danger: #fff; --ph-focus: #2f6fdb; --ph-chip: #eef3fd; --ph-chip-text: #1d4ea3; --ph-chip-border: #a9c2f0;
	--ph-red: #e5222b; ${lines.join(" ")} }\n`;
}
