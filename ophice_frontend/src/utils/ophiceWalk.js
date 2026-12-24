// Walk with the mouse (#2107, #2311): pure helpers, no DOM, so they can be tested. Map units are grid tiles.

// A right press that moved further than this (px) before it was let go is a drag, not a click
// (the map camera uses the same distance for the left button).
export const CLICK_SLOP = 4

// Where the browser's own context menu stays: on my chip, buttons, links, inputs and the panels
// on the map (chats, menus, meeting points: they carry data-no-pan). Everywhere else on the map
// the right click walks, so the menu does not open there (#2311).
// The name of a space is a button on the ground (data-pans): there the right button walks too.
const KEEPS_MENU = "[data-testid=my-chip], [data-no-pan], button:not([data-pans]), a, input, textarea, select, [contenteditable]"

/** The browser's context menu may open on this element. */
export function keepsContextMenu(target) {
	return Boolean(target?.closest?.(KEEPS_MENU))
}

/**
 * The context menu event of a right click, read as a walk: { run } (Shift runs), or null when it
 * is not one. `down` is where the right button went down ({ x, y } client px) or null.
 * Not a walk: another button (Ctrl+click on a Mac sends a context menu with the left button),
 * Ctrl/⌘/Alt held, or the pointer moved like a drag between press and release.
 */
export function walkGesture(event, down = null) {
	if (event.button !== 2) return null
	if (event.ctrlKey || event.metaKey || event.altKey) return null
	if (down && Math.hypot(event.clientX - down.x, event.clientY - down.y) > CLICK_SLOP) return null
	return { run: Boolean(event.shiftKey) }
}

// Two right clicks this close in time (ms) and place (px) are a double right-click: a run (#2416).
export const DOUBLE_MS = 400
export const DOUBLE_SLOP = 12

/**
 * True when the right click `next` ({ x, y } client px, `t` ms) follows `prev` (same shape, or
 * null) closely enough in time and place to make a double right-click.
 */
export function isDoubleClick(prev, next) {
	if (!prev || !next) return false
	const dt = next.t - prev.t
	if (!(dt >= 0 && dt <= DOUBLE_MS)) return false
	return Math.hypot(next.x - prev.x, next.y - prev.y) <= DOUBLE_SLOP
}

/** The map spot (chip position, tiles) under a pointer at (px, py) px inside the view. */
export function spotAt(px, py, { panX, panY, originX, originY, tile }) {
	if (!tile) return null
	// A chip's position is its top-left corner: the spot under the pointer is its middle.
	return { x: (px - panX - originX) / tile - 0.5, y: (py - panY - originY) / tile - 0.5 }
}

/** A spot kept on the walkable grid (0 … cols − 1, 0 … rows − 1). */
export function clampSpot(spot, cols, rows) {
	return {
		x: Math.max(0, Math.min(cols - 1, spot.x)),
		y: Math.max(0, Math.min(rows - 1, spot.y)),
	}
}

/**
 * One frame of walking from `from` towards `to`, at most `step` tiles. Like the keys: each axis
 * on its own, so the chip slides along another one instead of sticking to it.
 * `isFree(from, to)` says whether the step from one spot to the next is allowed.
 * Returns { x, y, arrived, stuck }: stuck when another chip blocks both axes.
 */
export function walkStep(from, to, step, isFree = () => true) {
	const dx = to.x - from.x
	const dy = to.y - from.y
	const distance = Math.hypot(dx, dy)
	if (!distance) return { x: from.x, y: from.y, arrived: true, stuck: false }
	// A frame without time (the first frame's timestamp can lie before the click): wait, don't
	// count it as stuck and never step backwards (AI review of !1473).
	if (!(step > 0)) return { x: from.x, y: from.y, arrived: false, stuck: false }
	const scale = Math.min(step, distance) / distance
	const nx = distance <= step ? to.x : from.x + dx * scale
	const ny = distance <= step ? to.y : from.y + dy * scale
	const x = isFree(from, { x: nx, y: from.y }) ? nx : from.x
	const y = isFree({ x, y: from.y }, { x, y: ny }) ? ny : from.y
	if (x === to.x && y === to.y) return { x, y, arrived: true, stuck: false }
	const stuck = Math.hypot(x - from.x, y - from.y) < 1e-6
	return { x, y, arrived: false, stuck }
}
