// Other chips are no obstacle (#2356): my chip walks over them. Only where it comes to rest it
// must not cover someone, so a stop (or a jump's landing) on top of a chip slides on a little.

/** True when a chip standing at `spot` covers an online chip in `others`. */
export function covers(others, spot, minDistance) {
	return (others || []).some((o) => !o.offline && Math.hypot(o.x - spot.x, o.y - spot.y) < minDistance)
}

/**
 * Where a chip that stopped at `spot` comes to rest: a little further along `dir` until it covers
 * nobody, at most `maxTiles`, kept on the grid (0 … cols − 1, 0 … rows − 1). A spot that covers
 * nobody stays as it is; with no free room within `maxTiles` it ends at the last try.
 * `keep(next)` may refuse a step (e.g. one out of the meeting space the chip stopped in): the
 * slide ends there, so a stop in a crowded space never carries the chip out of it.
 */
export function slideOff(spot, dir, others, minDistance, { cols, rows, maxTiles = 3, step = 0.1, keep = () => true }) {
	const length = Math.hypot(dir?.[0] || 0, dir?.[1] || 0)
	const [dx, dy] = length ? [dir[0] / length, dir[1] / length] : [1, 0]
	let { x, y } = spot
	for (let moved = 0; moved < maxTiles && covers(others, { x, y }, minDistance); moved += step) {
		const next = { x: Math.max(0, Math.min(cols - 1, x + dx * step)), y: Math.max(0, Math.min(rows - 1, y + dy * step)) }
		if (!keep(next)) break
		x = next.x
		y = next.y
	}
	return { x, y }
}
