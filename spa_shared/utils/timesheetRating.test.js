// Run with `yarn test:spa` (vitest globals, see personal_frontend/vitest.config.js).
import { billablePreset, invalidRating, normalizeSteps, parsePercent, VALUE_ADD_DEFAULT } from "./timesheetRating.js"

// Value Add next to Percent Billable in the Personal Cockpit dialogs (#1743, parent #1031), typed
// as whole numbers with the steps from Phamos Settings (#2407).
describe("timesheet rating", () => {
	it("presets Value Add to 100", () => {
		expect(VALUE_ADD_DEFAULT).toBe(100)
	})

	it("takes any whole number from 0 to 100", () => {
		expect(parsePercent("35")).toBe(35)
		expect(parsePercent(0)).toBe(0)
		for (const value of ["", null, "12.5", "101", "-1", "abc"]) expect(parsePercent(value)).toBe(null)
	})

	it("uses the configured steps, the default steps when there are none", () => {
		expect(normalizeSteps([30, 10, 20, 10])).toEqual([10, 20, 30])
		expect(normalizeSteps(undefined)).toEqual([0, 25, 50, 75, 100])
	})

	it("presets Percent Billable from the project, 100 when it has none", () => {
		expect(billablePreset("50")).toBe(50)
		expect(billablePreset("0")).toBe(0)
		expect(billablePreset(0)).toBe(0)
		expect(billablePreset("")).toBe(100)
		expect(billablePreset(null)).toBe(100)
	})

	it("names the first field that is not a whole number 0–100", () => {
		expect(invalidRating(100, 35)).toBe(null)
		expect(invalidRating("abc", 35)).toMatch(/^Value Add/)
		expect(invalidRating(100, "")).toMatch(/^Percent Billable/)
	})
})
