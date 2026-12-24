import { namesText, oldestUpdate, parsePeople, shownPeople, statusText, viewFor } from "./people.js"

const row = (calendar, values = {}) => ({ calendar, full_name: calendar.toUpperCase(), available: true, complete: true, level: "details", ...values })
const ME = { id: "me", label: "Me", available: true }

describe("viewFor", () => {
	it("is a week up to three calendars, then one day with a column each", () => {
		expect([1, 2, 3, 4, 10].map(viewFor)).toEqual(["week", "week", "week", "people", "people"])
	})
})

describe("shownPeople", () => {
	it("gives three people three colours", () => {
		const colors = shownPeople([row("a"), row("b"), row("c")]).map((person) => person.color)
		expect(new Set(colors).size).toBe(3)
	})

	it("keeps everybody's colour when mine is added, and mine is my own", () => {
		const two = [row("a"), row("b")]
		const before = shownPeople(two)
		const [mine, ...others] = shownPeople(two, ME)
		expect(others.map((person) => person.color)).toEqual(before.map((person) => person.color))
		expect(before.map((person) => person.color)).not.toContain(mine.color)
		expect(mine).toMatchObject({ id: "me", mine: true, complete: true })
	})

	it("tells only me from the others once everybody has a column", () => {
		const [mine, ...others] = shownPeople([row("a"), row("b"), row("c")], ME)
		expect(new Set(others.map((person) => person.color)).size).toBe(1)
		expect(others[0].color).not.toBe(mine.color)
	})
})

describe("statusText", () => {
	it("says why a calendar is not there, or not complete", () => {
		expect(statusText(row("a"))).toBe("")
		expect(statusText(row("a", { level: "busy" }))).toBe("Busy times only")
		expect(statusText(row("a", { complete: false }))).toBe("Some appointments are hidden")
		const gone = { available: false, complete: false }
		expect(statusText(row("a", { ...gone, loading: true }))).toBe("Loading…")
		expect(statusText(row("a", { ...gone, reason: "not_shared" }))).toBe("Not shared with you")
		expect(statusText(row("a", { ...gone, reason: "no_calendar" }))).toBe("Calendar not connected")
		expect(statusText(row("a", { ...gone, reason: "slow" }))).toBe("Mailcow is slow to answer")
		expect(statusText(row("a", { ...gone, reason: "down" }))).toBe("Mailcow is not answering")
	})
})

describe("words", () => {
	it("names a few people and counts the rest", () => {
		expect(namesText(["Ben"])).toBe("Ben")
		expect(namesText(["Ben", "Carla"])).toBe("Ben and Carla")
		expect(namesText(["Ben", "Carla", "Dilan"])).toBe("Ben, Carla and Dilan")
		expect(namesText(["Ben", "Carla", "Dilan", "Eva"])).toBe("Ben, Carla and 2 more")
	})

	it("shows the time of the oldest copy", () => {
		expect(oldestUpdate(["2026-12-07 10:00:00", "", "2026-12-07 09:58:00"])).toBe("2026-12-07 09:58:00")
		expect(oldestUpdate([null])).toBe("")
	})
})

describe("parsePeople", () => {
	it("takes back a remembered selection, at most ten, and nothing else", () => {
		expect(parsePeople('["a@example.com","b@example.com"]')).toEqual(["a@example.com", "b@example.com"])
		expect(parsePeople(JSON.stringify(Array.from({ length: 12 }, (_, i) => `p${i}`)))).toHaveLength(10)
		for (const text of [null, "", "nope", '{"a":1}', "[1,null]"]) expect(parsePeople(text)).toEqual([])
	})
})
