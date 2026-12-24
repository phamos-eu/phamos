// My ToDo pile in my personal space (#2498): how the ToDos are laid out, without Vue.

/** At most this many ToDos lie on the pile; the rest waits in boxes. As PILE and BOX on the server. */
export const PILE = 99
/** A box up to this size spreads out its ToDos; a bigger one opens into boxes of the size before. */
export const BOX = 100
/** The sizes of the boxes, like the page sizes of a Desk list. Each has its own colour. */
export const SIZES = [20, 100, 500, 2000]
/** This many ToDos of a pile are readable sheets; the rest are thin edges below them. */
export const READABLE = 6
/** The piles, side by side. */
export const GROUPS = ["late", "today", "week", "other"]

/**
 * As few boxes as possible for the ToDos that are not on the pile, in the pile's order: the small
 * boxes first, then the bigger ones, and one last box with what remains.
 * @param {number} total  open ToDos, those on the pile included
 * @returns {{start: number, count: number}[]}  `start`: position of the box's first ToDo
 */
export function boxesFor(total) {
	let rest = Math.max(0, total - PILE)
	const numbers = {}
	for (const size of [...SIZES].reverse()) {
		numbers[size] = Math.floor(rest / size)
		rest -= numbers[size] * size
	}
	const counts = SIZES.flatMap((size) => Array(numbers[size]).fill(size))
	if (rest) counts.push(rest)
	let start = PILE
	return counts.map((count) => {
		const box = { start, count }
		start += count
		return box
	})
}

/** The size a box counts as, for its colour: the smallest one that holds its ToDos. */
export const sizeOf = (count) => SIZES.find((size) => count <= size) || SIZES[SIZES.length - 1]

/** The boxes inside a bigger box, or null for one that spreads out its ToDos. */
export function splitBox({ start, count }) {
	if (count <= BOX) return null
	const size = [...SIZES].reverse().find((s) => s < count)
	return Array.from({ length: Math.ceil(count / size) }, (_, i) => ({ start: start + i * size, count: Math.min(size, count - i * size) }))
}

/**
 * The columns to draw: the four piles, or the ToDos of a box in four equal parts. What I took on an
 * earlier visit lies on top of its pile and does not use up the readable sheets.
 */
export function pileColumns(rows, inBox) {
	if (inBox) {
		const each = Math.ceil(rows.length / GROUPS.length) || 1
		return GROUPS.map((key, i) => column(key, rows.slice(i * each, (i + 1) * each)))
	}
	return GROUPS.map((key) => column(key, rows.filter((row) => row.group === key)))
}

function column(key, rows) {
	const taken = rows.filter((row) => row.taken)
	const waiting = rows.filter((row) => !row.taken)
	return { key, sheets: [...taken, ...waiting.slice(0, READABLE)], edges: waiting.slice(READABLE) }
}

const SHEET_MIN = 13
const EDGE_MAX = 3
const EDGE_MIN = 1

/**
 * The height of a sheet and of an edge (px), so that the highest column fits into `height`: first
 * the edges get thinner, then the sheets lower.
 */
export function pileHeights(columns, height, wanted) {
	const room = (sheet) => Math.min(...columns.map(({ sheets, edges }) => (edges.length ? (height - sheets.length * sheet) / edges.length : Infinity)))
	const most = Math.max(1, ...columns.map(({ sheets }) => sheets.length))
	let sheet = Math.min(wanted, height / most)
	while (sheet > SHEET_MIN && room(sheet) < EDGE_MIN) sheet -= 1
	sheet = Math.max(SHEET_MIN, Math.floor(sheet))
	const edge = room(sheet)
	return { sheet, edge: Math.max(0.5, Math.min(EDGE_MAX, edge)) }
}

/** Which of `count` edges lies at `y` in a box from `top` with `height` (px on the screen). */
export function edgeAt(y, top, height, count) {
	if (!count || !(height > 0)) return -1
	return Math.max(0, Math.min(count - 1, Math.floor(((y - top) / height) * count)))
}

/** The personal space of `user`, or null. */
export function mySpaceOf(spaces, user) {
	return (user && (spaces || []).find((s) => s.space_type === "Personal" && (s.owners || []).some((o) => o.user === user))) || null
}

/** The spread-out piles are at least this big (px), also where the space is smaller on the screen. */
export const OPEN_MIN = { width: 600, height: 340 }

/**
 * Where the piles lie on the map (px from the grid's corner): in the space, and while they are
 * spread out at least OPEN_MIN big, around the space's middle and inside the grid.
 * @param {{x, y, width, height}} space  in tiles
 * @param {{cols, rows}} grid
 * @param {number} viewWidth  the map's width on the screen (px): never wider than that
 */
export function pileFrame(space, tile, open, grid, viewWidth) {
	const own = { left: space.x * tile, top: space.y * tile, width: space.width * tile, height: space.height * tile }
	const width = Math.max(own.width, open ? Math.min(OPEN_MIN.width, (viewWidth || OPEN_MIN.width) - 24) : 0)
	const height = Math.max(own.height, open ? OPEN_MIN.height : 0)
	if (width === own.width && height === own.height) return { ...own, spread: false }
	const inside = (from, size, all) => Math.max(0, Math.min(from, all - size))
	return {
		left: inside(own.left + (own.width - width) / 2, width, grid.cols * tile),
		top: inside(own.top + (own.height - height) / 2, height, grid.rows * tile),
		width,
		height,
		spread: true,
	}
}

/** In how many lines boxes of these widths lie in `width` px, with `gap` px between them. */
export function boxLines(widths, width, gap) {
	let lines = widths.length ? 1 : 0
	let used = 0
	for (const w of widths) {
		if (used && used + gap + w > width) {
			lines += 1
			used = 0
		}
		used += (used ? gap : 0) + w
	}
	return lines
}
