// The guest's visit (#2450): what the header says about the time left.

/**
 * The time a visit still lasts, short: "11 h 40 min", "40 min", "1 min". Whole minutes, rounded
 * up, so it never says 0 while the visit is still on. "" without a number.
 */
export function visitLeft(seconds) {
	const value = Number(seconds)
	if (!Number.isFinite(value) || value < 0) return ""
	const minutes = Math.max(1, Math.ceil(value / 60))
	const hours = Math.floor(minutes / 60)
	const rest = minutes % 60
	if (!hours) return `${rest} min`
	return rest ? `${hours} h ${rest} min` : `${hours} h`
}
