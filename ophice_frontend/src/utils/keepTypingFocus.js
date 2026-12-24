// A chat keeps the cursor (#2414): once I type in a chat field, the cursor stays there until I
// leave it myself (a click or tap somewhere else, Esc or Tab). Anything else that takes it, such as
// a Jitsi frame focusing itself on load or on join, gives it back right away, so the next message
// follows with just Enter. Switching to another window or tab is not leaving: the field keeps the
// focus there anyway (document.activeElement stays on it).

/** How long after my own click or key a lost focus counts as my doing (ms). */
export const OWN_ACTION_MS = 400

/**
 * True when the field lost the focus without me: the focus went nowhere (the page) or into a frame,
 * and I did not click or press a leaving key just before.
 * @param {Element | null} active  document.activeElement after the focus moved
 * @param {number} sinceOwnAction  ms since my last leaving click or key
 */
export function focusTaken(active, sinceOwnAction) {
	if (sinceOwnAction < OWN_ACTION_MS) return false
	return !active || active.tagName === "BODY" || active.tagName === "IFRAME"
}

/**
 * Keep the cursor in a chat field. Returns a function that stops it.
 * @param {() => HTMLElement | null} field  the input or textarea (a getter: it may be re-rendered)
 */
export function keepTypingFocus(field) {
	let ownAt = 0
	let typing = false

	const onFocusIn = (event) => {
		typing = event.target === field()
	}
	const onPointerDown = (event) => {
		const el = field()
		if (!el || !el.contains(event.target)) ownAt = Date.now()
	}
	const onKeyDown = (event) => {
		if (event.target === field() && (event.key === "Escape" || event.key === "Tab")) ownAt = Date.now()
	}
	const onFocusOut = (event) => {
		const el = field()
		if (!el || event.target !== el || !typing) return
		// After the focus has landed: where it went decides.
		setTimeout(() => {
			const active = document.activeElement
			// A click into a frame (the video's own buttons) never reaches this page: the pointer
			// over it says it was mine.
			const clickedFrame = active?.tagName === "IFRAME" && active.matches(":hover")
			if (!el.isConnected || clickedFrame || !focusTaken(active, Date.now() - ownAt)) {
				typing = false
				return
			}
			el.focus({ preventScroll: true })
		})
	}

	document.addEventListener("focusin", onFocusIn, true)
	document.addEventListener("focusout", onFocusOut, true)
	window.addEventListener("pointerdown", onPointerDown, true)
	window.addEventListener("keydown", onKeyDown, true)
	return () => {
		document.removeEventListener("focusin", onFocusIn, true)
		document.removeEventListener("focusout", onFocusOut, true)
		window.removeEventListener("pointerdown", onPointerDown, true)
		window.removeEventListener("keydown", onKeyDown, true)
	}
}
