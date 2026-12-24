import { describe, expect, it } from "vitest"
import { breakFrom, parsePutAway, putAwayToday, timerReminder } from "./timerReminder.js"

const NOW = new Date(2026, 11, 24, 11, 0)
const at = (hours, minutes = 0, day = 24) => new Date(2026, 11, day, hours, minutes).toISOString()
const MIN = 60

const idle = (since = "2026-12-24 10:00:00", more = {}) => ({ available: true, session: null, can_start: true, idle_since: since, server_now: "2026-12-24 11:00:00", ...more })
const running = (minutes, more = {}) => ({
	available: true,
	can_start: false,
	idle_since: null,
	server_now: "2026-12-24 11:00:00",
	session: { name: "TR-1", state: "running", expected_time: 60 * MIN, elapsed_seconds: minutes * MIN, ...more },
})
const away = { kind: "away", since: "2026-12-24T09:59:00Z", until: at(12), note: "" }
const remind = (situation) => timerReminder({ on: true, now: NOW, ...situation })

describe("timer reminders (#2494): no timer runs", () => {
	it("reminds me to start one after 30 minutes, not before", () => {
		expect(remind({ state: idle("2026-12-24 10:31:00") })).toBeNull()
		expect(remind({ state: idle("2026-12-24 10:30:00") })).toMatchObject({ kind: "idle", action: "start", seconds: 30 * MIN })
	})

	it("counts on between two looks at the server", () => {
		const state = idle("2026-12-24 10:31:00")
		expect(remind({ state, sinceLoad: 59 })).toBeNull()
		expect(remind({ state, sinceLoad: 60.4 })).toMatchObject({ kind: "idle", seconds: 30 * MIN })
	})

	it("says nothing when I am not checked in, away or right back, or cannot start one", () => {
		expect(remind({ state: idle(null) })).toBeNull()
		expect(remind({ state: idle(), status: away })).toBeNull()
		expect(remind({ state: idle(), status: { kind: "brb" } })).toBeNull()
		expect(remind({ state: idle(undefined, { can_start: false }) })).toBeNull()
	})
})

describe("timer reminders (#2494): away while it runs", () => {
	it("offers the break at once, also when the timer is over its time as well", () => {
		expect(remind({ state: running(5), status: away })).toMatchObject({ kind: "away", action: "pause" })
		expect(remind({ state: running(300), status: away })).toMatchObject({ kind: "away", action: "pause" })
	})

	it("offers to stop it when I am back on another day", () => {
		expect(remind({ state: running(5), status: { ...away, until: at(9, 0, 25) } })).toMatchObject({ kind: "away", action: "stop" })
		// Overdue since yesterday: that is not another day to come.
		expect(remind({ state: running(5), status: { ...away, until: at(9, 0, 23) } })).toMatchObject({ kind: "away", action: "pause" })
	})

	it("says nothing for a paused timer or a short break from the map", () => {
		expect(remind({ state: running(5, { state: "paused" }), status: away })).toBeNull()
		expect(remind({ state: running(5), status: { kind: "brb" } })).toBeNull()
	})

	it("makes the break from my status", () => {
		expect(breakFrom({ ...away, note: " Doctor " }, NOW, "Away")).toEqual({ goal: "Doctor", seconds: 60 * MIN })
		// Overdue, or without a time: the server wants a minute.
		expect(breakFrom({ ...away, until: at(10) }, NOW, "Away")).toEqual({ goal: "Away", seconds: 60 })
		expect(breakFrom(null, NOW, "Away")).toEqual({ goal: "Away", seconds: 60 })
	})
})

describe("timer reminders (#2494): over the expected time", () => {
	it("waits for a quarter of it, and at least 15 minutes", () => {
		// 1 h expected: 15 minutes.
		expect(remind({ state: running(74) })).toBeNull()
		expect(remind({ state: running(75) })).toMatchObject({ kind: "over", action: "stop", seconds: 15 * MIN })
		// 15 minutes expected: still 15 minutes.
		expect(remind({ state: running(29, { expected_time: 15 * MIN }) })).toBeNull()
		expect(remind({ state: running(30, { expected_time: 15 * MIN }) })).toMatchObject({ kind: "over" })
		// 4 h expected: an hour.
		expect(remind({ state: running(299, { expected_time: 240 * MIN }) })).toBeNull()
		expect(remind({ state: running(300, { expected_time: 240 * MIN }) })).toMatchObject({ seconds: 60 * MIN })
	})

	it("says nothing without an expected time, or while a stopped record waits for its time limit", () => {
		expect(remind({ state: running(600, { expected_time: 0 }) })).toBeNull()
		expect(remind({ state: running(600, { state: "limit_exceeded" }) })).toBeNull()
	})
})

describe("timer reminders (#2494): never annoying", () => {
	it("is silent when switched off and without an active Employee", () => {
		expect(remind({ on: false, state: idle() })).toBeNull()
		expect(remind({ state: { available: false, session: null } })).toBeNull()
		expect(remind({ state: null })).toBeNull()
	})

	it("says nothing from an old state, e.g. right after the computer slept", () => {
		expect(remind({ state: idle(), sinceLoad: 14 * 60 })).toMatchObject({ kind: "idle" })
		expect(remind({ state: idle(), sinceLoad: 10 * 3600 })).toBeNull()
		expect(remind({ state: running(80), sinceLoad: 10 * 3600 })).toBeNull()
	})

	it("comes once per moment", () => {
		const { key } = remind({ state: running(80) })
		expect(remind({ state: running(90), answered: [key] })).toBeNull()
		// The next timer is another moment.
		expect(remind({ state: running(80, { name: "TR-2" }), answered: [key] })).toMatchObject({ kind: "over" })
	})

	it("stays away for the rest of the day after Not now, the other ones still come", () => {
		const putAway = putAwayToday(null, "idle", NOW)
		expect(remind({ state: idle(), putAway })).toBeNull()
		expect(remind({ state: running(80), putAway })).toMatchObject({ kind: "over" })
		expect(remind({ state: idle(), putAway: { ...putAway, day: "2026-12-23" } })).toMatchObject({ kind: "idle" })
	})

	it("keeps what was put away today and forgets yesterday", () => {
		const first = putAwayToday({ day: "2026-12-23", kinds: ["away"] }, "idle", NOW)
		expect(first).toEqual({ day: "2026-12-24", kinds: ["idle"] })
		expect(putAwayToday(putAwayToday(first, "over", NOW), "over", NOW).kinds).toEqual(["idle", "over"])
	})

	it("reads back only what it stored", () => {
		const putAway = putAwayToday(null, "over", NOW)
		expect(parsePutAway(JSON.stringify(putAway))).toEqual(putAway)
		for (const text of [null, "", "nonsense", "{}", '{"day":"2026-12-24"}', "[]"]) expect(parsePutAway(text)).toBeNull()
	})
})
