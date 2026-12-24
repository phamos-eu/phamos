// The ToDo piles in the personal spaces (#2498): what lies on a pile and in the boxes, without Vue.

/** At most this many ToDos lie on the four piles; the rest is in boxes. */
export const PILE = 99
/** The sizes of the boxes, like the page sizes of a Desk list. Each has its own colour. */
export const SIZES = [20, 100, 500, 2000]
/** The piles, side by side, as the server counts them. */
export const GROUPS = ["late", "today", "week", "other"]
// What is due now lies on the piles first: hundreds of old ToDos must not push it into the boxes.
const FIRST = ["today", "week", "late", "other"]

/**
 * The pile of one person.
 * @param {{late: number, today: number, week: number, other: number}} counts  their open ToDos
 * @returns {{total: number, columns: {key: string, count: number, all: number}[], boxes: number[]}}
 *   `count`: how many of the group lie on the pile, `all`: how many there are
 */
export function pileOf(counts) {
	let room = PILE
	const onPile = {}
	for (const key of FIRST) {
		onPile[key] = Math.min(room, counts[key])
		room -= onPile[key]
	}
	const total = GROUPS.reduce((sum, key) => sum + counts[key], 0)
	return { total, columns: GROUPS.map((key) => ({ key, count: onPile[key], all: counts[key] })), boxes: boxesFor(total) }
}

/**
 * As few boxes as possible for the ToDos that are not on the pile: the small ones first, and one
 * last box with what remains. How many ToDos are in each.
 */
export function boxesFor(total) {
	let rest = Math.max(0, total - PILE)
	const numbers = {}
	for (const size of [...SIZES].reverse()) {
		numbers[size] = Math.floor(rest / size)
		rest -= numbers[size] * size
	}
	const boxes = SIZES.flatMap((size) => Array(numbers[size]).fill(size))
	return rest ? [...boxes, rest] : boxes
}

/** The size a box counts as, for its colour: the smallest one that holds its ToDos. */
export const sizeOf = (count) => SIZES.find((size) => count <= size) || SIZES[SIZES.length - 1]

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

/** The user whose pile lies in a space: the owner of a personal space, else "". */
export function pileOwner(space) {
	return (space.space_type === "Personal" && space.owners?.[0]?.user) || ""
}
