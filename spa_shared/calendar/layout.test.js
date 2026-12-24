import { isIsoDate, layoutBars, layoutDay, MIN_MINUTES, shiftDays, weekOf } from "./layout.js"

const WEEK = ["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25", "2026-12-26", "2026-12-27"]

/** "24 09:00" → that time on a day of December 2026. */
function at(text) {
	const [day, time = "00:00"] = text.split(" ")
	const [hours, minutes] = time.split(":").map(Number)
	return new Date(2026, 11, Number(day), hours, minutes)
}
const timed = (id, start, end) => ({ entry: { id }, start: at(start), end: at(end), allDay: false })
/** Whole days, `last` included. */
const whole = (id, first, last = first) => ({ entry: { id }, start: at(first), end: at(String(Number(last) + 1)), allDay: true })
const byId = (places) => Object.fromEntries(places.map((place) => [place.item.entry.id, place]))

describe("days of the calendar", () => {
	it("starts the week on the configured day", () => {
		expect(weekOf("2026-12-24", 1)).toEqual(WEEK)
		expect(weekOf("2026-12-27", 1)).toEqual(WEEK)
		expect(weekOf("2026-12-24", 0)[0]).toBe("2026-12-20")
	})

	it("shifts over a month, a year and the end of summer time", () => {
		expect(shiftDays("2026-12-28", 7)).toBe("2027-01-04")
		expect(shiftDays("2026-10-24", 7)).toBe("2026-10-31")
	})

	it("takes only real dates from the address", () => {
		expect(isIsoDate("2026-12-24")).toBe(true)
		for (const wrong of ["2026-02-31", "24.12.2026", "", undefined]) expect(isIsoDate(wrong)).toBe(false)
	})
})

describe("timed appointments", () => {
	it("gives one alone the full width", () => {
		const [box] = layoutDay([timed("a", "24 09:00", "24 10:30")], "2026-12-24")
		expect(box).toMatchObject({ top: 540, bottom: 630, left: 0, width: 1 })
	})

	it("puts overlapping ones side by side and leaves the next one alone", () => {
		const places = byId(
			layoutDay([timed("a", "24 09:00", "24 10:00"), timed("b", "24 09:30", "24 10:30"), timed("c", "24 10:30", "24 11:00")], "2026-12-24")
		)
		expect(places.a).toMatchObject({ left: 0, width: 0.5 })
		expect(places.b).toMatchObject({ left: 0.5, width: 0.5 })
		expect(places.c).toMatchObject({ left: 0, width: 1 })
	})

	it("reuses a column and lets a box take the free space beside it", () => {
		// a long, b and c next to it at once, d later beside a only
		const places = byId(
			layoutDay(
				[timed("a", "24 09:00", "24 12:00"), timed("b", "24 09:00", "24 10:00"), timed("c", "24 09:30", "24 10:00"), timed("d", "24 11:00", "24 12:00")],
				"2026-12-24"
			)
		)
		expect(places.a.width).toBeCloseTo(1 / 3)
		expect(places.d.left).toBeCloseTo(1 / 3)
		expect(places.d.width).toBeCloseTo(2 / 3)
	})

	it("never lets two boxes cover each other", () => {
		const items = []
		for (let i = 0; i < 40; i++) {
			const start = new Date(2026, 11, 24, 8, (i * 37) % 600)
			items.push({ entry: { id: i }, start, end: new Date(start.getTime() + ((i * 13) % 90) * 60000), allDay: false })
		}
		const boxes = layoutDay(items, "2026-12-24")
		expect(boxes).toHaveLength(40)
		for (const a of boxes) {
			for (const b of boxes) {
				if (a === b || a.top >= b.bottom || b.top >= a.bottom) continue
				const apart = a.left + a.width <= b.left + 1e-9 || b.left + b.width <= a.left + 1e-9
				expect(apart, `${a.item.entry.id} and ${b.item.entry.id}`).toBe(true)
			}
		}
	})

	it("draws short ones, and one just before midnight, high enough to click", () => {
		const places = byId(layoutDay([timed("short", "24 09:00", "24 09:05"), timed("late", "24 23:55", "25 00:00")], "2026-12-24"))
		expect(places.short.bottom - places.short.top).toBe(MIN_MINUTES)
		expect(places.late.bottom).toBe(24 * 60)
		expect(places.late.top).toBe(24 * 60 - MIN_MINUTES)
	})

	it("splits a night over two days, and an end at midnight stays on its day", () => {
		const night = timed("night", "24 22:00", "25 02:00")
		expect(layoutDay([night], "2026-12-24")[0]).toMatchObject({ top: 1320, bottom: 1440 })
		expect(layoutDay([night], "2026-12-25")[0]).toMatchObject({ top: 0, bottom: 120 })
		expect(layoutDay([timed("evening", "24 22:00", "25 00:00")], "2026-12-25")).toEqual([])
	})
})

describe("whole-day bars", () => {
	it("shares a lane where there is room and opens another where there is not", () => {
		const bars = byId(layoutBars([whole("fair", "22", "24"), whole("trip", "24", "25"), whole("birthday", "25")], WEEK))
		expect(bars.fair).toMatchObject({ from: 1, span: 3, lane: 0, before: false, after: false })
		expect(bars.trip).toMatchObject({ from: 3, span: 2, lane: 1 })
		expect(bars.birthday).toMatchObject({ from: 4, span: 1, lane: 0 })
	})

	it("cuts what goes on outside the week", () => {
		expect(layoutBars([whole("long", "18", "30")], WEEK)[0]).toMatchObject({ from: 0, span: 7, before: true, after: true })
		expect(layoutBars([whole("earlier", "18", "20")], WEEK)).toEqual([])
	})

	it("shows a timed appointment of a day or more as a bar, not in the hours", () => {
		const long = timed("long", "22 09:00", "24 17:00")
		expect(layoutBars([long], WEEK)[0]).toMatchObject({ from: 1, span: 3 })
		expect(layoutDay([long], "2026-12-23")).toEqual([])
	})
})
