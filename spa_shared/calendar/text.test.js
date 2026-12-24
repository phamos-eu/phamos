import { daysTitle, entryTitle, readOnlyText, sogoDayUrl, splitLinks, stateText, updatedText, whenText } from "./text.js"

const at = (day, hours = 0, minutes = 0) => new Date(2026, 11, day, hours, minutes)

beforeEach(() => {
	globalThis.window = { frappe: { boot: { lang: "en-GB" } } }
})
afterEach(() => {
	delete globalThis.window
})

describe("words of the calendar", () => {
	it("names the days shown", () => {
		expect(daysTitle(["2026-12-24"])).toMatch(/Thursday.*24 December 2026/)
		expect(daysTitle(["2026-12-21", "2026-12-27"])).toMatch(/^21\s?–\s?27 December 2026$/)
	})

	it("says when an appointment takes place", () => {
		expect(whenText({ start: at(24, 9), end: at(24, 10, 5) })).toMatch(/24 December 2026, 09:00–10:05$/)
		expect(whenText({ start: at(24, 9), end: at(24, 9) })).toMatch(/, 09:00$/)
		expect(whenText({ start: at(24, 22), end: at(25, 2) })).toMatch(/24 December 2026, 22:00 – .*25 December 2026, 02:00$/)
		expect(whenText({ allDay: true, start: at(24), end: at(25) })).toMatch(/24 December 2026, all day$/)
		expect(whenText({ allDay: true, start: at(22), end: at(25) })).toMatch(/22 December 2026 – .*24 December 2026$/)
	})

	it("says how old the copy is", () => {
		expect(updatedText(at(24, 9, 0), at(24, 9, 0))).toBe("Updated just now")
		expect(updatedText(at(24, 9, 0), at(24, 9, 1))).toBe("Updated 1 minute ago")
		expect(updatedText(at(24, 9, 0), at(24, 9, 4))).toBe("Updated 4 minutes ago")
		expect(updatedText(at(24, 9, 0), at(24, 11, 0))).toBe("Updated at 09:00")
	})

	it("links web addresses only, without the full stop after them", () => {
		expect(splitLinks("Join https://meet.example.com/a?b=1. Bye")).toEqual([
			{ text: "Join " },
			{ text: "https://meet.example.com/a?b=1", href: "https://meet.example.com/a?b=1" },
			{ text: ". Bye" },
		])
		expect(splitLinks("javascript:alert(1)")).toEqual([{ text: "javascript:alert(1)" }])
		expect(splitLinks("")).toEqual([])
	})

	it("calls an appointment without details busy", () => {
		expect(entryTitle({ title: "Standup" })).toBe("Standup")
		expect(entryTitle({ title: "" })).toBe("No title")
		expect(entryTitle({ title: "", busy_only: true })).toBe("Busy")
	})

	it("opens SOGo at the day", () => {
		expect(sogoDayUrl("https://mail/SOGo/so/a/Calendar/view", at(4))).toBe("https://mail/SOGo/so/a/Calendar/view#!/calendar/day/20261204")
	})

	it("says where an appointment is on its way to Mailcow", () => {
		expect(stateText({ state: "sending" })).toBe("Sending…")
		expect(stateText({ state: "failed", sync_error: "503" })).toBe("Not saved")
		expect(stateText({ sync_error: "503" })).toBe("The last change did not reach Mailcow")
		// while it is sent again, the old error no longer counts
		expect(stateText({ state: "sending", sync_error: "503" })).toBe("Sending…")
		expect(stateText({ state: "draft" })).toBe("")
		expect(stateText({})).toBe("")
	})

	it("says why an appointment can't be changed, and nothing for my own", () => {
		expect(readOnlyText({ read_only: "repeating" })).toBe("Repeating appointments can only be changed in SOGo.")
		expect(readOnlyText({ read_only: null })).toBe("")
		expect(readOnlyText({ read_only: "other" })).toBe("")
	})
})
