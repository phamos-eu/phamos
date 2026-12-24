import { clickRange, dragRange, moved, nextFreeStart, resized, wholeDay } from "./drag.js"

const DAY = "2026-12-24"
const text = (date) =>
	`${date.getFullYear()}-${date.getMonth() + 1}-${date.getDate()} ${date.getHours()}:${String(date.getMinutes()).padStart(2, "0")}`
const range = ({ start, end }) => [text(start), text(end)]
const at = (day, hours, minutes = 0, month = 11) => new Date(2026, month, day, hours, minutes)

describe("pointing at free time", () => {
	it("takes one hour from the half hour clicked", () => {
		expect(range(clickRange(DAY, 9 * 60 + 29))).toEqual(["2026-12-24 9:00", "2026-12-24 10:00"])
		expect(range(clickRange(DAY, 9 * 60 + 30))).toEqual(["2026-12-24 9:30", "2026-12-24 10:30"])
	})

	it("stays within the day at its end", () => {
		expect(range(clickRange(DAY, 24 * 60 + 5))).toEqual(["2026-12-24 23:30", "2026-12-25 0:00"])
	})

	it("takes what was dragged over in quarters of an hour, in both directions", () => {
		expect(range(dragRange(DAY, 602, 688))).toEqual(["2026-12-24 10:00", "2026-12-24 11:30"])
		expect(range(dragRange(DAY, 688, 602))).toEqual(["2026-12-24 10:00", "2026-12-24 11:30"])
		expect(range(dragRange(DAY, 600, 601))).toEqual(["2026-12-24 10:00", "2026-12-24 10:15"])
		expect(range(dragRange(DAY, 60, -200))).toEqual(["2026-12-24 0:00", "2026-12-24 1:00"])
	})

	it("starts at the next half hour of today, or in the morning of another week", () => {
		const week = ["2026-12-21", "2026-12-22", "2026-12-23", DAY]
		expect(range(nextFreeStart(week, DAY, 9 * 60 + 52))).toEqual(["2026-12-24 10:00", "2026-12-24 11:00"])
		expect(range(nextFreeStart(week, "2027-01-04", 600))).toEqual(["2026-12-21 9:00", "2026-12-21 10:00"])
		expect(range(nextFreeStart(week, DAY, 23 * 60 + 45))).toEqual(["2026-12-21 9:00", "2026-12-21 10:00"])
	})

	it("ends a whole day at the next midnight", () => {
		expect(range(wholeDay(DAY))).toEqual(["2026-12-24 0:00", "2026-12-25 0:00"])
	})
})

describe("dragging an appointment", () => {
	const item = { start: at(24, 9, 10), end: at(24, 10, 40) }

	it("moves by days and quarters of an hour and keeps its length", () => {
		expect(range(moved(item, 1, 37))).toEqual(["2026-12-25 9:40", "2026-12-25 11:10"])
		expect(range(moved(item, -24, 0))).toEqual(["2026-11-30 9:10", "2026-11-30 10:40"])
	})

	it("keeps the time of day over the end of summer time", () => {
		const before = { start: at(23, 9, 0, 9), end: at(23, 10, 0, 9) }
		expect(range(moved(before, 3, 0))).toEqual(["2026-10-26 9:00", "2026-10-26 10:00"])
	})

	it("changes the length but never below a quarter of an hour", () => {
		expect(range(resized(item, DAY, 12 * 60 + 5))[1]).toBe("2026-12-24 12:00")
		expect(range(resized(item, DAY, 8 * 60))[1]).toBe("2026-12-24 9:25")
		expect(range(resized(item, "2026-12-25", 60))[1]).toBe("2026-12-25 1:00")
	})
})
