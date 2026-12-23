// Where the markers for people off the visible map sit (PM, 2026-12-23): on the line from my own
// chip to them, so they show the way from where I stand, not from the middle of the window.

/** Kept free between a marker and the edge of the visible part, in px. */
export const EDGE_MARGIN = 24
// My chip is out of sight (I look around by hand, or a card covers it): the lines start this far
// inside the edge nearest to it, so the markers beyond that edge still spread out.
const HIDDEN_SHARE = 0.2

const clamp = (value, min, max) => Math.max(min, Math.min(max, value))

/**
 * Where the lines to people off the map start: my chip, always inside the markers' frame.
 * @param {{left:number, top:number, width:number, height:number}} part  the map no card covers, view px
 * @param {{x:number, y:number}} chip  the middle of my chip, view px
 */
export function edgeOrigin(part, chip) {
	const hidden = !isInside(part, chip)
	const inset = (size) => Math.min(size / 2, hidden ? Math.max(EDGE_MARGIN, size * HIDDEN_SHARE) : EDGE_MARGIN)
	const dx = inset(part.width)
	const dy = inset(part.height)
	return {
		x: clamp(chip.x, part.left + dx, part.left + part.width - dx),
		y: clamp(chip.y, part.top + dy, part.top + part.height - dy),
	}
}

/** Whether a point (view px) lies on the visible part. */
export function isInside(part, at) {
	return at.x >= part.left && at.x <= part.left + part.width && at.y >= part.top && at.y <= part.top + part.height
}

/**
 * The marker of someone off the visible part: where their line leaves it, and the arrow's angle.
 * @returns {{x:number, y:number, angle:number}}  view px and degrees (0: right, 90: down)
 */
export function edgeSpot(part, origin, at) {
	const dx = at.x - origin.x
	const dy = at.y - origin.y
	const reach = Math.min(
		share(dx, origin.x - part.left, part.left + part.width - origin.x),
		share(dy, origin.y - part.top, part.top + part.height - origin.y)
	)
	return { x: origin.x + dx * reach, y: origin.y + dy * reach, angle: (Math.atan2(dy, dx) * 180) / Math.PI }
}

/** How much of the way `delta` fits before the edge on its side; `before`/`after`: the room there. */
function share(delta, before, after) {
	if (!delta) return Infinity
	return Math.max(0, (delta > 0 ? after : before) - EDGE_MARGIN) / Math.abs(delta)
}
