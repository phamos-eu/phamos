// Closed areas are walls (#2442): an area I may not enter comes from the server as `closed`, and my
// chip never steps into it. The server stops it at the edge too; this keeps the page in step.
import { contains } from "./ophiceShapes.js"

/** The chip at x, y (its top-left tile corner) stands in one of the walls. */
export function inWall(walls, x, y) {
	return walls.some((area) => contains(area, x + 0.5, y + 0.5))
}

/**
 * Where a step from `from` to `to` ends: `to` when it is outside every wall; else sliding along the
 * wall on one axis; else `from` (stopped at the edge). A chip that already stands inside a wall (it
 * closed while I was in it) may move freely: the server puts it outside.
 */
export function throughWalls(walls, from, to) {
	if (!walls.length || !inWall(walls, to.x, to.y) || inWall(walls, from.x, from.y)) return { x: to.x, y: to.y }
	if (!inWall(walls, to.x, from.y)) return { x: to.x, y: from.y }
	if (!inWall(walls, from.x, to.y)) return { x: from.x, y: to.y }
	return { x: from.x, y: from.y }
}
