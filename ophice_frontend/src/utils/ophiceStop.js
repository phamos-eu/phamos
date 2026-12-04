// Passing by (#2171): a stop opens the chat, the call or the meeting only after a short pause.
// Tapping past someone or through a meeting space doesn't pull me in; walking on within the pause
// cancels it.

/** The pause after a stop, in ms (PM, 2026-11-27: "a slight delay"). */
export const STOP_DELAY = 800

// The encounter's pause is a site setting (#2303, Cockpit Settings → Ophice); meeting and cockpit
// spaces keep STOP_DELAY. The server checks the same range on save.
export const MAX_ENCOUNTER_DELAY = 10000
/** Until the server says otherwise; Cockpit Settings' default (PM, 2026-12-04: 800 still felt slow). */
export const DEFAULT_ENCOUNTER_DELAY = 400

/** The encounter delay from the server, in ms: 0 to MAX_ENCOUNTER_DELAY, the default when unknown. */
export function encounterDelayMs(value) {
	const ms = Number(value)
	if (value === null || value === undefined || value === "" || !Number.isFinite(ms)) return DEFAULT_ENCOUNTER_DELAY
	return Math.min(MAX_ENCOUNTER_DELAY, Math.max(0, Math.round(ms)))
}

/**
 * One pending stop at a time.
 * @param {() => void} open  what a stop does once the pause is over
 * @param {() => boolean} still  true while I still stand (no key held, not in the air, no Go to)
 * @param {number | (() => number)} delay  the pause in ms, or a getter read at every stop (a setting
 *   that arrives after the page started)
 */
export function stopTimer(open, still, delay = STOP_DELAY) {
	let timer = null
	function fire() {
		timer = null
		if (still()) open()
	}
	return {
		/** I stopped: open after the pause (a later stop starts the pause again). */
		stopped() {
			clearTimeout(timer)
			timer = setTimeout(fire, typeof delay === "function" ? delay() : delay)
		},
		/** I walk on (or leave the page): nothing opens. */
		cancel() {
			clearTimeout(timer)
			timer = null
		},
		/** Open now, when a stop is pending (I started typing to the person). */
		flush() {
			if (!timer) return false
			clearTimeout(timer)
			fire()
			return true
		},
		get pending() {
			return timer !== null
		},
	}
}
