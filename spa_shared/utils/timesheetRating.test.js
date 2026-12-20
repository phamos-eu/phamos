// Run with `yarn test:spa` (vitest globals, see personal_frontend/vitest.config.js).
import { billablePreset, invalidRating, nudgePercent, parsePercent, VALUE_ADD_DEFAULT } from "./timesheetRating.js"

// Value Add next to Percent Billable in the Personal Cockpit dialogs (#1743, parent #1031), typed
// as whole numbers (#2407), Value Add with Less / More by 10 (#2406).
describe("timesheet rating", () => {
	it("presets Value Add to 100", () => {
		expect(VALUE_ADD_DEFAULT).toBe(100)
	})

	it("takes any whole number from 0 to 100", () => {
		expect(parsePercent("35")).toBe(35)
		expect(parsePercent(0)).toBe(0)
		for (const value of ["", null, "12.5", "101", "-1", "abc"]) expect(parsePercent(value)).toBe(null)
	})

	it("Less / More change by 10 within 0 to 100", () => {
		let value = 100
		for (let i = 0; i < 5; i++) value = nudgePercent(value, -1)
		expect(value).toBe(50)
		expect(nudgePercent(35, -1)).toBe(25)
		expect(nudgePercent(5, -1)).toBe(0)
		expect(nudgePercent(95, 1)).toBe(100)
		expect(nudgePercent("", 1)).toBe(100)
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
