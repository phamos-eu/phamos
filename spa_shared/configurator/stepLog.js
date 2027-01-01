// The configurator's step log (#2543): one row per stage the visitor leaves, for phamos.configurator.steps.
// The session code exists only in this page: it is never stored in the browser, so a reload starts a new one.
// Time counts only while the page is visible.

const METHOD = "phamos.configurator.steps.log_step"

/** 32 random hex characters. */
function makeCode() {
	return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("")
}

/**
 * The clock and the rows, without the browser.
 * @param {{send: (row: object) => void, language: string, code?: string, now?: () => number}} options now in ms
 */
export function createStepLog({ send, language, code = makeCode(), now = () => performance.now() }) {
	let stage = ""
	let spent = 0
	let since = null // null while the page is hidden
	let visible = true

	function start(next) {
		stage = next
		spent = 0
		since = visible ? now() : null
	}

	/** The visitor left the current stage; nothing counts until the next `move`. */
	function leave(outcome) {
		if (!stage) return
		if (since !== null) spent += now() - since
		send({ session_code: code, stage, outcome, seconds: Math.round(spent / 1000), language })
		stage = ""
	}

	return {
		leave,
		/** The stage now on screen. Stage ids are letters in order (screens.js): a smaller one is going back. */
		move(next) {
			if (next === stage) return
			leave(next > stage ? "Continued" : "Went Back")
			start(next)
		},
		setVisible(value) {
			if (value === visible) return
			visible = value
			if (value) since = now()
			else {
				spent += now() - since
				since = null
			}
		},
	}
}

/** Fire and forget: the log must never disturb the visitor. `keepalive` lets it finish while the page closes. */
function post(row) {
	fetch(`/api/method/${METHOD}`, {
		method: "POST",
		credentials: "same-origin",
		keepalive: true,
		headers: {
			Accept: "application/json",
			"Content-Type": "application/json",
			"X-Frappe-CSRF-Token": window.csrf_token || "",
		},
		body: JSON.stringify(row),
	}).catch(() => {})
}

/** A step log for this page; `stop` takes its listeners away. `current` names the stage on screen. */
export function startStepLog({ language, current }) {
	const log = createStepLog({ send: post, language })
	const onVisibility = () => log.setVisible(document.visibilityState === "visible")
	const onHide = () => log.leave("Left the Page")
	// Back from the browser's page cache: the same page goes on, so its stage starts again.
	const onShow = (event) => event.persisted && log.move(current())
	onVisibility()
	document.addEventListener("visibilitychange", onVisibility)
	window.addEventListener("pagehide", onHide)
	window.addEventListener("pageshow", onShow)
	return {
		...log,
		stop() {
			document.removeEventListener("visibilitychange", onVisibility)
			window.removeEventListener("pagehide", onHide)
			window.removeEventListener("pageshow", onShow)
		},
	}
}
