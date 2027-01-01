// Hour estimates and hours spent of chapters and milestones (#2553), without Vue or the DOM.

/** Hours as people read them: 12, 12.5; at most one decimal. */
export function formatHours(hours) {
	return String(Math.round((Number(hours) || 0) * 10) / 10)
}

/** "40–60 h"; "60 h" when both figures are the same, "0–60 h" without a lower one, "" without an estimate. */
export function estimateLabel({ estimate_from: from, estimate_to: to } = {}) {
	if (!to) return ""
	return Number(from) === Number(to) ? `${formatHours(to)} h` : `${formatHours(from)}–${formatHours(to)} h`
}

/** Hours spent in percent of the upper figure; null without an estimate. */
export function usedShare({ estimate_to: to, hours_spent: spent } = {}) {
	return to ? Math.round((100 * (spent || 0)) / to) : null
}

/** More hours spent than the upper figure. */
export function isOver({ estimate_to: to, hours_spent: spent } = {}) {
	return Boolean(to) && (spent || 0) > to
}

/**
 * The estimate in the proposal dialog: `values` to propose when it differs from the chapter's,
 * or `error` (a text for `translate`) when it can't be proposed.
 */
export function estimateToPropose(bar, form) {
	const from = Number(form.estimate_from) || 0
	const to = Number(form.estimate_to) || 0
	if (from === (Number(bar.estimate_from) || 0) && to === (Number(bar.estimate_to) || 0)) return {}
	if (!to) return { error: "Enter the upper figure of the estimate." }
	if (from > to) return { error: "Estimate To must not be lower than Estimate From." }
	return { values: { estimate_from: from, estimate_to: to } }
}
