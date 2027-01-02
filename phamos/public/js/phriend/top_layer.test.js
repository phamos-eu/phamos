import { describe, expect, it } from "vitest"
import { top_of } from "./top_layer.js"

const el = (...states) => ({ matches: (s) => states.includes(s) })
const page = ({ dialogs = [], popovers = [], full = null } = {}) => ({
	querySelectorAll: (s) => (s === "[popover]" ? popovers : dialogs),
	fullscreenElement: full,
})

describe("what the browser keeps on top (#2617)", () => {
	const host = el(":popover-open")
	it("is nothing on an ordinary page", () => {
		expect(top_of(page({ dialogs: [el()], popovers: [host] }), host)).toEqual({ dialog: null, above: false })
	})
	it("is the dialog opened last", () => {
		const [a, b] = [el(":modal"), el(":modal")]
		expect(top_of(page({ dialogs: [a, b] }), host)).toEqual({ dialog: b, above: true })
		expect(top_of(page({ dialogs: [a, b] }), host, a).dialog).toBe(a)
		expect(top_of(page({ dialogs: [b] }), host, a).dialog).toBe(b) // a was closed
	})
	it("is full screen or another popover", () => {
		expect(top_of(page({ full: el() }), host)).toEqual({ dialog: null, above: true })
		expect(top_of(page({ popovers: [el(":popover-open")] }), host).above).toBe(true)
	})
	it("survives a browser that doesn't know the states", () => {
		const old = { matches: () => { throw new SyntaxError("unknown") } }
		expect(top_of(page({ dialogs: [old], popovers: [old] }), host).above).toBe(false)
	})
})
