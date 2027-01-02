import { describe, expect, it } from "vitest"
import { comparison, lineProblem, totals } from "./estimateHours.js"

describe("lineProblem", () => {
	it("accepts a full and an empty line", () => {
		expect(lineProblem({ from: 4, to: 8 })).toBe("")
		expect(lineProblem({ from: 0, to: 8 })).toBe("")
		expect(lineProblem({ from: "", to: "" })).toBe("")
	})
	it("finds a missing number and the wrong order", () => {
		expect(lineProblem({ from: 4, to: "" })).toBe("half")
		expect(lineProblem({ from: "", to: 0 })).toBe("half")
		expect(lineProblem({ from: 10, to: 9 })).toBe("order")
	})
})

it("adds up while typing and counts skipped lines", () => {
	expect(totals([{ from: 4, to: 8 }, { from: "", to: "" }, { from: 1.5, to: 2 }])).toEqual({ from: 5.5, to: 10, skipped: 1 })
})

describe("comparison", () => {
	const row = { complete: true, hours_from: 10, hours_to: 20 }
	it("says where the real hours are", () => {
		expect(comparison({ ...row, real_hours: 10 })).toBe("inside")
		expect(comparison({ ...row, real_hours: 9 })).toBe("below")
		expect(comparison({ ...row, real_hours: 21 })).toBe("above")
	})
	it("compares nothing with a skipped line or without real hours", () => {
		expect(comparison({ ...row, real_hours: 15, complete: false })).toBe("")
		expect(comparison({ ...row, real_hours: null })).toBe("")
	})
})
