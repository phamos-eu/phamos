// Phriend above everything on the page (#2617). A z-index is enough for ordinary dialogs and menus,
// not for what the browser itself keeps on top: an open <dialog> (everything outside it is also
// dead to clicks), an element in full screen, a popover. Then Phriend's host goes there too, as a
// popover, inside the dialog if there is one.

// What the browser keeps on top right now: the dialog Phriend has to be in, and whether it has to
// be a popover. `last`: the dialog that opened last, as far as we saw it.
export function top_of(doc, host, last = null) {
	const dialogs = [...doc.querySelectorAll("dialog[open]")].filter((d) => is(d, ":modal"));
	const dialog = dialogs.includes(last) ? last : dialogs[dialogs.length - 1] || null;
	const popover = [...doc.querySelectorAll("[popover]")].some((p) => p !== host && is(p, ":popover-open"));
	return { dialog, above: Boolean(dialog || popover || doc.fullscreenElement) };
}

function is(el, selector) {
	try {
		return el.matches(selector);
	} catch (e) {
		return false; // an older browser that doesn't know the selector
	}
}

export function keep_on_top(host) {
	let last = null; // the dialog opened last
	let away = null; // watches the page while the host is inside a dialog

	const raise = () => {
		const { dialog, above } = top_of(document, host, last);
		const home = dialog || document.body;
		if (host.parentNode !== home) home.appendChild(host);
		if (away) away.disconnect();
		away = null;
		if (dialog) {
			// the page may drop the dialog, and Phriend with it: back to the page then
			away = new MutationObserver(() => host.isConnected || raise());
			away.observe(document.documentElement, { childList: true, subtree: true });
		}
		if (typeof host.showPopover !== "function") return;
		// the last one shown is the topmost: hide and show again
		if (is(host, ":popover-open")) host.hidePopover();
		if (above) {
			host.setAttribute("popover", "manual");
			host.showPopover();
		} else {
			host.removeAttribute("popover");
		}
	};

	new MutationObserver((changes) => {
		const dialogs = changes.map((c) => c.target).filter((el) => el.tagName === "DIALOG");
		if (!dialogs.length) return;
		last = dialogs.filter((d) => d.open).pop() || last;
		raise();
	}).observe(document.documentElement, { attributes: true, attributeFilter: ["open"], subtree: true });
	document.addEventListener("fullscreenchange", raise);
	document.addEventListener("toggle", (e) => e.target !== host && e.target.popover && raise(), true);
	raise();
}

// A click on Phriend is no click "somewhere else": an open menu, date picker or dialog of the page
// must stay open for the screenshot. Most listen on the document, some before the click arrives
// and leave alone a click whose default is prevented.
export function keep_page_open(host, ball, hit, bubble) {
	for (const type of ["pointerdown", "mousedown", "mouseup", "touchstart", "touchend", "click", "focusin"])
		host.addEventListener(type, (e) => e.stopPropagation(), { passive: true });
	// the field the user is in keeps the focus: some menus close when it goes
	hit.addEventListener("mousedown", (e) => e.preventDefault());
	window.addEventListener(
		"click",
		(e) => {
			const path = e.composedPath();
			if (path.includes(ball) && !path.includes(bubble)) e.preventDefault(); // its links must work
		},
		true
	);
}
