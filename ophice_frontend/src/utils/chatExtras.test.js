import { describe, expect, it } from "vitest"
import { insertAt, insertMention, mentionAt, mentionChoices, mentionsIn, toggledReactions, extraArgs, pendingQuote, withReactions } from "@spa/utils/chatExtras.js"

const people = [
	{ user: "ann@x", full_name: "Ann Lee" },
	{ user: "bob@x", full_name: "Bob Stone" },
	{ user: "me@x", full_name: "Me Myself" },
]

describe("mentions", () => {
	it("finds the mention at the cursor only after a space or at the start", () => {
		expect(mentionAt("hi @an", 6)).toEqual({ start: 3, query: "an" })
		expect(mentionAt("@", 1)).toEqual({ start: 0, query: "" })
		expect(mentionAt("mail@ann", 8)).toBeNull()
		expect(mentionAt("hi @ann lee and", 15)).toBeNull()
	})

	it("offers the people by any word of their name, never me", () => {
		expect(mentionChoices(people, "le", "me@x").map((p) => p.user)).toEqual(["ann@x"])
		expect(mentionChoices(people, "", "me@x").map((p) => p.user)).toEqual(["ann@x", "bob@x"])
	})

	it("puts the full name in and tags only those still in the text", () => {
		const { text, caret } = insertMention("hi @an", { start: 3, query: "an" }, 6, people[0])
		expect(text).toBe("hi @Ann Lee ")
		expect(caret).toBe(12)
		const picked = new Map([["ann@x", people[0]], ["bob@x", people[1]]])
		expect(mentionsIn("hi @Ann Lee ", picked)).toEqual(["ann@x"])
	})
})

describe("emoji and reactions", () => {
	it("puts an emoji in at the cursor", () => {
		expect(insertAt("ab", 1, "🎉")).toEqual({ text: "a🎉b", caret: 3 })
	})

	it("gives and takes back my reaction", () => {
		const one = toggledReactions([], "👍", "me@x")
		expect(one).toEqual([{ emoji: "👍", count: 1, users: ["me@x"] }])
		const two = toggledReactions([{ emoji: "👍", count: 1, users: ["ann@x"] }], "👍", "me@x")
		expect(two[0].count).toBe(2)
		expect(toggledReactions(one, "👍", "me@x")).toEqual([])
	})
})

describe("what the server and the bubbles get (#2476)", () => {
	it("sends a quote and the people tagged, nothing when there is none", () => {
		expect(extraArgs(null)).toEqual({})
		expect(extraArgs({ reply_to: "m1", mentions: ["a@x"] })).toEqual({ reply_to: "m1", mentions: '["a@x"]' })
		expect(extraArgs({ mentions: [] })).toEqual({})
	})
	it("shows a short quote while sending", () => {
		expect(pendingQuote({ quote: { name: "m1", text: "x".repeat(200) } }).text).toHaveLength(140)
		expect(pendingQuote({})).toBeNull()
	})
	it("changes the reactions of one message only", () => {
		const list = [{ name: "a", reactions: [] }, { name: "b" }]
		expect(withReactions(list, "a", () => [{ emoji: "👍", count: 1, users: ["me"] }])[0].reactions).toHaveLength(1)
		expect(withReactions(list, "a", () => [])[1]).toBe(list[1])
	})
})
