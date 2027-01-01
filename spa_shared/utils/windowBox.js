// Resizing a floating window by its edges and corners (WindowEdges.vue).

export const EDGES = ["n", "s", "e", "w", "ne", "nw", "se", "sw"]

/**
 * The box after dragging `edge` by dx, dy: the opposite side stays where it is, also at the
 * smallest size.
 *
 * @param {{left: number, top: number, width: number, height: number}} box where the drag began
 * @param {string} edge one of EDGES
 * @param {{width: number, height: number}} min
 */
export function resizedBox(box, edge, dx, dy, min) {
	let { left, top, width, height } = box
	if (edge.includes("e")) width = Math.max(min.width, box.width + dx)
	if (edge.includes("s")) height = Math.max(min.height, box.height + dy)
	if (edge.includes("w")) {
		width = Math.max(min.width, box.width - dx)
		left = box.left + box.width - width
	}
	if (edge.includes("n")) {
		height = Math.max(min.height, box.height - dy)
		top = box.top + box.height - height
	}
	return { left, top, width, height }
}

/**
 * The new size after dragging `edge` of a frame that stays centered in its room: both sides move,
 * so the size changes by twice the way of the pointer and the dragged edge stays under it. Only
 * the directions the edge changes are returned. A frame as large as its room is "full" there, so
 * it also fills a larger room later.
 *
 * @param {{width: number, height: number}} size where the drag began
 * @param {string} edge one of EDGES
 * @param {{width: number, height: number}} min
 * @param {{width: number, height: number}} room
 * @returns {{width?: number|"full", height?: number|"full"}}
 */
export function centeredSize(size, edge, dx, dy, min, room) {
	const fit = (value, direction) =>
		value >= room[direction] ? "full" : Math.min(room[direction], Math.max(min[direction], value))
	const changed = {}
	if (edge.includes("e")) changed.width = fit(size.width + 2 * dx, "width")
	if (edge.includes("w")) changed.width = fit(size.width - 2 * dx, "width")
	if (edge.includes("s")) changed.height = fit(size.height + 2 * dy, "height")
	if (edge.includes("n")) changed.height = fit(size.height - 2 * dy, "height")
	return changed
}
