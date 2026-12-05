import { describe, expect, it } from "vitest"
import { aboutMinutes, answerKey, isShown, missingRequired, progressLabel, visibleAnswers } from "./followupModel.js"

const sections = [
	{ item: "Selling", questions: [{ key: "pain", item: "Selling", required: true }] },
	{
		item: null,
		questions: [
			{ key: "q1", required: true },
			{ key: "why", required: true, show_if: { q1: "y" } },
			{ key: "ai_tool", show_if: { ai_used: ["Partly", "Mostly"] } },
		],
	},
]

describe("follow-up questions", () => {
	it("keys block answers by item", () => {
		expect(answerKey({ key: "pain", item: "Selling" })).toBe("pain|Selling")
		expect(answerKey({ key: "q1", item: null })).toBe("q1")
	})

	it("shows a question only when its condition holds", () => {
		expect(isShown(sections[1].questions[1], { q1: "x" })).toBe(false)
		expect(isShown(sections[1].questions[1], { q1: "y" })).toBe(true)
		expect(isShown(sections[1].questions[2], { ai_used: "Mostly" })).toBe(true)
		expect(isShown({ show_if: { t: "Past years" } }, { t: ["Open orders", "Past years"] })).toBe(true)
		expect(isShown({ show_if: { t: "Past years" } }, { t: ["Open orders"] })).toBe(false)
	})

	it("lists missing required answers, hidden ones excluded", () => {
		expect(missingRequired(sections, { q1: "x" }).map((q) => q.key)).toEqual(["pain"])
		expect(missingRequired(sections, { q1: "y", "pain|Selling": "3" }).map((q) => q.key)).toEqual(["why"])
		expect(missingRequired(sections, { q1: "y", why: "Because", "pain|Selling": "3" })).toEqual([])
	})

	it("sends only answers of questions that show", () => {
		expect(visibleAnswers(sections, { q1: "x", why: "left over", "pain|Selling": "2", other: "x" })).toEqual({
			q1: "x",
			"pain|Selling": "2",
		})
	})

	it("says where the prospect is", () => {
		const __ = (text, args = []) => args.reduce((t, a, i) => t.replace(`{${i}}`, a), text)
		expect(progressLabel({ set_number: 2, set_count: 5, part: 1, part_count: 3 }, __)).toBe("Set 2 of 5 · part 1 of 3")
		expect(progressLabel({ set_number: 0, set_count: 5, part: 1, part_count: 1 }, __)).toBe("")
		expect(aboutMinutes(1, __)).toBe("About a minute")
		expect(aboutMinutes(3, __)).toBe("About 3 minutes")
	})
})
