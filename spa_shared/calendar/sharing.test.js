import { asRequested, askLabel, calendarText, everyoneText, groupsWithShares, matches, requestRow, shareText, withShare, withoutRequest } from "./sharing.js"

const ben = { calendar: "ben@example.com", full_name: "Ben Test", connected: true, level: "none", requested: false }
const share = (full_name, set_by = "request") => ({ person: `${full_name}@x`, full_name, level: "details", set_by })

describe("the Sharing panel", () => {
	it("offers to ask only where there is something to ask for", () => {
		expect(askLabel(ben)).toBe("Ask for access")
		expect(askLabel({ ...ben, level: "busy" })).toBe("Ask to see details")
		expect(askLabel({ ...ben, level: "details" })).toBe("")
		expect(askLabel({ ...ben, requested: true })).toBe("")
		expect(askLabel({ ...ben, connected: false, level: null })).toBe("")
		expect(askLabel({ ...ben, level: null })).toBe("")
	})

	it("never calls an unknown calendar shared or free", () => {
		expect(calendarText({ ...ben, level: null })).toBe("SOGo did not answer")
		expect(calendarText(ben)).toBe("Not shared with you")
		expect(calendarText({ ...ben, connected: false })).toBe("Calendar not connected")
	})

	it("names rights to change before what a person sees", () => {
		expect(shareText({ level: "details", may_change: true })).toBe("May change appointments")
		expect(shareText({ level: "busy" })).toBe("Sees busy times")
	})

	it("offers busy times only to someone who sees nothing yet", () => {
		const request = { person: "Ben@x", full_name: "Ben" }
		const row = (access) => {
			const { text, choices } = requestRow(request, { shares: [], ...access })
			return [text, choices.map((choice) => choice.decision).join()]
		}
		expect(row({ everyone: "none" })).toEqual(["Ben asks to see your calendar", "details,busy,decline"])
		expect(row({ everyone: "busy" })).toEqual(["Ben asks to see details of your calendar", "details,decline"])
		expect(row({ shares: [{ ...share("Ben"), level: "busy" }] })[1]).toBe("details,decline")
	})

	it("names the team in a request about its calendar, and offers every answer (#2482)", () => {
		const request = { person: "Ben@x", full_name: "Ben", calendar: "sales@x", calendar_name: "Sales" }
		// what I show everyone of my own calendar says nothing about the team's
		const { text, choices } = requestRow(request, { shares: [], everyone: "busy" })
		expect([text, choices.map((choice) => choice.decision).join()]).toEqual(["Ben asks to see the calendar of Sales", "details,busy,decline"])
	})

	it("changes a team's list and leaves mine and the other teams' alone (#2482)", () => {
		const access = {
			shares: [share("Ben")],
			groups: [
				{ calendar: "sales@x", full_name: "Sales", shares: [share("Ben")] },
				{ calendar: "hr@x", full_name: "HR", shares: [] },
			],
		}
		const people = (group) => group.shares.map((row) => row.person)
		const more = withShare(access, "Anna@x", share("Anna"), "sales@x")
		expect([people(more), ...more.groups.map(people)]).toEqual([["Ben@x"], ["Anna@x", "Ben@x"], []])
		const less = withShare(access, "Ben@x", null, "sales@x")
		expect([people(less), groupsWithShares(less)]).toEqual([["Ben@x"], []])
		expect(groupsWithShares(access).map((group) => group.full_name)).toEqual(["Sales"])
		expect(groupsWithShares({ shares: [] })).toEqual([])
	})

	it("warns only when everyone sees something", () => {
		expect(everyoneText("details")).toMatch(/title and place/)
		expect(everyoneText("busy")).toMatch(/busy/)
		expect(everyoneText("none")).toBe("")
		expect(everyoneText(null)).toBe("")
	})

	it("finds people by any part of name and address", () => {
		expect(matches(ben, "")).toBe(true)
		expect(matches(ben, "test BEN")).toBe(true)
		expect(matches(ben, "example")).toBe(true)
		expect(matches(ben, "ben anna")).toBe(false)
	})

	it("puts in, replaces and takes out one person", () => {
		const access = { shares: [share("Carla"), share("Ada", "busy_times")] }
		const names = (a) => a.shares.map((row) => `${row.full_name}:${row.set_by}`)
		expect(names(withShare(access, "Ben@x", share("Ben")))).toEqual(["Ben:request", "Carla:request", "Ada:busy_times"])
		expect(names(withShare(access, "Carla@x", share("Carla", "busy_times")))).toEqual(["Ada:busy_times", "Carla:busy_times"])
		expect(names(withShare(access, "Carla@x", null))).toEqual(["Ada:busy_times"])
		expect(names(access)).toEqual(["Carla:request", "Ada:busy_times"])
	})

	it("marks what was answered or asked", () => {
		expect(withoutRequest({ requests: [{ name: "a" }, { name: "b" }] }, "a").requests).toEqual([{ name: "b" }])
		expect(asRequested({ calendars: [ben, { ...ben, calendar: "c" }] }, "c").calendars.map((c) => c.requested)).toEqual([false, true])
	})
})
