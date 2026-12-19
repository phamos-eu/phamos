import { presetWorkingMode, workingModeOptions } from "./workingMode.js"

// Working Mode in the Personal Cockpit timer dialogs (#2408).
describe("workingMode", () => {
	const rows = [
		{ name: "Working Alone", description: "Solo" },
		{ name: "Working in the Team", description: null },
	]

	it("keeps the server's order and translates labels and hints", () => {
		const options = workingModeOptions(rows, (text) => `de:${text}`)
		expect(options).toEqual([
			{ value: "Working Alone", label: "de:Working Alone", description: "de:Solo" },
			{ value: "Working in the Team", label: "de:Working in the Team", description: "" },
		])
	})

	it("skips empty rows and copes with no data", () => {
		expect(workingModeOptions([null, { name: "" }])).toEqual([])
		expect(workingModeOptions(undefined)).toEqual([])
	})

	it("presets only a mode that is still offered", () => {
		expect(presetWorkingMode("Working Alone", rows)).toBe("Working Alone")
		expect(presetWorkingMode("Working with Team", rows)).toBe("")
		expect(presetWorkingMode(null, rows)).toBe("")
	})
})
