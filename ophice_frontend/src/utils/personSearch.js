// Person search (#2448): the people list is gone; anyone, online or not, is found by name.
// The pure parts of PersonSearch.vue, so they can be tested without a browser.

/** The same minimum as SEARCH_MIN_CHARS in phamos/api/ophice.py. */
export const SEARCH_MIN_CHARS = 2
export const SEARCH_DELAY_MS = 200

/**
 * Whether this key opens the search: Cmd+F (Ctrl+F off the Mac), which Ophice takes over from the
 * browser's find (#2091). Also while typing in a text field.
 */
export function opensSearch(event) {
	// No event, or a key that is still composing a character (an input method).
	if (!event || event.isComposing || event.altKey) return false
	return Boolean(event.metaKey || event.ctrlKey) && String(event.key || "").toLowerCase() === "f"
}

/** The shortcut as shown in the search field: "⌘F" on Apple devices, "Ctrl+F" elsewhere. */
export function searchShortcut(platform = globalThis.navigator?.platform) {
	return /mac|iphone|ipad/i.test(platform || "") ? "⌘F" : "Ctrl+F"
}

/** The next active row for ArrowUp / ArrowDown: wraps around; -1 with no rows. */
export function moveActive(index, delta, length) {
	if (!length) return -1
	if (index < 0) return delta > 0 ? 0 : length - 1
	return (index + delta + length) % length
}

/**
 * Searches as one types: waits for a pause, skips queries shorter than SEARCH_MIN_CHARS, and
 * drops an answer that comes back after a newer query was sent (a slow reply never overwrites
 * a faster, later one). `fetch(query)` resolves to the list; `show(list, query)` gets it.
 */
export function createSearch(fetch, show, { delay = SEARCH_DELAY_MS } = {}) {
	let timer = null
	let asked = 0
	function run(query) {
		clearTimeout(timer)
		const q = String(query || "").trim()
		const ticket = ++asked
		if (q.length < SEARCH_MIN_CHARS) {
			show([], q)
			return
		}
		timer = setTimeout(async () => {
			let list = []
			try {
				list = (await fetch(q)) || []
			} catch {
				list = []
			}
			if (ticket === asked) show(list, q)
		}, delay)
	}
	function cancel() {
		clearTimeout(timer)
		asked++
	}
	return { run, cancel }
}

/**
 * The line under a name: status for someone online (as far as they show it), "Offline"
 * otherwise. `{ icon, label, note }`: `label` is the English text for __(), `note` their own words.
 */
export function resultLine(person) {
	if (person?.presence !== "online") return { icon: "", label: "Offline", note: "" }
	const status = person.status
	if (status?.kind === "away") return { icon: "moon", label: "Away", note: status.note || "" }
	if (status?.kind === "brb") return { icon: "coffee", label: "Be right back", note: status.note || "" }
	return { icon: "", label: "Online", note: "" }
}

/** Where someone online stands (#2432): their meeting space or space, "" when unknown, hidden or offline. */
export function resultPlace(person) {
	return person?.presence === "online" ? person.place || "" : ""
}
