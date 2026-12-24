import { describe, expect, it } from "vitest"
import {
	invalidRating,
	nudgePercent,
	PERCENT_BILLABLE_DEFAULT,
	parsePercent,
	percentBillablePreset,
	ratingArgs,
	VALUE_ADD_DEFAULT,
} from "./timesheetRating.js"

// Value Add next to Percent Billable in the Dev and Sales Action Panels (#1744, parent #1031),
// typed as whole numbers (#2407), Value Add with Less / More by 10 (#2406).
describe("timesheetRating", () => {
	it("presets Value Add to 100", () => {
		expect(VALUE_ADD_DEFAULT).toBe(100)
	})

	it("takes any whole number from 0 to 100", () => {
		for (const [value, expected] of [[0, 0], ["35", 35], [" 65 ", 65], [100, 100], [50.0, 50]]) {
			expect(parsePercent(value)).toBe(expected)
		}
		for (const value of [null, undefined, "", " ", "abc", "12.5", 12.5, -1, 101, true]) {
			expect(parsePercent(value)).toBe(null)
		}
	})

	it("Less / More change by 10 within 0 to 100", () => {
		let value = 100
		for (let i = 0; i < 5; i++) value = nudgePercent(value, -1)
		expect(value).toBe(50)
		expect(nudgePercent(35, -1)).toBe(25)
		expect(nudgePercent("35", 1)).toBe(45)
		expect(nudgePercent(5, -1)).toBe(0)
		expect(nudgePercent(0, -1)).toBe(0)
		expect(nudgePercent(95, 1)).toBe(100)
		expect(nudgePercent(100, 1)).toBe(100)
		expect(nudgePercent("abc", -1)).toBe(90)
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
