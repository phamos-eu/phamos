// The keyboard on the cards over the map (#2489). The map listens on the window: Space jumps, WASD
// and the arrows walk, wherever the focus is, except in a text field.

/** Space presses the button the keyboard is on instead of making my chip jump. */
export function spacePresses(event) {
	if (event.key === " " && event.target !== event.currentTarget) event.stopPropagation()
}

/**
 * After a click with the mouse the button lets go of the keyboard, to the map or to `to`: the next
 * Space jumps again instead of pressing the same button twice.
 */
export function letGo(event, to = null) {
	if (!event.detail) return // Enter and Space send a click too; whoever uses them stays there.
	const at = document.activeElement
	if (!at?.matches?.("button, a, input[type=checkbox]") || !event.currentTarget.contains(at)) return
	if (to) to.focus({ preventScroll: true })
	else at.blur()
}
