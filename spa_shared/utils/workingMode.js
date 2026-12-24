// Working Mode in the timer dialogs (#2408, parent #2406): who someone worked with. The values
// are the enabled Working Mode records from get_timer_options, in their sort order.

// Server rows ({ name, description }) as picker options; `translate` is __().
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
export function presetWorkingMode(current, rows) {
	return current && (rows || []).some((row) => row && row.name === current) ? current : ""
}
