import { describe, expect, it } from "vitest"
import { parse_drafts } from "./drafts.js"

describe("reports that didn't go out yet (#2617)", () => {
	it("keeps several, only this user's", () => {
		const stored = JSON.stringify([{ id: "a", user: "me" }, { id: "b", user: "you" }, { id: "c", user: "me" }])
		expect(parse_drafts(stored, "me").map((d) => d.id)).toEqual(["a", "c"])
	})
	it("reads a single draft from before", () => {
		expect(parse_drafts(JSON.stringify({ title: "t", user: "me" }), "me")).toEqual([{ id: "old", title: "t", user: "me" }])
	})
	it("survives nothing and a broken value", () => {
		for (const stored of [null, "", "{", "null"]) expect(parse_drafts(stored, "me")).toEqual([])
	})
})
