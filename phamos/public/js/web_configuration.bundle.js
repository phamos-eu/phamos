// "My configuration" on the website (phamos/phamos#2609): visitors collect modules while they browse, in a panel
// on top of the page, and go on to the configurator when they are ready. On every website page.
//
//   - button on a module page (sections.configurator_cta): adds the module and opens the panel
//   - header: "My configuration" with the number of entries, once something was collected
//   - panel: what was collected, what is often needed as well, and the way to the configurator
//
// Nothing collected and no such button: nothing is asked from the server. Without this script, or when the server
// doesn't answer, the button stays a plain link that adds the module in the configurator (#2546).
import { collect, collected, discard, hasCollected } from "../../../spa_shared/configurator/collection.js";
import { STORAGE_KEY, dependencyHints, loadProgress } from "../../../spa_shared/configurator/model.js";

const METHOD = "/api/method/phamos.configurator.web.get_panel";
const CACHE_KEY = "phamos-configuration-panel";
const CACHE_MINUTES = 5; // what is offered changes rarely; the header then shows without a request on each page
const MAX_HINTS = 3;
const PHONE = "(max-width: 575px)";

const storage = (() => {
	try {
		return window.localStorage;
	} catch (e) {
		return null; // blocked: the button stays a link
	}
})();
const lang = (document.documentElement.lang || "de").split("-")[0] === "en" ? "en" : "de";

// The button's own module, e.g. <a data-wp-add-module="Accounting" href="/de/konfigurator?module=Accounting">
const links = [...document.querySelectorAll("a[data-wp-add-module]")];

let data = null; // {modules, texts, url}, or null while the configurator is closed for visitors
let panel = null;
let headerButton = null;
let opener = null;

function element(tag, attributes = {}, ...children) {
	const el = document.createElement(tag);
	for (const [key, value] of Object.entries(attributes)) {
		if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
		else if (value !== null && value !== false) el.setAttribute(key, value === true ? "" : value);
	}
	el.append(...children.filter((child) => child !== null)); // strings become text, never HTML
	return el;
}

const text = (key, ...values) => values.reduce((line, value, i) => line.replace(`{${i}}`, () => value), data.texts[key]);

// --- what is offered ---------------------------------------------------------------------------------------------

function cached() {
	try {
		const entry = JSON.parse(sessionStorage.getItem(`${CACHE_KEY}-${lang}`));
		return entry && Date.now() - entry.at < CACHE_MINUTES * 60 * 1000 ? entry.data : null;
	} catch (e) {
		return null;
	}
}

async function load() {
	const known = cached();
	if (known) return known;
	const response = await fetch(`${METHOD}?lang=${lang}`, { headers: { Accept: "application/json" }, credentials: "same-origin" });
	if (!response.ok) throw new Error(String(response.status));
	const answer = (await response.json()).message || null;
	try {
		if (answer) sessionStorage.setItem(`${CACHE_KEY}-${lang}`, JSON.stringify({ at: Date.now(), data: answer }));
	} catch (e) {
		// no room or blocked: asked again on the next page
	}
	return answer;
}

// --- page buttons and header --------------------------------------------------------------------------------------

function add(name) {
	if (!collect(storage, name, data.modules)) return false;
	render();
	return true;
}

function remove(name) {
	discard(storage, name);
	render();
}

function onAdd(event) {
	if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return; // "open in a new tab" stays a link
	const link = event.currentTarget;
	if (!data || !add(link.dataset.wpAddModule)) return; // not offered or not stored: the link does it
	event.preventDefault();
	open(link.nextElementSibling.firstChild);
	say("added", titleOf(link.dataset.wpAddModule));
}

function titleOf(name) {
	return data.modules.find((m) => m.name === name)?.title || name;
}

function renderLinks(chosen) {
	for (const link of links) {
		const name = link.dataset.wpAddModule;
		if (!data.modules.some((m) => m.name === name)) continue;
		let state = link.nextElementSibling;
		if (!state?.classList.contains("wp-config-state")) {
			state = element("div", { class: "wp-config-state" },
				element("button", { type: "button", class: "wp-button wp-config-in", onclick: (e) => open(e.currentTarget) },
					element("span", { "aria-hidden": "true" }, "✓"), text("in")),
				element("button", { type: "button", class: "wp-config-remove", "aria-label": text("remove_name", titleOf(name)),
					onclick: () => { remove(name); link.focus(); } }, text("remove")));
			link.after(state);
		}
		const isIn = chosen.some((m) => m.name === name);
		link.hidden = isIn;
		state.hidden = !isIn;
	}
}

function renderHeader(count) {
	if (!headerButton) {
		const container = document.querySelector("nav.navbar > .container");
		if (!container || !count) return;
		headerButton = element("button", { type: "button", class: "wp-config-header", "aria-haspopup": "dialog",
			onclick: () => (isOpen() ? close() : open(headerButton)) },
			element("span", { class: "wp-config-header-label" }, text("title")), element("span", { class: "wp-count-pill" }));
		headerButton.insertAdjacentHTML("afterbegin", ICON);
		const menu = container.querySelector(".navbar-collapse");
		if (menu) menu.after(headerButton);
		else container.append(headerButton);
	}
	headerButton.hidden = !count;
	headerButton.querySelector(".wp-count-pill").textContent = count;
	headerButton.setAttribute("aria-label", text("title_count", count));
	headerButton.setAttribute("aria-expanded", String(isOpen()));
}

const ICON = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4a3 3 0 0 1 6 0M9 11h6M9 15h4"/></svg>';

// --- panel --------------------------------------------------------------------------------------------------------

const isOpen = () => Boolean(panel && !panel.hidden);

function build() {
	panel = element("div", { class: "wp-config", hidden: true },
		element("div", { class: "wp-config-backdrop", onclick: () => close() }),
		element("section", { class: "wp-config-panel", role: "dialog", "aria-labelledby": "wp-config-title" },
			element("header", { class: "wp-config-head" },
				element("h2", { id: "wp-config-title", tabindex: "-1" }, text("title")),
				element("button", { type: "button", class: "wp-icon-button", "aria-label": text("close"), onclick: () => close() }, "×")),
			element("p", { class: "wp-config-status", role: "status" }),
			element("div", { class: "wp-config-body" }),
			element("footer", { class: "wp-config-foot" },
				element("a", { class: "wp-button wp-button-primary", href: data.url }, text("continue")),
				element("button", { type: "button", class: "wp-button", onclick: () => close() }, text("keep")),
				element("p", {}, text("note")))));
	panel.addEventListener("keydown", trap);
	document.body.append(panel);
}

function say(key, ...values) {
	panel.querySelector(".wp-config-status").textContent = key ? text(key, ...values) : "";
}

// A list row: the title (a link to its page, if it has one), a line below it, and its button.
function row(module, line, button) {
	const title = module.url ? element("a", { href: module.url }, module.title) : element("span", {}, module.title);
	return element("li", {}, element("div", {}, title, line ? element("p", {}, line) : null), button);
}

function renderPanel(chosen) {
	const body = panel.querySelector(".wp-config-body");
	const answers = loadProgress(storage)?.answers || { modules: [] };
	const seen = new Set();
	const hints = dependencyHints(answers, data.modules)
		.filter((hint) => !seen.has(hint.module) && seen.add(hint.module))
		.slice(0, MAX_HINTS);
	// A click on "Add" or "Remove" takes its own row away: the focus goes to the heading, not to the page's start.
	const inside = body.contains(document.activeElement);
	body.replaceChildren();
	if (chosen.length) {
		body.append(element("ul", { class: "wp-config-list" }, ...chosen.map((module) =>
			row(module, module.short_description, element("button", { type: "button", class: "wp-config-remove",
				"aria-label": text("remove_name", module.title),
				onclick: () => { remove(module.name); say("removed", module.title); } }, text("remove"))))));
	} else {
		body.append(element("p", { class: "wp-config-empty" }, text("empty")));
	}
	if (hints.length) {
		body.append(element("h3", {}, text("hints")), element("ul", { class: "wp-config-list" }, ...hints.map((hint) => {
			const module = data.modules.find((m) => m.name === hint.module);
			return row(module, text("needs", titleOf(hint.for)), element("button", { type: "button",
				class: "wp-button wp-button-sm", "aria-label": text("add_name", module.title),
				onclick: () => { if (add(module.name)) say("added", module.title); } }, text("add")));
		})));
	}
	if (inside) panel.querySelector("h2").focus();
}

function open(from) {
	if (!panel) build();
	opener = from || null;
	panel.hidden = false;
	say("");
	// On a phone the panel covers the page, so the page behind it must not scroll.
	document.documentElement.classList.add("wp-config-open");
	render();
	panel.querySelector(".wp-config-panel").setAttribute("aria-modal", String(window.matchMedia(PHONE).matches));
	panel.querySelector("h2").focus({ preventScroll: true });
}

function close() {
	panel.hidden = true;
	document.documentElement.classList.remove("wp-config-open");
	render();
	const visible = (el) => el && el.isConnected && el.offsetParent !== null;
	[opener, headerButton, ...links].find(visible)?.focus({ preventScroll: true });
}

// Only where the panel covers the page: Tab stays inside. On wider screens the page stays usable next to it.
function trap(event) {
	if (event.key !== "Tab" || !window.matchMedia(PHONE).matches) return;
	const stops = [...panel.querySelectorAll("a[href], button")];
	const edge = event.shiftKey ? stops[0] : stops[stops.length - 1];
	const active = document.activeElement;
	if (active !== edge && !(event.shiftKey && active.tagName === "H2")) return;
	event.preventDefault();
	(event.shiftKey ? stops[stops.length - 1] : stops[0]).focus();
}

function render() {
	const chosen = collected(storage, data.modules);
	renderLinks(chosen);
	renderHeader(chosen.length);
	if (isOpen()) renderPanel(chosen);
}

// Before the language banner's own Esc (web_profile.bundle.js), which would take it as an answer.
document.addEventListener("keydown", (event) => {
	if (event.key !== "Escape" || !isOpen() || document.querySelector("dialog[open]")) return;
	event.preventDefault();
	close();
}, true);

// Changed in another tab, or in the configurator and then "back" to a page the browser kept.
window.addEventListener("storage", (event) => { if (data && event.key === STORAGE_KEY) render(); });
window.addEventListener("pageshow", (event) => { if (data && event.persisted) render(); });

async function start() {
	if (!storage || (!links.length && !hasCollected(storage))) return;
	data = await load();
	if (!data) return;
	for (const link of links) link.addEventListener("click", onAdd);
	render();
}

// A website page must never break because of this.
start().catch((e) => console.warn("My configuration:", e));
