// The numbers of the page "Estimating" (#2571), apart from the page so they can be tested.

const filled = (value) => value !== "" && value != null

/** What is wrong with a typed line: "half" (one number missing), "order" (conservative below optimistic) or "". */
export function lineProblem({ from, to }) {
	if (filled(from) !== filled(to)) return "half"
	if (filled(from) && Number(to) < Number(from)) return "order"
	return ""
}

/** {from, to, skipped}: the sums while typing, and how many lines are still empty. */
export function totals(typed) {
	const sum = (key) => typed.reduce((total, line) => total + (Number(line[key]) || 0), 0)
	return { from: sum("from"), to: sum("to"), skipped: typed.filter((line) => !filled(line.from) && !filled(line.to)).length }
}

/** Where the real hours are, next to the own range: "inside", "below" or "above"; "" when they can't be compared. */
export function comparison({ complete, real_hours: real, hours_from: from, hours_to: to }) {
	if (!complete || real == null) return ""
	if (real < from) return "below"
	return real > to ? "above" : "inside"
}
