// Working Mode in the timer dialogs of the Dev and Sales Action Panels (#2408, parent #2406):
// who someone worked with. The values are the enabled Working Mode records, in their sort
// order; they replace the hard-coded list that used to be sent as Activity Type.
// Kept free of DOM/Vue so it runs under vitest.

export const WORKING_MODES_METHOD = "phamos.phamos.doctype.working_mode.working_mode.get_working_modes"

// Server rows ({ name, description }) as picker options; `translate` is Frappe's __().
export function workingModeOptions(rows, translate = (text) => text) {
	return (rows || [])
		.filter((row) => row && row.name)
		.map((row) => ({
			value: row.name,
			label: translate(row.name),
			description: row.description ? translate(row.description) : "",
		}))
}

// The mode to show as picked: the record's own one if it is still offered, else none.
export function presetWorkingMode(current, options) {
	return current && (options || []).some((option) => option.value === current) ? current : ""
}

let pending = null

// One request per page load, shared by every dialog; a failed or empty answer is asked again next time.
export function loadWorkingModes(call = (args) => frappe.call(args)) {
	if (!pending) {
		pending = Promise.resolve(call({ method: WORKING_MODES_METHOD }))
			.then((response) => {
				const rows = response?.message || []
				if (!rows.length) pending = null
				return rows
			})
			.catch((error) => {
				pending = null
				throw error
			})
	}
	return pending
}

export function resetWorkingModesCache() {
	pending = null
}
