// The map under the cards (#2449): cards float over the full-window map (#2447), so the part one
// can see is the window minus what the cards cover at its sides. Centring uses that part; the edge
// markers keep to the window's edge (edgeCards); panning still runs under the cards, edge to edge.

const SIDES = ["left", "right", "top", "bottom"]

/** How far into the view a card reaches from each side, in px. */
function reach(rect, view) {
	return { left: rect.right, right: view.width - rect.left, top: rect.bottom, bottom: view.height - rect.top }
}
/**
 * A card that can sit anywhere ("auto": dragged, or placed differently on a phone) counts on the
 * side it takes least from: a tall card at the left covers the left, a wide one at the top the
 * top (#2450). A "free" one (a menu dragged onto the map) covers no side.
 */
function sideOf(side, rect, view) {
	if (side !== "auto") return side
	const from = reach(rect, view)
	return SIDES.reduce((best, s) => (from[s] < from[best] ? s : best), "left")
}
// However wide a card, at least 60 % of each direction stays for the map.
const MAX_SHARE = 0.4

/**
 * What the cards cover per side of the view, in px.
 * @param {{side: "left"|"right"|"top"|"bottom"|"auto"|"free", rect: {left,right,top,bottom}}[]} cards  rects in view px
 * @param {{width:number, height:number}} view
 */
export function insetsFrom(cards, view) {
	const insets = { left: 0, right: 0, top: 0, bottom: 0 }
	for (const card of cards) {
		const rect = card.rect
		const side = rect && sideOf(card.side, rect, view)
		if (!SIDES.includes(side) || !rect || rect.right - rect.left <= 0 || rect.bottom - rect.top <= 0) continue
		const covered = reach(rect, view)[side]
		insets[side] = Math.max(insets[side], covered)
	}
	const limit = { left: view.width, right: view.width, top: view.height, bottom: view.height }
	for (const side of SIDES) insets[side] = Math.round(Math.min(Math.max(0, insets[side]), limit[side] * MAX_SHARE))
	return insets
}

// A card along at least this share of a side is that side's edge for the markers (the sidebar).
const EDGE_SHARE = 0.6

/**
 * What the cards mean for the markers at the edge (PM, 2026-12-23): a card along most of a side
 * moves that edge inwards; a small one (the search, the zoom) does not, the markers pass beside it.
 * @returns {{insets: {left,right,top,bottom}, blocks: {left,right,top,bottom}[]}}  view px
 */
export function edgeCards(cards, view) {
	const along = []
	const blocks = []
	for (const { side, rect } of cards) {
		if (!rect || rect.right <= rect.left || rect.bottom <= rect.top) continue
		const at = sideOf(side, rect, view)
		const share = at === "left" || at === "right" ? (rect.bottom - rect.top) / view.height : (rect.right - rect.left) / view.width
		// A menu dragged onto the map has no side to move, however wide it is (a phone).
		if (at !== "free" && share >= EDGE_SHARE) along.push({ side: at, rect })
		else blocks.push({ left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom })
	}
	return { insets: insetsFrom(along, view), blocks }
}

/** The visible part of the view: the view minus the insets (none: the whole view). */
export function visibleRect(view, insets) {
	const i = insets || { left: 0, right: 0, top: 0, bottom: 0 }
	return { left: i.left, top: i.top, width: Math.max(0, view.width - i.left - i.right), height: Math.max(0, view.height - i.top - i.bottom) }
}
