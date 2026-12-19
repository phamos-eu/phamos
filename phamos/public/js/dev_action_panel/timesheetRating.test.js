import { describe, expect, it } from "vitest"
import {
	DEFAULT_PERCENT_STEPS,
	invalidRating,
	normalizeSteps,
	PERCENT_BILLABLE_DEFAULT,
	parsePercent,
	percentBillablePreset,
	ratingArgs,
	VALUE_ADD_DEFAULT,
} from "./timesheetRating.js"

// Value Add next to Percent Billable in the Dev and Sales Action Panels (#1744, parent #1031),
// typed as whole numbers with the steps from Phamos Settings (#2407).
describe("timesheetRating", () => {
	it("presets Value Add to 100 and offers 0 to 100 in steps of 25 by default", () => {
		expect(VALUE_ADD_DEFAULT).toBe(100)
		expect(DEFAULT_PERCENT_STEPS).toEqual([0, 25, 50, 75, 100])
	})

	it("takes any whole number from 0 to 100", () => {
		for (const [value, expected] of [[0, 0], ["35", 35], [" 65 ", 65], [100, 100], [50.0, 50]]) {
			expect(parsePercent(value)).toBe(expected)
		}
		for (const value of [null, undefined, "", " ", "abc", "12.5", 12.5, -1, 101, true]) {
			expect(parsePercent(value)).toBe(null)
		}
	})

	it("sorts the steps, keeps each once and falls back to the default steps", () => {
		expect(normalizeSteps([100, 20, 10, 20, "30"])).toEqual([10, 20, 30, 100])
		expect(normalizeSteps([150, 40])).toEqual([40])
		expect(normalizeSteps([])).toEqual([0, 25, 50, 75, 100])
		expect(normalizeSteps(null)).toEqual([0, 25, 50, 75, 100])
	})

	it("starts Percent Billable at 0 in the stop and break dialogs when there is no preset", () => {
		expect(PERCENT_BILLABLE_DEFAULT).toBe(0)
		for (const missing of [undefined, null, "", "abc", "150"]) expect(percentBillablePreset(missing)).toBe(0)
	})

	it("starts Percent Billable at the project's preset: 100 for customer projects (#1896)", () => {
		expect(percentBillablePreset("100")).toBe(100)
		expect(percentBillablePreset("50")).toBe(50)
		expect(percentBillablePreset("0")).toBe(0)
		expect(percentBillablePreset(35)).toBe(35)
	})

	it("names the first field that is not a whole number 0–100", () => {
		expect(invalidRating(35, 0)).toBe(null)
		expect(invalidRating("", 0)).toMatch(/^Value Add/)
		expect(invalidRating(50, 101)).toMatch(/^Percent Billable/)
	})

	it("sends Value Add and Percent Billable as numbers", () => {
		expect(ratingArgs(25, 50)).toEqual({ value_add: 25, percent_billable: 50 })
		expect(ratingArgs("35", "0")).toEqual({ value_add: 35, percent_billable: 0 })
	})
})
