// The order of chapters and milestones (#2552) without Vue, so Vitest covers it.

/** `items` with the one at `index` moved by `step` (-1 up, 1 down); unchanged at the ends. */
export function moved(items, index, step) {
	const target = index + step
	if (target < 0 || target >= items.length) return items
	const out = [...items]
	out.splice(target, 0, ...out.splice(index, 1))
	return out
}

/** Whether two lists hold their names in the same order. */
export function sameOrder(a, b) {
	return a.length === b.length && a.every((item, index) => item.name === b[index].name)
}
