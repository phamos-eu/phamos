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
