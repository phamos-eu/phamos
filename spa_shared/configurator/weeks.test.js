import { describe, expect, it } from "vitest"
import { addMonths, calendarMonths, fromIso, toIso, isoWeek, isPastWeek, keepColors, mondayIso, monthWindow, pickWeek, weeksBetween } from "./weeks.js"

describe("weeks (#2379)", () => {
	it("finds the Monday of a week, also across a month and a year", () => {
		expect(mondayIso("2026-12-16")).toBe("2026-12-14")
		expect(mondayIso("2026-12-14")).toBe("2026-12-14")
		expect(mondayIso("2027-01-03")).toBe("2026-12-28") // a Sunday
		expect(mondayIso("not a date")).toBe("")
	})

	it("numbers weeks by ISO 8601 at year ends", () => {
		expect(isoWeek(fromIso("2026-12-28"))).toEqual({ year: 2026, week: 53 })
		expect(isoWeek(fromIso("2027-01-03"))).toEqual({ year: 2026, week: 53 })
		expect(isoWeek(fromIso("2027-01-04"))).toEqual({ year: 2027, week: 1 })
		expect(isoWeek(fromIso("2024-12-30"))).toEqual({ year: 2025, week: 1 })
		expect(isoWeek(fromIso("2026-03-30"))).toEqual({ year: 2026, week: 14 }) // after the clocks change
	})

	it("counts the weeks between start and go-live", () => {
		expect(weeksBetween("2027-01-04", "2027-05-03")).toBe(17)
		expect(weeksBetween("2027-01-04", "")).toBe(null)
	})

	it("disables weeks before this week, not this week", () => {
		const today = fromIso("2026-12-16")
		expect(isPastWeek("2026-12-07", today)).toBe(true)
		expect(isPastWeek("2026-12-14", today)).toBe(false)
		expect(isPastWeek("2026-12-21", today)).toBe(false)
	})

	it("shows months from this month on, weeks as Monday rows", () => {
		const months = calendarMonths(fromIso("2026-12-16"), 19)
		expect(months).toHaveLength(19)
		expect(months[0]).toMatchObject({ year: 2026, month: 11 })
		expect(months[0].weeks[0].monday).toBe("2026-11-30")
		expect(months[0].weeks.at(-1).monday).toBe("2026-12-28")
		// that week spans both months and is only in the month of its Monday
		expect(months[1].weeks[0].monday).toBe("2027-01-04")
		const mondays = months.flatMap((m) => m.weeks.map((w) => w.monday))
		expect(new Set(mondays).size).toBe(mondays.length)
		// no week is missing in between
		mondays.slice(1).forEach((monday, i) => expect(weeksBetween(mondays[i], monday)).toBe(1))
		expect(months.at(-1)).toMatchObject({ year: 2028, month: 5 })
	})

	it("first click sets the start, then the go-live; both can be changed again (#2379)", () => {
		let range = pickWeek({}, "2027-01-04")
		expect(range).toEqual({ start: "2027-01-04", goLive: "" })
		range = pickWeek(range, "2027-05-03")
		expect(range).toEqual({ start: "2027-01-04", goLive: "2027-05-03" })
		// the start moves later or earlier, the go-live stays
		expect(pickWeek(range, "2027-02-01", "start")).toEqual({ start: "2027-02-01", goLive: "2027-05-03" })
		expect(pickWeek(range, "2026-12-21", "start")).toEqual({ start: "2026-12-21", goLive: "2027-05-03" })
		// a start on or after the go-live drops the go-live
		expect(pickWeek(range, "2027-05-03", "start")).toEqual({ start: "2027-05-03", goLive: "" })
		// the go-live moves earlier or later; on or before the start it moves the start instead
		expect(pickWeek(range, "2027-03-01", "goLive")).toEqual({ start: "2027-01-04", goLive: "2027-03-01" })
		expect(pickWeek(range, "2026-12-21", "goLive")).toEqual({ start: "2026-12-21", goLive: "2027-05-03" })
		expect(pickWeek({}, "2027-03-01", "goLive")).toEqual({ start: "2027-03-01", goLive: "" })
	})

	it("a month later stays in the next month at month ends", () => {
		expect(toIso(addMonths(fromIso("2027-01-31"), 1))).toBe("2027-02-28")
		expect(toIso(addMonths(fromIso("2027-03-31"), -1))).toBe("2027-02-28")
		expect(toIso(addMonths(fromIso("2026-12-14"), 1))).toBe("2027-01-14")
	})

	describe("the months in view (#2615)", () => {
		const wide = { min: 4, max: 6, total: 19 }
		const phone = { min: 1, max: 1, total: 19 }

		it("starts with this month and does not move while every date is in view", () => {
			expect(monthWindow({}, [], -1, wide)).toEqual({ first: 0, count: 4 })
			expect(monthWindow({ first: 2, count: 4 }, [2, 5], 5, wide)).toEqual({ first: 2, count: 4 })
		})

		it("moves and grows so that all dates are in view at once", () => {
			expect(monthWindow({ first: 0, count: 4 }, [3, 6], 6, wide)).toEqual({ first: 3, count: 4 })
			expect(monthWindow({ first: 4, count: 4 }, [0, 4], 4, wide)).toEqual({ first: 0, count: 6 })
			expect(monthWindow({ first: 0, count: 4 }, [17, 18], 18, wide)).toEqual({ first: 15, count: 4 })
		})

		it("shows the date being changed when they don't all fit", () => {
			expect(monthWindow({ first: 0, count: 4 }, [0, 9], 9, wide)).toEqual({ first: 4, count: 6 })
			expect(monthWindow({ first: 4, count: 6 }, [0, 9], 0, wide)).toEqual({ first: 0, count: 6 })
			expect(monthWindow({ first: 3, count: 6 }, [0, 9], -1, wide)).toEqual({ first: 3, count: 6 })
			expect(monthWindow({ first: 0, count: 1 }, [0, 3], 3, phone)).toEqual({ first: 3, count: 1 })
		})
	})

	it("a module keeps its colour when others get or lose a date (#2615)", () => {
		const first = keepColors(new Map(), ["sales", "hr", "stock"])
		expect([...first]).toEqual([["sales", 0], ["hr", 1], ["stock", 2]])
		const second = keepColors(first, ["hr", "stock"])
		expect([...second]).toEqual([["hr", 1], ["stock", 2]])
		expect(keepColors(second, ["buying", "hr", "stock"]).get("buying")).toBe(0)
		expect(keepColors(second, ["buying", "hr", "stock"]).get("stock")).toBe(2)
	})
})
