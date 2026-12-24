/**
 * Runs `send` one call after the other, in the order they were asked for: two saves on their way at
 * the same time could arrive the other way round, and the older one would win.
 */
export function inOrder(send) {
	let last = Promise.resolve()
	return (...args) => {
		const mine = last.then(() => send(...args))
		last = mine.catch(() => {})
		return mine
	}
}
