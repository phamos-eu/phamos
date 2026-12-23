// The search on the map: people (#2448; there is no people list), spaces, areas, flags and meeting
// points. The pure parts of MapSearch.vue, so they can be tested without a browser.

/** The same minimum as SEARCH_MIN_CHARS in phamos/api/ophice.py. */
export const SEARCH_MIN_CHARS = 2
export const SEARCH_DELAY_MS = 200

const isApple = (platform) => /mac|iphone|ipad/i.test(platform || "")

/**
 * Whether this key opens the search: Cmd+F on Apple devices, Ctrl+F elsewhere, which Ophice takes
 * over from the browser's find (#2091). Also while typing in a text field, so the other one is left
 * alone: Ctrl+F moves the cursor in a text field on the Mac.
 */
export function opensSearch(event, platform = globalThis.navigator?.platform) {
	// No event, or a key that is still composing a character (an input method).
	if (!event || event.isComposing || event.altKey) return false
	return Boolean(isApple(platform) ? event.metaKey : event.ctrlKey) && String(event.key || "").toLowerCase() === "f"
}

/** The shortcut as shown in the search field: "⌘F" on Apple devices, "Ctrl+F" elsewhere. */
export function searchShortcut(platform = globalThis.navigator?.platform) {
	return isApple(platform) ? "⌘F" : "Ctrl+F"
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

// The headings of the results, in the order the server sends the rows (phamos/api/ophice_search.py).
const GROUPS = { person: "People", guest: "People", space: "Spaces", area: "Meeting areas", flag: "Flags", pin: "Meeting points" }

/** The heading above row `index` (the English text for __()), "" when it continues the group above. */
export function headingAt(results, index) {
	const group = GROUPS[results[index]?.type] || ""
	return index > 0 && group === GROUPS[results[index - 1]?.type] ? "" : group
}

const SPACE_ICONS = { Personal: "user", Team: "users", Department: "briefcase", Implementation: "layers", Office: "home" }
const AREA_ICONS = { Meeting: "message-circle", Start: "log-in", Guest: "user-plus", "Customer meeting": "users", Cockpit: "grid", Phriend: "smile" }

/** The icon of a space, area or meeting point. */
export function placeIcon(result) {
	if (result.type === "pin") return "map-pin"
	if (result.type === "space") return SPACE_ICONS[result.kind] || "square"
	if (result.closed) return "lock"
	return AREA_ICONS[result.kind] || "square"
}

// Room left around a place shown whole, as a share of the view.
const FIT = 0.85

/**
 * The zoom to show a place at: the current one when the place is drawn and fits. An area or a flag
 * is not drawn when zoomed far out (`standard` is the smallest zoom that shows them), so the map
 * comes closer; a place larger than the view is zoomed out to, an area not below `standard`.
 * `view` is the free part of the window in px, `tile` the px per tile at `zoom`.
 */
export function zoomToShow(place, { zoom, tile, view, standard = 1, drawn = true }) {
	if (!(tile > 0) || !(zoom > 0)) return zoom
	const needsDetail = place.type !== "space"
	const wanted = needsDetail && !drawn ? standard : zoom
	const perTile = tile / zoom
	const fits = Math.min((view.width * FIT) / (place.width * perTile), (view.height * FIT) / (place.height * perTile))
	if (!(fits < wanted)) return wanted
	return needsDetail ? Math.max(fits, Math.min(standard, wanted)) : fits
}
