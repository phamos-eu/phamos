// The map under the cards (#2449): cards float over the full-window map (#2447), so the part one
// can see is the window minus what the cards cover at its sides. Centring and the edge markers use
// that part; panning still runs under the cards, edge to edge.

const SIDES = ["left", "right", "top", "bottom"]

/** A card that can be dragged anywhere ("auto") counts on the side its middle is nearer to. */
function sideOf(side, rect, view) {
	if (side !== "auto") return side
	return (rect.left + rect.right) / 2 < view.width / 2 ? "left" : "right"
}
// However wide a card, at least 60 % of each direction stays for the map.
const MAX_SHARE = 0.4

/**
 * What the cards cover per side of the view, in px.
 * @param {{side: "left"|"right"|"top"|"bottom"|"auto", rect: {left,right,top,bottom}}[]} cards  rects in view px
 * @param {{width:number, height:number}} view
 */
export function insetsFrom(cards, view) {
	const insets = { left: 0, right: 0, top: 0, bottom: 0 }
	for (const card of cards) {
		const rect = card.rect
		const side = rect && sideOf(card.side, rect, view)
		if (!SIDES.includes(side) || !rect || rect.right - rect.left <= 0 || rect.bottom - rect.top <= 0) continue
		const covered = { left: rect.right, right: view.width - rect.left, top: rect.bottom, bottom: view.height - rect.top }[side]
		insets[side] = Math.max(insets[side], covered)
	}
	const limit = { left: view.width, right: view.width, top: view.height, bottom: view.height }
	for (const side of SIDES) insets[side] = Math.round(Math.min(Math.max(0, insets[side]), limit[side] * MAX_SHARE))
	return insets
}

/** The visible part of the view: the view minus the insets (none: the whole view). */
export function visibleRect(view, insets) {
	const i = insets || { left: 0, right: 0, top: 0, bottom: 0 }
	return { left: i.left, top: i.top, width: Math.max(0, view.width - i.left - i.right), height: Math.max(0, view.height - i.top - i.bottom) }
}
