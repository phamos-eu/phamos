// Value Add next to Percent Billable in the timer dialogs (#1743, parent #1031).
// Value Add is the person's own rating, preset 100. Percent Billable is what the customer is
// billed; it shows on every project and is preset from the project, 100 when the project has none.
// Both are whole numbers from 0 to 100, typed or picked from the step buttons in Phamos Settings
// (#2407; timesheet_utils.get_percent_steps). Same rules as phamos/public/js/dev_action_panel/timesheetRating.js.

export const DEFAULT_PERCENT_STEPS = [0, 25, 50, 75, 100] // same as timesheet_utils.DEFAULT_PERCENT_STEPS
export const VALUE_ADD_DEFAULT = 100
export const STEPS_METHOD = "phamos.phamos.timesheet_utils.get_percent_steps"
export const VALUE_ADD_HELP =
	"How much of this time added value? Was I working the whole time? Would I pay for this work myself? Did I take breaks I didn't track? Was I distracted? Was I at my best?"

// A typed percentage as a whole number, or null when it is not a whole number from 0 to 100
// (same rule as timesheet_utils.parse_percent).
export function parsePercent(value) {
	if (value === null || value === undefined || typeof value === "boolean") return null
	const text = String(value).trim()
	if (!text) return null
	const n = Number(text)
	return Number.isInteger(n) && n >= 0 && n <= 100 ? n : null
}

// The steps from the server, ascending and each once; the default steps when none are usable.
export function normalizeSteps(steps) {
	const valid = [...new Set((Array.isArray(steps) ? steps : []).map(parsePercent).filter((n) => n !== null))]
	return valid.length ? valid.sort((a, b) => a - b) : [...DEFAULT_PERCENT_STEPS]
}

// The project's preset ("50", 0, …) as a number; 100 when the project has none.
export function billablePreset(projectValue) {
	const n = parsePercent(projectValue)
	return n === null ? 100 : n
}

// The first of Value Add / Percent Billable that is not a whole number 0–100, as an untranslated
// message; null when both are fine.
export function invalidRating(valueAdd, percentBillable) {
	if (parsePercent(valueAdd) === null) return "Value Add must be a whole number from 0 to 100 %."
	if (parsePercent(percentBillable) === null) return "Percent Billable must be a whole number from 0 to 100 %."
	return null
}
