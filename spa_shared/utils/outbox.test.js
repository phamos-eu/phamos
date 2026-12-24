import { describe, expect, it } from "vitest"
import { pendingMessage, settle } from "./outbox.js"

describe("a message on its way", () => {
	const pending = pendingMessage({ user: "me@x", full_name: "Mia" }, "Hello")
	const answer = { name: "m2", owner: "me@x", text: "Hello" }

	it("looks like the server's rows", () => {
		expect(pending).toMatchObject({ owner: "me@x", full_name: "Mia", text: "Hello", replies: 0, pending: true })
		expect(pending.creation).toMatch(/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/)
	})
	it("keeps its place when the server answers", () => {
		expect(settle([{ name: "m1" }, pending, { name: "m3" }], pending.name, answer).map((m) => m.name)).toEqual(["m1", "m2", "m3"])
	})
	it("is not shown next to the server's row", () => {
		expect(settle([answer, pending], pending.name, answer)).toEqual([answer])
	})
	it("goes away if it failed", () => {
		expect(settle([{ name: "m1" }, pending], pending.name, null)).toEqual([{ name: "m1" }])
	})
})
