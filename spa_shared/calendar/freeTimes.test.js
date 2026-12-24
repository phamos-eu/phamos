import { commonFreeTimes, unreadable } from "./freeTimes.js"

// Monday 7 to Sunday 13 December 2026
const MONDAY = "2026-12-07"
const at = (day, hour, minute = 0) => new Date(2026, 11, day, hour, minute)
const item = (start, end, entry = {}) => ({ start, end, entry })
const BEFORE = at(1, 12)

const hours = (rows) => rows.map(({ top, bottom }) => [top / 60, bottom / 60])
const free = (items, { day = MONDAY, now = BEFORE, daysOff } = {}) => hours(commonFreeTimes(items, [day], { now, daysOff })[day])

describe("commonFreeTimes", () => {
	it("is the whole working day without appointments", () => {
		expect(free([])).toEqual([[8, 18]])
	})

	it("leaves out what anybody has, also when it overlaps", () => {
		const ben = [item(at(7, 9), at(7, 11))]
		const carla = [item(at(7, 10), at(7, 12)), item(at(7, 15), at(7, 16))]
		expect(free([...ben, ...carla])).toEqual([[8, 9], [12, 15], [16, 18]])
	})

	it("does not find a gap inside a longer appointment", () => {
		expect(free([item(at(7, 9), at(7, 17)), item(at(7, 10), at(7, 11))])).toEqual([[8, 9], [17, 18]])
	})

	it("ignores appointments outside working hours", () => {
		expect(free([item(at(7, 6), at(7, 7)), item(at(7, 19), at(7, 20))])).toEqual([[8, 18]])
	})

	it("takes whole days and appointments over midnight as busy", () => {
		expect(free([item(at(7, 0), at(8, 0), { all_day: true })])).toEqual([])
		expect(free([item(at(7, 0), at(8, 0), { all_day: true })], { day: "2026-12-08" })).toEqual([[8, 18]])
		expect(free([item(at(6, 20), at(7, 10))])).toEqual([[10, 18]])
	})

	it("takes what is shown as free, or cancelled, as free", () => {
		expect(free([item(at(7, 9), at(7, 11), { free: true }), item(at(7, 12), at(7, 13), { cancelled: true })])).toEqual([[8, 18]])
	})

	it("leaves out gaps under half an hour", () => {
		expect(free([item(at(7, 8, 20), at(7, 12)), item(at(7, 12, 30), at(7, 18))])).toEqual([[12, 12.5]])
	})

	it("has none on weekends and public holidays", () => {
		expect(free([], { day: "2026-12-12" })).toEqual([])
		expect(free([], { day: "2026-12-13" })).toEqual([])
		expect(free([], { daysOff: [MONDAY] })).toEqual([])
	})

	it("starts at the next quarter of an hour today, and has none in the past", () => {
		expect(free([], { now: at(7, 10, 5) })).toEqual([[10.25, 18]])
		expect(free([], { now: at(7, 17, 40) })).toEqual([])
		expect(free([], { now: at(8, 9) })).toEqual([])
	})
})

describe("unreadable", () => {
	it("names everyone whose calendar isn't there as a whole", () => {
		const ben = { id: "ben", available: true, complete: true }
		const carla = { id: "carla", available: false, complete: false }
		const dilan = { id: "dilan", available: true, complete: false }
		expect(unreadable([ben, carla, dilan])).toEqual([carla, dilan])
		expect(unreadable([ben])).toEqual([])
	})
})
