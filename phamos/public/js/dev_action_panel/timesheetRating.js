// Value Add next to Percent Billable in the stop and break dialogs (#1744, parent #1031).
// Value Add is the person's own rating, preset 100. Percent Billable is what the customer is
// billed; it shows on every project (external people may bill internal projects too). The stop
// and break dialogs start at the project's preset (timesheet_utils.percent_billable_preset: the
// project's own value, else 100 for a customer project and 0 for phamos' own, #1896), or at 0
// when there is none.
// Both are whole numbers from 0 to 100, typed (#2407); Value Add also has Less / More buttons that
// change it by 10 (#2406). Kept free of DOM/frappe so it runs under vitest; the Desk forms
// (Timesheet Record, Project Action Panel) use it through timesheet_percent_field.bundle.js.

export const VALUE_ADD_DEFAULT = 100
export const PERCENT_BILLABLE_DEFAULT = 0 // same as timesheet_utils.DEFAULT_PERCENT_BILLABLE

// A typed percentage as a whole number, or null when it is not a whole number from 0 to 100
// (same rule as timesheet_utils.parse_percent).
export function parsePercent(value) {
	if (value === null || value === undefined || typeof value === "boolean") return null
	const text = String(value).trim()
	if (!text) return null
	const n = Number(text)
	return Number.isInteger(n) && n >= 0 && n <= 100 ? n : null
}

// One click on Less / More under Value Add (#2406): 10 points down or up, never below 0 or above 100.
// Five clicks on Less from 100 give 50. A value that is not a whole number 0–100 starts from 100.
export const PERCENT_NUDGE = 10
export function nudgePercent(value, direction) {
	const n = parsePercent(value)
	const from = n === null ? 100 : n
	return Math.min(100, Math.max(0, from + Math.sign(direction) * PERCENT_NUDGE))
}

// The server's preset ("100", "0", …) as a dialog value; 0 when missing or not a percentage.
export function percentBillablePreset(value) {
	const n = parsePercent(value)
	return n === null ? PERCENT_BILLABLE_DEFAULT : n
}

// The first of Value Add / Percent Billable that is not a whole number 0–100, for the dialog's
// message; null when both are fine.
export function invalidRating(valueAdd, percentBillable) {
	if (parsePercent(valueAdd) === null) return "Value Add must be a whole number from 0 to 100 %."
	if (parsePercent(percentBillable) === null) return "Percent Billable must be a whole number from 0 to 100 %."
	return null
}

export const VALUE_ADD_HELP =
	"How much of this time added value? Was I working the whole time? Would I pay for this work myself? Did I take breaks I didn't track? Was I distracted? Was I at my best?"

// Arguments for stop_timer / create_break_timesheet.
export function ratingArgs(valueAdd, percentBillable) {
	return { value_add: parsePercent(valueAdd), percent_billable: parsePercent(percentBillable) }
}
