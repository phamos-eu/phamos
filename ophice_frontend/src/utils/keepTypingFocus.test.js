import { describe, expect, it } from "vitest"
import { OWN_ACTION_MS, focusTaken } from "./keepTypingFocus.js"

const el = (tagName) => ({ tagName })

describe("focusTaken (#2414)", () => {
	it("gives the cursor back when a frame took it, as Jitsi does on join", () => {
		expect(focusTaken(el("IFRAME"), 5000)).toBe(true)
	})
	it("gives it back when it went nowhere (the page)", () => {
		expect(focusTaken(el("BODY"), 5000)).toBe(true)
		expect(focusTaken(null, 5000)).toBe(true)
	})
	it("leaves it when I clicked elsewhere or pressed Esc or Tab just before", () => {
		expect(focusTaken(el("BODY"), OWN_ACTION_MS - 1)).toBe(false)
		expect(focusTaken(el("IFRAME"), 0)).toBe(false)
	})
	it("leaves it when another field got it", () => {
		expect(focusTaken(el("INPUT"), 5000)).toBe(false)
		expect(focusTaken(el("TEXTAREA"), 5000)).toBe(false)
		expect(focusTaken(el("BUTTON"), 5000)).toBe(false)
	})
})
