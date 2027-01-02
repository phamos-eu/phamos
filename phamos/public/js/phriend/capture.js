// Takes the screenshot, with one of two engines; the other one runs when the first fails.
//   Cockpits: html-to-image first (0.2–0.5 s). html2canvas misplaces their text, and can't draw
//   the "…" of a shortened one (#2621).
//   Desk, website: html2canvas first (0.2–0.5 s). html-to-image takes 1–2 s there.
// Both re-draw the page in JavaScript, so Phriend leaves out what can't be seen.
// Loaded on demand with the report flow.

import html2canvas from "html2canvas";
import { toCanvas as html_to_canvas } from "html-to-image";
import { page_font_css } from "./page_fonts";
import { host_theme, page_background, sleep, storage_get, storage_set, with_timeout } from "./util";

const FIRST_ENGINE_TIMEOUT_MS = 3000; // then the other one
const FONTS_TIMEOUT_MS = 1000; // then the system's font
const CAPTURE_TIMEOUT_MS = 8000; // both engines together; then the flow goes on without one
// Remembers per page type that the first engine failed there, so the slow failure happens once.
// Only real errors count, not a slow run, and the memo expires: the page or the browser may
// have changed since. v6: the engine is part of the key, as Desk and the cockpits differ (#2621).
const ENGINE_KEY_PREFIX = "phriend:engine:v6:";
const ENGINE_MEMO_DAYS = 7;
const DEBUG_KEY = "phriend:debug"; // localStorage.setItem("phriend:debug", 1) for html2canvas logs
const KEEP_TAGS = new Set(["HEAD", "LINK", "STYLE", "META", "TITLE", "BASE"]);
const BLANK_GIF = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";

// The report dialogs that belong in the screenshot being taken: those under the new report (#2617)
let reports = [];

// Phriend itself, toasts and screen-reader-only text never belong in the screenshot.
function is_excluded(el) {
	if (el.id === "phriend-root") return !reports.length;
	const root = el.getRootNode();
	if (root.host && root.host.id === "phriend-root") {
		// its styles come along with each element; loose in the copy they would change the page's
		if (el.tagName === "STYLE" || el.classList.contains("ball")) return true;
		if (el.parentNode.classList && el.parentNode.classList.contains("layer")) return !reports.includes(el);
	}
	return (
		el.id === "alert-container" ||
		// the cockpits keep the chat's frame ready, hidden; its content would show up in the copy
		(el.tagName === "IFRAME" && getComputedStyle(el).visibility === "hidden") ||
		(el.classList && ["phriend-ignore", "sr-only", "visually-hidden"].some((c) => el.classList.contains(c))) ||
		(el.getAttribute && el.getAttribute("role") === "status" && el.hasAttribute("aria-live"))
	);
}

// Hidden pages (Frappe keeps every page you visited in the DOM), the icon sprite, and anything
// outside the window: copying those was ~90% of the capture time.
//
// What lies above or left of the window has to stay: both engines remove what they skip from
// their copy of the page, and the content below would move up into its place (#2621).
function is_off_screen(el) {
	if (!el.getBoundingClientRect || el === document.body || el === document.documentElement) return false;
	if (KEEP_TAGS.has(el.tagName) || el.parentNode === document.head) return false; // the page's CSS
	const r = el.getBoundingClientRect();
	if (r.width === 0 && r.height === 0) {
		return el.tagName.toLowerCase() === "svg" || getComputedStyle(el).display === "none";
	}
	const after = r.top > window.innerHeight || r.left > window.innerWidth;
	return after && !el.querySelector(".modal.show, .modal-backdrop, dialog[open]"); // may hold an open dialog
}

function skip(el) {
	return is_excluded(el) || is_off_screen(el);
}

function background() {
	const of = (el) => getComputedStyle(el).backgroundColor;
	return page_background([of(document.body), of(document.documentElement)], host_theme());
}

function render_html2canvas() {
	return html2canvas(document.body, {
		logging: !!storage_get(DEBUG_KEY),
		x: window.scrollX,
		y: window.scrollY,
		width: window.innerWidth,
		height: window.innerHeight,
		windowWidth: window.innerWidth,
		windowHeight: window.innerHeight,
		scale: 1, // 2x is ~4x the work and freezes heavy pages
		useCORS: true,
		imageTimeout: 1500, // don't hang on a slow avatar
		backgroundColor: background(),
		ignoreElements: skip,
		onclone: place_top_layer(),
	});
}

// What the browser keeps on top (an open <dialog>, an element in full screen) is so only on the
// real page. The copy gets it at the place it has there, a dialog with its dimmed background (#2617).
const FULL = "data-phriend-full";

function place_top_layer() {
	const full = document.fullscreenElement;
	if (full) full.setAttribute(FULL, ""); // found again in the copy; taken away in capture
	const places = [...document.querySelectorAll("dialog[open]")].map((dialog) =>
		dialog.matches(":modal") ? { r: dialog.getBoundingClientRect(), dim: getComputedStyle(dialog, "::backdrop").backgroundColor } : null
	);
	return (copy) => {
		// Behind an open dialog Desk stops the page from scrolling with "overflow: hidden" on the
		// body. The browser applies that to the window; html2canvas cut the picture off where the
		// body ends, and a scrolled page came out blank (#2621).
		copy.body.style.setProperty("overflow", "visible", "important");
		// html2canvas draws a wide, soft shadow as a grey band inside the report dialog
		copy.querySelectorAll(".overlay > .panel[role=dialog]").forEach((panel) => (panel.style.boxShadow = "none"));
		const box = full && copy.querySelector(`[${FULL}]`);
		if (box) {
			if (getComputedStyle(full).backgroundColor === "rgba(0, 0, 0, 0)") box.style.background = "#000";
			Object.assign(box.style, {
				position: "fixed", inset: "0", width: "100%", height: "100%", margin: "0", zIndex: "2147483644",
			});
		}
		copy.querySelectorAll("dialog[open]").forEach((dialog, i) => {
			const place = places[i];
			if (!place) return;
			Object.assign(dialog.style, {
				position: "fixed", inset: "auto", margin: "0", zIndex: "2147483646", maxWidth: "none", maxHeight: "none",
				left: `${place.r.left}px`, top: `${place.r.top}px`, width: `${place.r.width}px`, height: `${place.r.height}px`,
			});
			const shade = copy.createElement("div");
			shade.style.cssText = `position:fixed;inset:0;z-index:2147483645;background:${place.dim}`;
			dialog.before(shade);
		});
	};
}

// html-to-image copies the page without scroll positions: the copy shows every container
// scrolled to the top. The cockpits scroll inside one (not the window), so it drew the wrong
// part of the page. Before copying, Phriend
//   1. decides what to leave out (only what comes after the window, see is_off_screen),
//   2. pins sticky elements where the user sees them (in the copy nothing scrolls, so
//      "sticky" would put them back at their place in the flow),
//   3. shifts the content of every scrolled container by its scroll offset,
//   4. gives what the browser keeps on top a place above the rest (see place_top_layer),
//   5. notes the colours of placeholder texts, which the copy doesn't take along,
//   6. keeps the content of frames out (see close_frames).
// The live page is covered by the report flow meanwhile, and everything is put back after.
function prepare_copy() {
	const skipped = new Set();
	const sticky = [];
	const walk = (el) => {
		for (const child of el.children) {
			if (skip(child)) {
				skipped.add(child);
				continue;
			}
			if (getComputedStyle(child).position === "sticky") sticky.push(child);
			walk(child);
		}
	};
	walk(document.body);

	const changed = []; // [element, inline position, inline translate]
	const offsets = new Map(); // element -> [x, y] to add
	const add = (el, x, y) => {
		const [ox, oy] = offsets.get(el) || [0, 0];
		offsets.set(el, [ox + x, oy + y]);
	};

	// measure all sticky elements first: switching one changes where the next one is
	const stuck = sticky.map((el) => el.getBoundingClientRect());
	sticky.forEach((el) => {
		changed.push([el, el.style.position, el.style.translate]);
		el.style.position = "relative";
	});
	sticky.forEach((el, i) => {
		const natural = el.getBoundingClientRect();
		add(el, stuck[i].left - natural.left, stuck[i].top - natural.top);
	});

	const inside = reports.flatMap((report) => [...report.querySelectorAll("*")]);
	for (const el of [...document.body.querySelectorAll("*"), ...inside]) {
		if ((el.scrollTop || el.scrollLeft) && !skipped.has(el)) {
			for (const child of boxes_in(el)) add(child, -el.scrollLeft, -el.scrollTop);
		}
	}
	offsets.forEach(([x, y], el) => {
		if (!sticky.includes(el)) changed.push([el, el.style.position, el.style.translate]);
		const [tx, ty] = current_translate(el); // add to a translate the page already has
		el.style.translate = `${tx + x}px ${ty + y}px`;
	});

	const lifted = lift_top_layer();
	const hints = mark_placeholders(skipped);
	const frames = close_frames();

	let restored = false;
	const restore = () => {
		if (restored) return; // from the timeout and from html-to-image finishing late
		restored = true;
		lifted.restore();
		hints.restore();
		frames.restore();
		changed.forEach(([el, position, translate]) => {
			el.style.position = position;
			el.style.translate = translate;
		});
	};
	return { skipped, css: hints.css, restore };
}

// The same as place_top_layer, on the page itself: html-to-image offers no step between copying
// and drawing. The browser ignores the z-index of what is on top, so the user sees no change.
function lift_top_layer() {
	const undo = [];
	const style = (el, name, value) => {
		const before = el.style[name];
		el.style[name] = value;
		undo.push(() => (el.style[name] = before));
	};
	const full = document.fullscreenElement;
	if (full) {
		style(full, "zIndex", "2147483644");
		if (getComputedStyle(full).backgroundColor === "rgba(0, 0, 0, 0)") style(full, "backgroundColor", "#000");
	}
	document.querySelectorAll("dialog[open]").forEach((dialog) => {
		if (!dialog.matches(":modal")) return;
		const shade = document.createElement("div");
		shade.style.cssText = `position:fixed;inset:0;z-index:2147483645;background:${getComputedStyle(dialog, "::backdrop").backgroundColor}`;
		dialog.before(shade);
		undo.push(() => shade.remove());
		style(dialog, "zIndex", "2147483646");
	});
	return { restore: () => undo.reverse().forEach((step) => step()) };
}

// html-to-image copies what is inside a frame, too. Raven's chat alone takes it over 3 seconds, so
// a frame stays an empty box, as with html2canvas; only our own apps (a cockpit inside Ophice) are
// drawn. Without a readable document html-to-image copies just the frame.
function close_frames() {
	const closed = [...document.querySelectorAll("iframe")].filter((frame) => {
		try {
			return frame.contentDocument && !frame.contentDocument.getElementById("app");
		} catch (e) {
			return false; // another site's: html-to-image can't read it either
		}
	});
	closed.forEach((frame) => Object.defineProperty(frame, "contentDocument", { value: null, configurable: true }));
	return { restore: () => closed.forEach((frame) => delete frame.contentDocument) };
}

// Without its own colour an empty field's placeholder looks like text somebody typed.
const HINT = "data-phriend-hint";

function mark_placeholders(skipped) {
	const colors = [];
	const marked = [...document.querySelectorAll("input:placeholder-shown, textarea:placeholder-shown")].filter((el) => !skipped.has(el));
	marked.forEach((el) => {
		const { color, opacity } = getComputedStyle(el, "::placeholder");
		// the copy sets the fill colour on every element, and that one wins over color
		const rule = `color:${color};-webkit-text-fill-color:${color};opacity:${opacity}`;
		if (!colors.includes(rule)) colors.push(rule);
		el.setAttribute(HINT, colors.indexOf(rule));
	});
	return {
		css: colors.map((rule, i) => `[${HINT}="${i}"]::placeholder{${rule}}`).join(""),
		restore: () => marked.forEach((el) => el.removeAttribute(HINT)),
	};
}

// The children that can be shifted: one with "display: contents" has no box, its children stand in.
function boxes_in(el) {
	return [...el.children].flatMap((child) => (getComputedStyle(child).display === "contents" ? boxes_in(child) : [child]));
}

function current_translate(el) {
	const value = getComputedStyle(el).translate;
	if (!value || value === "none") return [0, 0];
	const [x = "0", y = "0"] = value.split(" ");
	return [parseFloat(x) || 0, parseFloat(y) || 0];
}

// `ms`: html-to-image can hang on an image that never loads. The page must not stay shifted,
// so it gets its own deadline and the page is put back when it passes.
async function render_html_to_image(ms) {
	const deadline = performance.now() + ms;
	const fonts = await with_timeout(page_font_css(), Math.min(FONTS_TIMEOUT_MS, ms)).catch(() => "");
	const { skipped, css, restore } = prepare_copy();
	const copy = html_to_canvas(document.body, {
		width: window.innerWidth,
		height: window.innerHeight,
		pixelRatio: 1,
		// only the fonts in use: embedding every web font is the slowest part. And no scrollbars:
		// nothing is scrolled in the copy, so they would stand at the top.
		fontEmbedCSS: `${fonts}${css}*{scrollbar-width:none!important}`,
		backgroundColor: background(),
		filter: (node) => !(node.nodeType === 1 && (skipped.has(node) || is_excluded(node))),
		imagePlaceholder: BLANK_GIF,
		style: {
			transform: `translate(${-window.scrollX}px, ${-window.scrollY}px)`,
			transformOrigin: "0 0",
		},
	});
	copy.finally(restore).catch(() => {});
	try {
		return await with_timeout(copy, Math.max(0, deadline - performance.now()));
	} finally {
		restore();
	}
}

function failed_here(memo) {
	try {
		const { at } = JSON.parse(storage_get(memo) || "null") || {};
		return !!at && Date.now() - at < ENGINE_MEMO_DAYS * 86400000;
	} catch (e) {
		return false; // a broken value: try the first engine again
	}
}

const HTML2CANVAS = { name: "html2canvas", render: () => render_html2canvas() };
const HTML_TO_IMAGE = { name: "html-to-image", render: (ms) => render_html_to_image(ms) };

// The cockpits and our other Vue apps live in <div id="app">; Desk and the website have none.
function engines() {
	return document.getElementById("app") ? [HTML_TO_IMAGE, HTML2CANVAS] : [HTML2CANVAS, HTML_TO_IMAGE];
}

async function render(engine_key, deadline) {
	const [first, second] = engines();
	const memo = `${ENGINE_KEY_PREFIX}${first.name}:${engine_key}`;
	const left = () => Math.max(0, deadline - performance.now());
	const run = (engine, ms) => with_timeout(engine.render(ms), ms);
	if (failed_here(memo)) return run(second, left());
	try {
		return await run(first, Math.min(FIRST_ENGINE_TIMEOUT_MS, left()));
	} catch (e) {
		console.warn(`Phriend: ${first.name} failed, trying ${second.name}`, e);
		if (!(e && e.timed_out)) storage_set(memo, JSON.stringify({ at: Date.now() }));
		return run(second, left());
	}
}

// One at a time: a second report may be opened while the first one's screenshot is still being taken.
let previous = Promise.resolve();

// layers: open report dialogs to show in the picture, from the lowest to the highest.
// Returns { canvas, ms }. Rejects after CAPTURE_TIMEOUT_MS.
export function capture(engine_key, layers = []) {
	const taken = previous.then(() => {
		reports = layers.filter((layer) => layer.isConnected);
		for (const fade of reports.flatMap((layer) => layer.getAnimations({ subtree: true })))
			if (fade.effect.getComputedTiming().endTime !== Infinity) fade.finish(); // not half faded in
		return capture_now(engine_key);
	});
	previous = taken.catch(() => {});
	return taken;
}

async function capture_now(engine_key) {
	// Frappe draws ::before/::after on grid checkboxes; html2canvas reads an empty style there
	// and crashes ("Error parsing CSS component value"). And many elements have
	// "transition: all": the shifts in prepare_copy would animate, and the copy would catch
	// them at the start. Both are switched off while we draw (Phriend's own Shadow DOM keeps
	// its styles).
	// html2canvas measures each font with a 1 x 1 image beside a text, right on the page. Tailwind
	// makes images blocks, and every text came out too low (#2621).
	const fix = document.createElement("style");
	fix.textContent =
		"input::before,input::after,textarea::before,textarea::after,select::before,select::after{content:none!important}" +
		"*,*::before,*::after{transition:none!important}" +
		'body>div>img[width="1"][height="1"][src^="data:image/gif"]{display:inline!important}';
	document.head.appendChild(fix);
	await sleep(30); // a timer, not requestAnimationFrame: that pauses in background tabs
	const started = performance.now();
	try {
		const canvas = await render(engine_key, started + CAPTURE_TIMEOUT_MS);
		// a page of 0 x 0 pixels (a hidden or minimised window) draws nothing to send
		if (!canvas || !canvas.width || !canvas.height) throw new Error("The screenshot is empty");
		return { canvas, ms: Math.round(performance.now() - started) };
	} finally {
		fix.remove();
		document.querySelectorAll(`[${FULL}]`).forEach((el) => el.removeAttribute(FULL));
	}
}

// The smaller of PNG and JPEG: JPEG is 35–60% smaller on our pages, PNG wins on plain ones.
// null when the canvas can't be encoded (empty, or larger than the browser allows: "data:,").
export function to_data_url(canvas) {
	const png = canvas.toDataURL("image/png");
	const jpeg = canvas.toDataURL("image/jpeg", 0.85);
	const smaller = jpeg.length < png.length ? jpeg : png;
	return smaller.startsWith("data:image/") ? smaller : null;
}
