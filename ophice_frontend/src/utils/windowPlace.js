// Where a card sits that one can drag (PM, 2026-12-23): remembered as the distance to the nearest
// sides of the map, so it stays at "its" edge when the window changes size, and unfolds away from it.

export const PLACE_MARGIN = 4
/** Px the pointer moves before a press on a handle is a drag, not a click. */
export const DRAG_FROM_PX = 4

/**
 * @param {{left:number, top:number, width:number, height:number}} box  px inside the room
 * @param {{width:number, height:number}} room  the map
 * @returns {{x:"left"|"right", dx:number, y:"top"|"bottom", dy:number}}
 */
export function placeOf(box, room) {
	const left = Math.max(PLACE_MARGIN, Math.min(room.width - box.width - PLACE_MARGIN, box.left))
	const top = Math.max(PLACE_MARGIN, Math.min(room.height - box.height - PLACE_MARGIN, box.top))
	const right = room.width - left - box.width
	const bottom = room.height - top - box.height
	// Higher than the map: from the top, where its handle is.
	const fromTop = top <= bottom || bottom < 0
	return {
		...(left <= right ? { x: "left", dx: Math.round(left) } : { x: "right", dx: Math.round(right) }),
		...(fromTop ? { y: "top", dy: Math.round(top) } : { y: "bottom", dy: Math.round(bottom) }),
	}
}

/** The CSS for it: always inside the map, whatever its size and the window's now. */
export function placeStyle(place, size) {
	const at = (px, length) => `max(${PLACE_MARGIN}px, min(${px}px, 100% - ${Math.ceil(length) + PLACE_MARGIN}px))`
	return { [place.x]: at(place.dx, size.width), [place.y]: at(place.dy, size.height) }
}

/** Px between a card and the name that opened it. */
const GAP = 8

/**
 * Where a card opens without covering the name that was clicked for it: a second click there closes it
 * again. In its usual place if it can be, otherwise below the name or ending above it, on the side with
 * more room, and lower than usual if it has to be.
 * @param {{x:"left", dx:number, y:"top", dy:number}} home  its usual place
 * @param {{left:number, right:number, top:number, bottom:number}|null} name  px inside the room
 * @param {{width:number, height:number}} size  the card's
 * @param {{width:number, height:number}} room
 * @param {number} least  the lowest it may get; with less room it covers the name after all
 * @returns {object} a place, with `height` if it is lower there
 */
export function placeBeside(home, name, size, room, least) {
	const beside = !name || name.left >= home.dx + size.width || name.right <= home.dx
	if (beside || name.top >= home.dy + size.height || name.bottom <= home.dy) return home
	const below = room.height - PLACE_MARGIN - (name.bottom + GAP)
	const above = name.top - GAP - home.dy
	if (Math.max(below, above) < least) return home
	const under = below >= size.height || below >= above
	const height = Math.floor(Math.min(size.height, under ? below : above))
	return { ...home, ...(under && { dy: Math.ceil(name.bottom + GAP) }), ...(height < size.height && { height }) }
}

/** What was stored, or null when it is not a place. */
export function parsePlace(text) {
	try {
		const p = JSON.parse(text || "null")
		const ok = p && ["left", "right"].includes(p.x) && ["top", "bottom"].includes(p.y) && Number.isFinite(p.dx) && Number.isFinite(p.dy)
		return ok ? { x: p.x, dx: p.dx, y: p.y, dy: p.dy } : null
	} catch {
		return null
	}
}

/** The CSS for the size of a card one can resize: never bigger than the map. */
export function sizeStyle({ width, height }) {
	const atMost = (px) => `min(${px}px, 100% - ${2 * PLACE_MARGIN}px)`
	return { width: atMost(width), height: atMost(height) }
}

/** What was stored, or null when it is not a size. */
export function parseSize(text) {
	try {
		const { width, height } = JSON.parse(text || "null") || {}
		return width > 0 && height > 0 ? { width, height } : null
	} catch {
		return null
	}
}
