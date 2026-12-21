// Spaces on the Ophice map (#2436): whole-tile rectangles of land.

/** The whole-tile rectangle between two points (in tiles), both tiles included, on the grid. */
export function tileRect(a, b, cols, rows) {
	const clampX = (v) => Math.max(0, Math.min(cols - 1, Math.floor(v)))
	const clampY = (v) => Math.max(0, Math.min(rows - 1, Math.floor(v)))
	const x1 = clampX(Math.min(a[0], b[0]))
	const y1 = clampY(Math.min(a[1], b[1]))
	const x2 = clampX(Math.max(a[0], b[0]))
	const y2 = clampY(Math.max(a[1], b[1]))
	return { x: x1, y: y1, width: x2 - x1 + 1, height: y2 - y1 + 1 }
}

/** The space a point (in tiles) lies in, or null. */
export function spaceAt(spaces, x, y) {
	return (spaces || []).find((s) => x >= s.x && x < s.x + s.width && y >= s.y && y < s.y + s.height) || null
}

/**
 * A space of the type's default size (`sizes`: {type: [width, height]}) with its top-left corner at
 * the clicked tile, moved back onto the grid where it would stick out.
 */
export function placeDefault(rect, type, sizes, cols, rows) {
	const [width, height] = (sizes || {})[type] || [rect.width || 1, rect.height || 1]
	const w = Math.min(width, cols)
	const h = Math.min(height, rows)
	return {
		x: Math.max(0, Math.min(cols - w, rect.x)),
		y: Math.max(0, Math.min(rows - h, rect.y)),
		width: w,
		height: h,
	}
}
