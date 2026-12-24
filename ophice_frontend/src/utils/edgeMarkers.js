// Where the markers for people off the visible map sit (PM, 2026-12-23): on the line from my own
// chip to them, so they show the way from where I stand, not from the middle of the window.

/** From the middle of a full-size marker to the edge, in px: its face and its arrow just fit. */
export const EDGE_MARGIN = 30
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

/** Where the line to someone off the visible part leaves it, EDGE_MARGIN inside the edge (view px). */
export function edgeSpot(part, origin, at) {
	const dx = at.x - origin.x
	const dy = at.y - origin.y
	const reach = Math.min(
		share(dx, origin.x - part.left, part.left + part.width - origin.x),
		share(dy, origin.y - part.top, part.top + part.height - origin.y)
	)
	return { x: origin.x + dx * reach, y: origin.y + dy * reach }
}

/** How much of the way `delta` fits before the edge on its side; `before`/`after`: the room there. */
function share(delta, before, after) {
	if (!delta) return Infinity
	return Math.max(0, (delta > 0 ? after : before) - EDGE_MARGIN) / Math.abs(delta)
}

// Half a full-size marker with its ring, in px.
const MARKER_RADIUS = 20
// Markers next to each other may overlap a little: this share of their size stays free.
const SPACING = 0.8

/**
 * The markers side by side along the edge: each as near as possible to its own spot, neighbours
 * overlapping only slightly, none under a small card. The way along the edge runs clockwise from
 * the top left corner and leaves out the parts the cards cover, so a row of markers goes on behind
 * a card and around a corner.
 * @param {{spot: {x,y}, at: {x,y}, scale: number}[]} markers  spot: from edgeSpot, at: the person
 * @param {{left,right,top,bottom}[]} blocks  small cards at the edge, view px
 * @returns {{x:number, y:number, angle:number}[]}  view px and degrees (0: right, 90: down), same order
 */
export function lineUpAtEdge(part, markers, blocks = []) {
	const ring = ringOf(part)
	const free = freeStretches(ring, blocks)
	const length = free.reduce((sum, f) => sum + f.to - f.from, 0)
	if (!markers.length || !length) return markers.map(({ spot, at }) => ({ ...spot, angle: angleTo(spot, at) }))
	const wished = markers.map(({ spot }) => ring.along(spot))
	const row = spread(
		wished.map((s) => toFree(free, s)),
		markers.map((m) => MARKER_RADIUS * m.scale),
		length
	)
	return markers.map(({ at, scale }, i) => {
		const spot = ring.spot(fromFree(free, row[i], length, wished[i], ring.length), EDGE_MARGIN * scale)
		return { ...spot, angle: angleTo(spot, at) }
	})
}

function angleTo(from, at) {
	return (Math.atan2(at.y - from.y, at.x - from.x) * 180) / Math.PI
}

/** The way along the edge, EDGE_MARGIN inside it: px from the top left corner, clockwise. */
function ringOf(part) {
	const left = part.left + EDGE_MARGIN
	const top = part.top + EDGE_MARGIN
	const width = Math.max(0, part.width - 2 * EDGE_MARGIN)
	const height = Math.max(0, part.height - 2 * EDGE_MARGIN)
	const right = left + width
	const bottom = top + height
	const length = 2 * (width + height)
	return {
		left,
		right,
		top,
		bottom,
		width,
		height,
		length,
		along({ x, y }) {
			const sides = [
				[Math.abs(y - top), x - left],
				[Math.abs(x - right), width + y - top],
				[Math.abs(y - bottom), width + height + right - x],
				[Math.abs(x - left), 2 * width + height + bottom - y],
			]
			return sides.reduce((best, side) => (side[0] < best[0] ? side : best))[1]
		},
		/** The point there, moved out to `margin` from the edge: a smaller marker sits closer to it. */
		spot(s, margin) {
			const out = EDGE_MARGIN - margin
			if (s <= width) return { x: left + s, y: top - out }
			if (s <= width + height) return { x: right + out, y: top + s - width }
			if (s <= 2 * width + height) return { x: right - (s - width - height), y: bottom + out }
			return { x: left - out, y: bottom - (s - 2 * width - height) }
		},
	}
}

/** The stretches of the ring no card covers; all of it when nothing would be left. */
function freeStretches(ring, blocks) {
	const { left, right, top, bottom, width, height, length } = ring
	const covered = []
	const cover = (start, size, from, to) => {
		const [a, b] = [Math.max(0, from), Math.min(size, to)]
		if (b > a) covered.push([start + a, start + b])
	}
	for (const block of blocks) {
		const b = { left: block.left - EDGE_MARGIN, right: block.right + EDGE_MARGIN, top: block.top - EDGE_MARGIN, bottom: block.bottom + EDGE_MARGIN }
		if (b.top < top && b.bottom > top) cover(0, width, b.left - left, b.right - left)
		if (b.left < right && b.right > right) cover(width, height, b.top - top, b.bottom - top)
		if (b.top < bottom && b.bottom > bottom) cover(width + height, width, right - b.right, right - b.left)
		if (b.left < left && b.right > left) cover(2 * width + height, height, bottom - b.bottom, bottom - b.top)
	}
	covered.sort((a, b) => a[0] - b[0])
	const free = []
	let at = 0
	for (const [from, to] of covered) {
		if (from > at) free.push({ from: at, to: from })
		at = Math.max(at, to)
	}
	if (at < length) free.push({ from: at, to: length })
	return free.length ? free : [{ from: 0, to: length }]
}

/** px along the ring → px along its free stretches; under a card: where the card interrupts them. */
function toFree(free, s) {
	return free.reduce((sum, f) => sum + Math.max(0, Math.min(s, f.to) - f.from), 0)
}

/** And back; exactly at a card there are two ways: the end nearer to where the marker wanted to be. */
function fromFree(free, u, length, wished, ringLength) {
	const target = ((u % length) + length) % length
	let best = null
	let before = 0
	for (const f of free) {
		const size = f.to - f.from
		for (const t of [target, target + length]) {
			const into = t - before
			if (into < -0.001 || into > size + 0.001) continue
			const s = f.from + Math.max(0, Math.min(size, into))
			const direct = Math.abs(s - wished)
			const away = Math.min(direct, ringLength - direct)
			if (!best || away < best.away) best = { s, away }
		}
		before += size
	}
	return best.s
}

/**
 * Positions on a closed way of that length, as near as possible to the wished ones (least squares)
 * with room for each marker. Neighbours that would meet move apart evenly, so the row glides along
 * while I walk instead of jumping.
 */
function spread(wished, radii, length) {
	const order = wished.map((_, i) => i).sort((a, b) => wished[a] - wished[b] || a - b)
	const n = order.length
	// Cut the closed way open in the widest gap: nobody there has to make room.
	const gapBefore = (k) => (k ? wished[order[k]] - wished[order[k - 1]] : wished[order[0]] + length - wished[order[n - 1]])
	let cut = 0
	for (let k = 1; k < n; k++) if (gapBefore(k) > gapBefore(cut)) cut = k
	const start = wished[order[cut]] - gapBefore(cut) / 2
	const row = order.map((_, k) => order[(cut + k) % n])
	const wants = row.map((i, k) => wished[i] + (cut + k >= n ? length : 0))
	const steps = row.map((i, k) => (k ? (radii[i] + radii[row[k - 1]]) * SPACING : 0))
	// More markers than room: they overlap more.
	const needed = steps.reduce((sum, step) => sum + step, 0) + (radii[row[0]] + radii[row[n - 1]]) * SPACING
	const squeeze = Math.min(1, length / needed)
	let sum = 0
	const offsets = steps.map((step) => (sum += step * squeeze))
	// Markers that push each other form a block around the middle of their wishes.
	const blocks = []
	wants.forEach((want, k) => {
		blocks.push({ mean: want - offsets[k], count: 1 })
		while (blocks.length > 1 && blocks.at(-2).mean > blocks.at(-1).mean) {
			const b = blocks.pop()
			const a = blocks.pop()
			blocks.push({ mean: (a.mean * a.count + b.mean * b.count) / (a.count + b.count), count: a.count + b.count })
		}
	})
	const last = start + length - sum
	const placed = new Array(n)
	let k = 0
	for (const block of blocks) {
		for (let j = 0; j < block.count; j++, k++) placed[row[k]] = Math.max(start, Math.min(last, block.mean)) + offsets[k]
	}
	return placed
}

/**
 * Which marker lies on top where they overlap, as a z-index from 1 up: the nearest, and the picked
 * above all others. A number instead of another order of the markers: moving a button in the page
 * would take the keyboard focus off it.
 * @param {{far:number, picked?:boolean}[]} markers
 * @returns {number[]} one per marker, in the given order
 */
export function stackAtEdge(markers) {
	const levels = new Array(markers.length)
	markers
		.map((_, i) => i)
		.sort((a, b) => Number(markers[a].picked || false) - Number(markers[b].picked || false) || markers[b].far - markers[a].far)
		.forEach((i, rank) => (levels[i] = rank + 1))
	return levels
}
