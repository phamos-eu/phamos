import { describe, expect, it } from "vitest"
import { NEWEST_SHOWN, newestOnly, sharedSections } from "./sharedChats.js"

const titles = { onlyUs: "Only us", withOthers: "Also with others" }

describe("shared chats sections (#2468)", () => {
	it("Only us first, then Also with others, with their totals", () => {
		const data = { only_us: [{ channel: "a" }], with_others: [{ channel: "b" }], total_only_us: 1, total_with_others: 12 }
		expect(sharedSections(data, titles).map((s) => [s.key, s.title, s.rows.length, s.total])).toEqual([
			["only_us", "Only us", 1, 1],
			["with_others", "Also with others", 1, 12],
		])
	})

	it("shows the newest per section, every unread one, and counts the older chats", () => {
		const rows = (n, unread = 0) => Array.from({ length: n }, (_, i) => ({ channel: `c${i}`, unread: i < unread ? 1 : 0 }))
		const at = (only, others) => newestOnly([{ key: "only_us", ...only }, { key: "with_others", ...others }])
		const few = at({ rows: rows(2), total: 2 }, { rows: rows(NEWEST_SHOWN), total: NEWEST_SHOWN })
		expect([few.sections.map((s) => s.rows.length), few.older]).toEqual([[2, NEWEST_SHOWN], 0])
		// 25 in all, ten sent by the server, six unread.
		const many = at({ rows: rows(1), total: 1 }, { rows: rows(10, 6), total: 25 })
		expect([many.sections.map((s) => s.rows.length), many.older]).toEqual([[1, 6], 19])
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
