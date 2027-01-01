import { describe, expect, it } from "vitest"
import { burnUpChart, countTicks, perDay, stateOn, stepDate } from "./burnUp.js"

const points = [
	{ date: "2026-12-01", total: 4, closed: 0 },
	{ date: "2026-12-11", total: 8, closed: 2 },
]
const box = { width: 320, height: 110, left: 10, right: 10, top: 5, bottom: 5 }

describe("countTicks", () => {
	it("uses clean steps that reach the highest count", () => {
		expect(countTicks(0)).toEqual([0, 1])
		expect(countTicks(3)).toEqual([0, 1, 2, 3])
		expect(countTicks(9)).toEqual([0, 5, 10])
		expect(countTicks(74)).toEqual([0, 20, 40, 60, 80])
		expect(countTicks(310)).toEqual([0, 100, 200, 300, 400])
	})
})

describe("burnUpChart", () => {
	it("draws steps from the first day to today", () => {
		const chart = burnUpChart({ points, today: "2026-12-31" }, box)
		expect(chart.total).toBe("M10 105H10V55H110V5H310")
		expect(chart.closed).toBe("M10 105H10V105H110V80H310")
		expect(chart.dateAt(112)).toBe("2026-12-11")
		expect(chart.dateAt(-50)).toBe("2026-12-01")
	})
	it("starts at the baseline when that is earlier, and never spans less than two weeks", () => {
		expect(burnUpChart({ points, today: "2026-12-31", since: { date: "2026-11-01" } }, box).xTicks[0].date).toBe("2026-11-01")
		expect(burnUpChart({ points: [], today: "2026-12-31" }, box).xTicks[0].date).toBe("2026-12-17")
	})
})

describe("reading the chart", () => {
	it("takes the last state on or before a day", () => {
		expect(stateOn(points, "2026-12-10").total).toBe(4)
		expect(stateOn(points, "2026-11-30")).toEqual({ total: 0, closed: 0 })
	})
	it("steps through the days on which something changed", () => {
		expect(stepDate(points, "2026-12-31", null, -1)).toBe("2026-12-31")
		expect(stepDate(points, "2026-12-31", "2026-12-31", -1)).toBe("2026-12-11")
		expect(stepDate(points, "2026-12-31", "2026-12-31", 1)).toBe("2026-12-31")
	})
	it("gives issues a day", () => {
		expect(perDay(3, 7)).toBe("0.4")
		expect(perDay(0, 30)).toBe("0.0")
	})
})
