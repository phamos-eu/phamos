import { describe, expect, it } from "vitest"
import { busyParts, onStrip, stripText } from "./calendarStrip.js"

const DAY = "2026-12-07"
const at = (hour, minute = 0, day = 7) => new Date(2026, 11, day, hour, minute)
const item = (start, end, entry = {}, allDay = false) => ({ start, end, allDay, entry: { title: "Standup", ...entry } })

describe("busyParts", () => {
	it("places appointments between 08:00 and 18:00", () => {
		expect(busyParts([item(at(8), at(9)), item(at(13), at(18))], DAY)).toEqual([{ left: 0, width: 10 }, { left: 50, width: 50 }])
	})

	it("cuts what reaches beyond, and leaves out what is outside or takes no time", () => {
		const outside = [item(at(6), at(8)), item(at(19), at(20)), item(at(9), at(10), {}, false), item(at(9, 0, 8), at(10, 0, 8))]
		expect(busyParts(outside, DAY)).toEqual([{ left: 10, width: 10 }])
		expect(busyParts([item(at(20, 0, 6), at(9))], DAY)).toEqual([{ left: 0, width: 10 }])
		expect(busyParts([item(at(9), at(10), { free: true }), item(at(9), at(10), { cancelled: true })], DAY)).toEqual([])
	})

	it("fills the strip for a whole day, and not the day after", () => {
		const leave = item(at(0), at(0, 0, 8), {}, true)
		expect(busyParts([leave], DAY)).toEqual([{ left: 0, width: 100 }])
		expect(busyParts([leave], "2026-12-08")).toEqual([])
	})
})

describe("onStrip", () => {
	it("is null outside the strip", () => {
		expect([7 * 60, 8 * 60, 13 * 60, 18 * 60, 19 * 60].map(onStrip)).toEqual([null, 0, 50, 100, null])
	})
})

describe("stripText", () => {
	const meetings = [item(at(14), at(15)), item(at(10), at(11)), item(at(11), at(11, 30))]

	it("says until when", () => {
		expect(stripText(meetings, at(9))).toBe("Free until 10:00")
		expect(stripText(meetings, at(10, 15))).toBe("Busy until 11:30")
		expect(stripText(meetings, at(16))).toBe("Free for the rest of the day")
		expect(stripText([item(at(20), at(2, 0, 8))], at(21))).toBe("Busy for the rest of the day")
	})

	it("doesn't call someone free whose appointments are partly hidden", () => {
		expect(stripText(meetings, at(9), false)).toBe("Some appointments are hidden")
		expect(stripText(meetings, at(16), false)).toBe("Some appointments are hidden")
		expect(stripText(meetings, at(10, 15), false)).toBe("Busy until 11:30")
	})

	it("names what takes the whole day", () => {
		expect(stripText([item(at(0), at(0, 0, 8), { title: "Leave" }, true)], at(9))).toBe("Leave, all day")
		expect(stripText([item(at(0), at(0, 0, 8), { busy_only: true }, true)], at(9))).toBe("Busy, all day")
	})
})
