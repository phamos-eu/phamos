// The ToDo piles in the personal spaces (#2498): the kinds, the boxes and their sizes, without Vue.

/** The sizes of the boxes, like the page sizes of a Desk list. Each has its own colour. */
export const SIZES = [20, 100, 500, 2000]
/** The piles, side by side like the columns of a kanban board. */
export const GROUPS = ["late", "today", "week", "other"]

/**
 * As few boxes as possible for this many ToDos: the small ones first, and one last box with what
 * remains. How many ToDos are in each.
 */
export function boxesFor(boxed) {
	let rest = boxed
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

/**
 * How far each sheet of a pile looks out below the next one, in px: as far as looks good for this
 * sheet, less when the highest pile would not fit into `room`.
 */
export function sheetStep(highest, sheetWidth, sheetHeight, room) {
	const nice = Math.max(2, sheetWidth / 16)
	return highest > 1 ? Math.max(1, Math.min(nice, (room - sheetHeight) / (highest - 1))) : nice
}

/** The user whose pile lies in a space: the owner of a personal space, else "". */
export function pileOwner(space) {
	return (space.space_type === "Personal" && space.owners?.[0]?.user) || ""
}
