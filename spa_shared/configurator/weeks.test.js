import { describe, expect, it } from "vitest"
import { addMonths, calendarMonths, fromIso, toIso, isoWeek, isPastWeek, mondayIso, pickWeek, weeksBetween } from "./weeks.js"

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
		expect(months[1].weeks[0].monday).toBe("2026-12-28") // that week spans both months
		expect(months.at(-1)).toMatchObject({ year: 2028, month: 5 })
	})

	it("first click sets the start, second the go-live; an earlier click moves the start", () => {
		let range = pickWeek({}, "2027-01-04")
		expect(range).toEqual({ start: "2027-01-04", goLive: "" })
		range = pickWeek(range, "2027-05-03")
		expect(range).toEqual({ start: "2027-01-04", goLive: "2027-05-03" })
		range = pickWeek(range, "2026-12-21")
		expect(range).toEqual({ start: "2026-12-21", goLive: "2027-05-03" })
		range = pickWeek(range, "2027-06-07")
		expect(range).toEqual({ start: "2026-12-21", goLive: "2027-06-07" })
		expect(pickWeek({ start: "2027-01-04", goLive: "" }, "2027-01-04")).toEqual({ start: "", goLive: "" })
		expect(pickWeek({ start: "2027-01-04", goLive: "2027-05-03" }, "2027-01-04")).toEqual({ start: "2027-01-04", goLive: "" })
	})

	it("a month later stays in the next month at month ends", () => {
		expect(toIso(addMonths(fromIso("2027-01-31"), 1))).toBe("2027-02-28")
		expect(toIso(addMonths(fromIso("2027-03-31"), -1))).toBe("2027-02-28")
		expect(toIso(addMonths(fromIso("2026-12-14"), 1))).toBe("2027-01-14")
	})
})
