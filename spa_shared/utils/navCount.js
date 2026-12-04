// The small count next to a sidebar entry (#2242): what waits there for the viewer.

/** The text of the count pill, or null when there is nothing to show. */
export function navCount(count) {
	const n = Number(count)
	if (!Number.isFinite(n) || n <= 0) return null
	return n > 99 ? "99+" : String(Math.floor(n))
}
