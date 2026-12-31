import { effectScope, nextTick, ref } from "vue"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { usePeopleCalendars } from "@spa/calendar/usePeopleCalendars.js"

// The reader of spa_shared (#2481); tested here because the tests beside it run without Vue.
const [ANNA, BEN] = ["anna@example.com", "ben@example.com"]
const WEEK = ["2026-12-07", "2026-12-13"]
const row = (calendar, values = {}) => ({ calendar, available: true, loading: false, entries: [], ...values })
const waiting = (calendar) => row(calendar, { available: false, loading: true })

let scope, calls, answers, listeners, people, days, it_
const socket = {
	on: (event, run) => (listeners[event] = run),
	off: (event) => delete listeners[event],
}
function open(calendars) {
	people = ref(calendars)
	days = ref(WEEK)
	scope = effectScope()
	it_ = scope.run(() =>
		usePeopleCalendars({
			call: (method, args) => {
				calls.push([method.split(".").pop(), args])
				const answer = answers.shift()
				return answer instanceof Error ? Promise.reject(answer) : Promise.resolve(answer || { people: [], days_off: [] })
			},
			socket,
			calendars: people,
			days,
		})
	)
}
const settle = () => vi.advanceTimersByTimeAsync(0)

beforeEach(() => {
	vi.useFakeTimers()
	;[calls, answers, listeners] = [[], [], {}]
})
afterEach(() => {
	scope.stop()
	vi.useRealTimers()
})

describe("usePeopleCalendars", () => {
	it("shows what is there and fills in the rest from realtime", async () => {
		answers = [{ people: [row(ANNA), waiting(BEN)], days_off: ["2026-12-08"] }]
		open([ANNA, BEN])
		expect(it_.rows.value.map((r) => r.loading)).toEqual([true, true])
		await settle()
		expect(it_.rows.value.map((r) => r.loading)).toEqual([false, true])
		expect([it_.loading.value, it_.daysOff.value]).toEqual([true, ["2026-12-08"]])
		listeners.people_calendars({ start: WEEK[0], person: row(BEN) })
		expect([it_.loading.value, it_.rows.value[1].available]).toEqual([false, true])
		await vi.advanceTimersByTimeAsync(60000)
		expect(calls).toHaveLength(1) // nothing is asked again on its own
	})

	it("keeps what realtime brought before the answer that says 'loading'", async () => {
		let answer
		answers = [new Promise((resolve) => (answer = resolve))]
		open([BEN])
		await vi.advanceTimersByTimeAsync(5)
		listeners.people_calendars({ start: WEEK[0], person: row(BEN) })
		answer({ people: [waiting(BEN)], days_off: [] })
		await settle()
		expect(it_.rows.value[0].available).toBe(true)
	})

	it("without realtime looks three times into the cache, then calls the calendar slow", async () => {
		answers = [1, 2, 3, 4].map(() => ({ people: [waiting(BEN)], days_off: [] }))
		open([BEN])
		await vi.advanceTimersByTimeAsync(60000)
		expect(calls.map(([, args]) => args.refresh)).toEqual([0, 0, 0, 0])
		expect(it_.rows.value[0]).toMatchObject({ loading: false, available: false, reason: "slow" })
	})

	it("without realtime still gets a calendar that took 12 seconds", async () => {
		answers = [1, 2, 3].map(() => ({ people: [waiting(BEN)], days_off: [] })).concat({ people: [row(BEN)], days_off: [] })
		open([BEN])
		await vi.advanceTimersByTimeAsync(60000)
		expect(it_.rows.value[0].available).toBe(true)
	})

	it("asks once for several quick changes, and shows a known week at once", async () => {
		answers = [{ people: [row(BEN)], days_off: [] }]
		open([BEN])
		await settle()
		people.value = [BEN, ANNA]
		await nextTick()
		people.value = [BEN]
		await nextTick()
		expect(it_.rows.value[0].available).toBe(true)
		days.value = ["2026-12-14", "2026-12-20"]
		await vi.advanceTimersByTimeAsync(200)
		expect(calls.map(([, args]) => args.start)).toEqual(["2026-12-07", "2026-12-14"])
	})

	it("a calendar of another week that arrives late is not shown in this one", async () => {
		open([BEN])
		days.value = ["2026-12-14", "2026-12-20"]
		await nextTick()
		listeners.people_calendars({ start: WEEK[0], person: row(BEN, { entries: [{ id: 1 }] }) })
		expect(it_.rows.value[0].entries).toEqual([])
	})

	it("an error is not an empty calendar", async () => {
		answers = [new Error("down")]
		open([BEN])
		await settle()
		expect(it_.failed.value).toBe(true)
		expect(it_.rows.value[0].available).toBeFalsy()
		expect(it_.loading.value).toBe(false)
	})

	it("remembers that I have asked", async () => {
		answers = [{ people: [row(BEN, { level: "busy" })], days_off: [] }, { requested: true }]
		open([BEN])
		await settle()
		const asking = it_.ask(BEN)
		expect(it_.asking.value).toBe(BEN)
		await asking
		expect(calls[1]).toEqual(["ask", { calendar: BEN }])
		expect([it_.asking.value, it_.rows.value[0].requested]).toEqual(["", true])
	})

	it("listens no longer once it is closed", () => {
		open([BEN])
		scope.stop()
		expect(listeners).toEqual({})
	})

	it("shows a team's calendar at once when I decide about it myself (#2482)", async () => {
		answers = [{ people: [row(ANNA, { access: "none" })], days_off: [] }, { requested: false }, { people: [row(ANNA)], days_off: [] }]
		open([ANNA])
		await settle()
		await it_.ask(ANNA)
		await settle()
		expect(calls.map(([name]) => name)).toEqual([calls[0][0], "ask", calls[0][0]])
		expect(it_.rows.value[0].requested).toBeFalsy()
	})
})
