import { describe, expect, it } from "vitest"
import { sharedSections } from "./sharedChats.js"

const titles = { onlyUs: "Only us", withOthers: "Also with others" }

describe("shared chats sections (#2468)", () => {
	it("Only us first, then Also with others, with their totals", () => {
		const data = { only_us: [{ channel: "a" }], with_others: [{ channel: "b" }], total_only_us: 1, total_with_others: 12 }
		expect(sharedSections(data, titles).map((s) => [s.key, s.title, s.rows.length, s.total])).toEqual([
			["only_us", "Only us", 1, 1],
			["with_others", "Also with others", 1, 12],
		])
	})

	it("nothing before an answer", () => {
		expect(sharedSections(null, titles)).toEqual([])
	})

	it("missing lists count as empty", () => {
		expect(sharedSections({}, titles).map((s) => [s.rows, s.total])).toEqual([
			[[], 0],
			[[], 0],
		])
	})
})
