import { describe, expect, it } from "vitest"
import { estimateLabel, estimateToPropose, formatHours, isOver, usedShare } from "./hours.js"

describe("hours and estimates", () => {
	it("shows the range, one figure when both are the same, nothing without an estimate", () => {
		expect(estimateLabel({ estimate_from: 40, estimate_to: 60 })).toBe("40–60 h")
		expect(estimateLabel({ estimate_from: 60, estimate_to: 60 })).toBe("60 h")
		expect(estimateLabel({ estimate_from: null, estimate_to: 60 })).toBe("0–60 h")
		expect(estimateLabel({ estimate_from: null, estimate_to: null })).toBe("")
		expect(formatHours(12.345)).toBe("12.3")
	})

	it("measures the hours against the upper figure", () => {
		expect(usedShare({ estimate_to: 60, hours_spent: 15 })).toBe(25)
		expect(usedShare({ estimate_to: null, hours_spent: 15 })).toBeNull()
		expect(isOver({ estimate_to: 60, hours_spent: 60 })).toBe(false)
		expect(isOver({ estimate_to: 60, hours_spent: 60.5 })).toBe(true)
		expect(isOver({ estimate_to: null, hours_spent: 5 })).toBe(false)
	})

	it("proposes a changed, valid estimate only", () => {
		const bar = { estimate_from: 40, estimate_to: 60 }
		expect(estimateToPropose(bar, { estimate_from: "40", estimate_to: "60" })).toEqual({})
		expect(estimateToPropose(bar, { estimate_from: "50", estimate_to: "80" })).toEqual({ values: { estimate_from: 50, estimate_to: 80 } })
		expect(estimateToPropose(bar, { estimate_from: "90", estimate_to: "80" }).error).toBeTruthy()
		expect(estimateToPropose(bar, { estimate_from: "", estimate_to: "" }).error).toBeTruthy()
		expect(estimateToPropose({ estimate_from: null, estimate_to: null }, { estimate_from: "", estimate_to: "" })).toEqual({})
	})
})
