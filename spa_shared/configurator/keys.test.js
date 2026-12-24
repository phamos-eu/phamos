// Run with `yarn test` in configurator_frontend or `yarn test:spa` (vitest globals).
import { consumesKey, shortcut } from "./keys.js"

const key = (k, target = { tagName: "DIV" }, extra = {}) => shortcut({ key: k, target, ...extra })

describe("configurator keyboard", () => {
	it("maps the keys outside text fields", () => {
		expect(key("3")).toEqual({ action: "choose", index: 2 })
		expect(key("Enter")).toEqual({ action: "next" })
		expect(key("ArrowLeft")).toEqual({ action: "back" })
		expect(key("S")).toEqual({ action: "skip" })
		expect(key("?")).toEqual({ action: "why" })
		expect(key("Escape")).toEqual({ action: "escape" })
		expect(key("0")).toBe(null)
	})

	it("leaves text fields, buttons and shortcuts of the browser alone", () => {
		for (const target of [{ tagName: "TEXTAREA" }, { tagName: "INPUT", type: "text" }, { tagName: "INPUT", type: "date" },
			{ tagName: "SELECT" }, { tagName: "DIV", isContentEditable: true }]) {
			expect(key("ArrowLeft", target)).toBe(null)
			expect(key("s", target)).toBe(null)
			expect(key("1", target)).toBe(null)
			expect(key("Escape", target)).toEqual({ action: "escape" })
		}
		expect(key("1", { tagName: "INPUT", type: "checkbox" })).toEqual({ action: "choose", index: 0 })
		expect(key("Enter", { tagName: "BUTTON" })).toBe(null)
		expect(key("s", { tagName: "DIV" }, { metaKey: true })).toBe(null)
	})

	it("does nothing while a dialog is open (#2375)", () => {
		const inDialog = { tagName: "BUTTON", closest: (selector) => (selector === "dialog[open]" ? {} : null) }
		for (const name of ["1", "ArrowLeft", "s", "Enter", "Escape"]) expect(key(name, inDialog)).toBe(null)
	})

	it("leaves the arrow keys to radio groups (#2378)", () => {
		expect(key("ArrowLeft", { tagName: "INPUT", type: "radio" })).toBe(null)
		expect(key("2", { tagName: "INPUT", type: "radio" })).toEqual({ action: "choose", index: 1 })
	})

	it("leaves the arrow keys to a depth slider (#2381)", () => {
		expect(key("ArrowLeft", { tagName: "INPUT", type: "range" })).toBe(null)
		expect(key("ArrowLeft", { tagName: "BUTTON" })).toEqual({ action: "back" })
	})
})

describe("consumed keys (user test 2026-12-19)", () => {
	it("a digit, Enter, ←, S and ? are consumed, so they never type into a field the action focuses", () => {
		for (const k of ["2", "Enter", "ArrowLeft", "s", "?"]) expect(consumesKey(key(k))).toBe(true)
	})
	it("Esc and keys the page doesn't use stay native", () => {
		expect(consumesKey(key("Escape"))).toBe(false)
		expect(consumesKey(key("x"))).toBe(false)
		expect(consumesKey(key("2", { tagName: "INPUT", type: "date" }))).toBe(false)
	})
})
