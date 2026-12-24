import { describe, expect, it } from "vitest"
import { boxLines, boxesFor, pileOf, pileOwner, sizeOf } from "./todoPile.js"

describe("the ToDo piles (#2498)", () => {
	it("shows a small number of ToDos as it is, without boxes", () => {
		const pile = pileOf({ late: 3, today: 2, week: 0, other: 4 })
		expect(pile.columns.map((c) => c.count)).toEqual([3, 2, 0, 4])
		expect([pile.total, pile.boxes]).toEqual([9, []])
	})

	it("puts at most 99 on the piles, what is due now first", () => {
		const { columns, total, boxes } = pileOf({ late: 930, today: 30, week: 5, other: 1037 })
		expect(columns.map((c) => c.count)).toEqual([64, 30, 5, 0])
		expect(columns.map((c) => c.all)).toEqual([930, 30, 5, 1037])
		expect(total).toBe(2002)
		expect(boxes.reduce((sum, n) => sum + n, 0)).toBe(2002 - 99)
	})

	it("needs as few boxes as possible, the smallest of 20", () => {
		expect(boxesFor(0)).toEqual([])
		expect(boxesFor(99)).toEqual([])
		expect(boxesFor(150)).toEqual([20, 20, 11])
		expect(boxesFor(2000)).toEqual([100, 100, 100, 100, 500, 500, 500, 1])
		expect(boxesFor(2745)).toEqual([20, 20, 100, 500, 2000, 6])
	})

	it("gives every box one of the four sizes, for its colour", () => {
		expect([1, 20, 100, 500, 2000].map(sizeOf)).toEqual([20, 20, 100, 500, 2000])
	})

	it("puts boxes that do not fit into another line", () => {
		expect(boxLines([20, 20, 20], 70, 4)).toBe(1)
		expect(boxLines([20, 20, 20], 67, 4)).toBe(2)
		expect(boxLines([], 67, 4)).toBe(0)
	})

	it("belongs to personal spaces only", () => {
		expect(pileOwner({ space_type: "Personal", owners: [{ user: "a" }] })).toBe("a")
		expect(pileOwner({ space_type: "Personal", owners: [] })).toBe("")
		expect(pileOwner({ space_type: "Team", owners: [{ user: "a" }] })).toBe("")
	})
})
