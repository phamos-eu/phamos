// The Ophice map's camera and image placement (#2089): pure maths, no DOM, so it can be tested.
// Map units are grid tiles; screen units are px. The walkable grid always spans (0,0)-(cols,rows).

// Zoom 1 is the standard view (the big map: its height fills the window). The big map may zoom
// out further, until the whole world fits (#2431): that minimum is computed, see fitZoom.
export const ZOOM_MIN = 1
export const ZOOM_MAX = 3
// The lowest zoom a browser keeps remembered, whatever the window; the camera clamps it further.
export const ZOOM_FLOOR = 0.05
// Below this tile size, once zoomed out past the standard view, the map draws the middle level of
// detail (#2421 Decision 3): dots, outlines and names. Tuned with the load test (#2430).
export const DETAIL_TILE_PX = 24
// Below this tile size the map draws the far level (#2433): one tile per space, no areas or chips.
export const FAR_TILE_PX = 10
// Past the edge the map follows the hand with resistance, at most this far (px).
export const RUBBER_MAX = 80
export const RUBBER_FACTOR = 0.35

// My own chip is this much bigger than everyone else's, at every zoom (PM, 2026-12-23): I find
// myself at a glance. The ring around it still fits the conversation circle (2 tiles, #2056),
// which is the same for everyone.
export const MY_CHIP_FACTOR = 1.4

// Tiles are whole 1/64 px: browsers lay boxes out in these steps, so a tile, and a chip placed in
// tiles (`atTile`), is drawn exactly where the map puts it, also 100 tiles from the corner.
export const TILE_STEPS = 64

/**
 * The transform that puts a box `span` tiles wide and high at (x, y), in tiles. In percent of the
 * box, not in px: when the map zooms, only the box's size changes and the chip is in place at once.
 * A chip that glides to where it moved (a CSS transition on `transform`) then glides only when it
 * walks; in px every zoom step started a glide, and the chips trailed behind the map.
 */
export function atTile(x, y, span = 1) {
	return `translate(${(x / span) * 100}%, ${(y / span) * 100}%)`
}

/** The width of a chip's avatar on a tile of `tile` px; `mine`: my own chip. */
export function chipPx(tile, mine = false) {
	return tile * 0.8 * (mine ? MY_CHIP_FACTOR : 1)
}

/** The same at the middle level of detail (#2431): a dot, at least 6 px for the others. */
export function dotPx(tile, mine = false) {
	return Math.max(6, tile * 0.55) * (mine ? MY_CHIP_FACTOR : 1)
}

/** The same on the mini map (#2074): a dot, at least 7 px for the others. */
export function miniChipPx(tile, mine = false) {
	return Math.max(7, tile * 0.9) * (mine ? MY_CHIP_FACTOR : 1)
}

/** Half-tile steps, as the spaces use (#2067). */
export function snapHalf(value) {
	return Math.round(value * 2) / 2
}

export function clampZoom(zoom, min = ZOOM_MIN) {
	return Math.max(min, Math.min(ZOOM_MAX, Number(zoom) || 1))
}

/**
 * The zoom at which the whole map (canvas, w × h tiles) fits the view with `pad` px around it,
 * when zoom 1 draws a tile of `baseTile` px; never above `max` (#2431). Rounded down to 1/100, so
 * the map at that zoom really fits.
 */
export function fitZoom(viewWidth, viewHeight, canvasWidth, canvasHeight, baseTile, pad = 0, max = ZOOM_MIN) {
	if (!viewWidth || !viewHeight || !canvasWidth || !canvasHeight || !baseTile) return max
	const fit = Math.min((viewWidth - 2 * pad) / (canvasWidth * baseTile), (viewHeight - 2 * pad) / (canvasHeight * baseTile))
	return Math.max(ZOOM_FLOOR, Math.min(max, Math.floor(fit * 100) / 100))
}

/**
 * How much the map draws (#2431): "close" (everything, as before) or "middle" (chips as dots,
 * spaces as outlines with their names; no flags, bubbles or notices). Only past the standard view:
 * a window that shows today's map with small tiles keeps it as it was.
 */
export function detailLevel(tile, zoom) {
	// In whole percents, as the zoom is shown: "100 %" is always the standard view.
	if (!(Math.round(zoom * 100) < ZOOM_MIN * 100 && tile > 0)) return "close"
	if (tile < FAR_TILE_PX) return "far"
	return tile < DETAIL_TILE_PX ? "middle" : "close"
}

/**
 * The spaces that draw their own background image (#2433): every space with one, except the
 * Office, which shows the map's own background as placed by map editors. The rest shows the floor
 * pattern.
 */
export function spaceImages(spaces) {
	return (spaces || []).filter((s) => s.background_image && s.space_type !== "Office")
}

/** The largest whole-px tile that fits the whole grid into a box, with a padding around it. */
export function fitTile(width, height, cols, rows, pad = 16, min = 4) {
	if (!width || !height || !cols || !rows) return 0
	return Math.max(min, Math.floor(Math.min((width - 2 * pad) / cols, (height - 2 * pad) / rows)))
}

/**
 * The tile that makes the whole map (canvas rows) exactly as tall as the view, rounded up to the
 * next 1/64 px so no dark line is left at the bottom: the map always fills top to bottom.
 */
export function fillHeightTile(height, rows, min = 4) {
	if (!height || !rows) return 0
	return Math.max(min, Math.ceil((height / rows) * TILE_STEPS) / TILE_STEPS)
}

/** An image of this ratio covering the grid, centred: { left, top, width, height } in tiles. */
export function coverPlacement(ratio, cols, rows) {
	const r = ratio > 0 ? ratio : cols / rows
	if (r >= cols / rows) {
		const height = rows
		const width = height * r
		return { left: (cols - width) / 2, top: 0, width, height }
	}
	const width = cols
	const height = width / r
	return { left: 0, top: (rows - height) / 2, width, height }
}

/** Where the background lies, in tiles: covering the grid ("fit"), or as placed in edit mode. */
export function imagePlacement(layout, ratio, cols, rows) {
	if (!layout || layout.fit) return coverPlacement(ratio, cols, rows)
	const r = ratio > 0 ? ratio : cols / rows
	const width = Number(layout.width) || cols
	return { left: Number(layout.left) || 0, top: Number(layout.top) || 0, width, height: width / r }
}

/** The whole map: the grid and the image together (the image may reach beyond the grid). */
export function canvasRect(cols, rows, image) {
	if (!image) return { x: 0, y: 0, w: cols, h: rows }
	const x = Math.min(0, image.left)
	const y = Math.min(0, image.top)
	const right = Math.max(cols, image.left + image.width)
	const bottom = Math.max(rows, image.top + image.height)
	return { x, y, w: right - x, h: bottom - y }
}

/** The pan range on one axis: content smaller than the view stays centred. */
export function panBounds(view, content, pad = 16) {
	if (content + 2 * pad <= view) {
		const centre = (view - content) / 2
		return { min: centre, max: centre }
	}
	return { min: view - content - pad, max: pad }
}

export function clamp(value, bounds) {
	return Math.max(bounds.min, Math.min(bounds.max, value))
}

/** How far the map shows past the edge for `over` px of hand movement beyond it: the bounce. */
export function rubber(over, max = RUBBER_MAX, factor = RUBBER_FACTOR) {
	if (!over) return 0
	return Math.sign(over) * Math.min(max, Math.abs(over) * factor)
}

/** The pan that keeps the map point under `point` (px in the view) still while the tile changes. */
export function zoomAround(pan, oldTile, newTile, point) {
	const world = (point - pan) / oldTile
	return point - world * newTile
}

/**
 * The pan that keeps `target` (px in the view) at least `margin` px inside the view, moving as
 * little as possible: the camera follows my chip.
 */
export function follow(pan, target, view, margin) {
	if (target < margin) return pan + (margin - target)
	if (target > view - margin) return pan - (target - (view - margin))
	return pan
}

/** True when a label's text is cut off (truncated with an ellipsis), so its full text is worth showing (#2096). */
export function isCutOff(element) {
	return Boolean(element) && element.scrollWidth > element.clientWidth + 1
}
