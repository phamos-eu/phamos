import { describe, expect, it } from "vitest"
import { boxLines, boxesFor, pileOwner, sheetStep, sizeOf } from "./todoPile.js"

describe("the ToDo piles (#2498)", () => {
	it("needs as few boxes as possible, the smallest of 20", () => {
		expect(boxesFor(0)).toEqual([])
		expect(boxesFor(7)).toEqual([7])
		expect(boxesFor(51)).toEqual([20, 20, 11])
		expect(boxesFor(1982)).toEqual([20, 20, 20, 20, 100, 100, 100, 100, 500, 500, 500, 2])
		expect(boxesFor(2620)).toEqual([20, 100, 500, 2000])
	})

	it("lets a high pile fit by moving its sheets closer together", () => {
		expect(sheetStep(3, 64, 46, 200)).toBe(4)
		expect(sheetStep(20, 64, 46, 84)).toBe(2)
		expect(sheetStep(20, 64, 46, 20)).toBe(1)
		expect(sheetStep(0, 16, 12, 20)).toBe(2)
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
