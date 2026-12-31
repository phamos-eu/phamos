import { onCalendarKey } from "./keys.js"

function press(key, values = {}, more = {}) {
	const done = []
	const event = { key, target: { tagName: "DIV" }, preventDefault: () => done.push("prevented"), ...values }
	const calendar = { day: "2026-12-31", step: 7, goTo: (day) => done.push(`go ${day}`) }
	for (const name of ["refresh", "begin", "removeSelected", "closeSelected"]) calendar[name] = () => done.push(name)
	return [onCalendarKey(event, calendar, more), ...done]
}

describe("onCalendarKey", () => {
	it("pages, refreshes, creates, deletes and closes", () => {
		expect(press("ArrowRight")).toEqual([true, "prevented", "go 2027-01-07"])
		expect(press("ArrowLeft")).toEqual([true, "prevented", "go 2026-12-24"])
		expect(press("t")).toEqual([true, "prevented", "go "])
		expect(["r", "N", "Delete", "Escape"].map((key) => press(key)[2])).toEqual(["refresh", "begin", "removeSelected", "closeSelected"])
	})

	it("leaves typing, the browser's own keys and handled ones alone", () => {
		for (const values of [{ target: { tagName: "INPUT" } }, { metaKey: true }, { shiftKey: true }, { defaultPrevented: true }]) {
			expect(press("r", values)).toEqual([false])
		}
		expect(press("x")).toEqual([false])
	})

	it("goes on working after a click on a checkbox (#2482)", () => {
		expect(press("Escape", { target: { tagName: "INPUT", type: "checkbox" } })).toEqual([true, "prevented", "closeSelected"])
	})

	it("knows the keys of the page around it", () => {
		expect(press("p", {}, { p: () => {} })[0]).toBe(true)
	})
})
