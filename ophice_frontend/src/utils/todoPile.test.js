import { describe, expect, it } from "vitest"
import { boxLines, boxesFor, edgeAt, mySpaceOf, pileColumns, pileFrame, pileHeights, sizeOf, splitBox } from "./todoPile.js"

const counts = (boxes) => boxes.map((b) => b.count)
const rows = (n, more = {}) => Array.from({ length: n }, (_, i) => ({ todo: `t${i}`, group: "late", taken: false, ...more }))

describe("the boxes next to the pile (#2498)", () => {
	it("needs none up to 99 ToDos", () => {
		expect(boxesFor(0)).toEqual([])
		expect(boxesFor(99)).toEqual([])
		expect(boxesFor(100)).toEqual([{ start: 99, count: 1 }])
	})

	it("starts with boxes of 20 and holds 2,000 open ToDos in eight boxes", () => {
		expect(counts(boxesFor(150))).toEqual([20, 20, 11])
		expect(counts(boxesFor(2000))).toEqual([100, 100, 100, 100, 500, 500, 500, 1])
		expect(counts(boxesFor(2745))).toEqual([20, 20, 100, 500, 2000, 6])
		expect(counts(boxesFor(2099))).toEqual([2000])
	})

	it("covers every ToDo once, without gaps, also after opening every box", () => {
		const spread = (box) => (splitBox(box) || []).flatMap(spread).concat(splitBox(box) ? [] : [box])
		for (const total of [100, 598, 599, 2000, 5432]) {
			const leaves = boxesFor(total).flatMap(spread)
			let next = 99
			for (const { start, count } of leaves) {
				expect(start).toBe(next)
				expect(count).toBeLessThanOrEqual(100)
				next += count
			}
			expect(next).toBe(total)
		}
	})

	it("opens a big box into the size before", () => {
		expect(counts(splitBox({ start: 99, count: 2000 }))).toEqual([500, 500, 500, 500])
		expect(counts(splitBox({ start: 99, count: 500 }))).toEqual([100, 100, 100, 100, 100])
		expect(splitBox({ start: 99, count: 100 })).toBeNull()
		expect(splitBox({ start: 99, count: 20 })).toBeNull()
	})

	it("gives every box one of the four sizes, for its colour", () => {
		expect([1, 20, 100, 500, 2000].map(sizeOf)).toEqual([20, 20, 100, 500, 2000])
	})

	it("shows a box of 20 without any edges: all of it can be read", () => {
		const columns = pileColumns(rows(20, { group: null }), true)
		expect(columns.map((c) => [c.sheets.length, c.edges.length])).toEqual(Array(4).fill([5, 0]))
	})
})

describe("the piles", () => {
	it("shows six readable sheets per pile, the rest as edges, and what I took on top of them", () => {
		const [late, today] = pileColumns([...rows(9), { todo: "mine", group: "late", taken: true }, ...rows(2, { group: "today" })], false)
		expect(late.sheets.map((r) => r.todo)).toEqual(["mine", "t0", "t1", "t2", "t3", "t4", "t5"])
		expect(late.edges).toHaveLength(3)
		expect([today.sheets.length, today.edges.length]).toEqual([2, 0])
	})

	it("spreads a box over four columns in its order", () => {
		const columns = pileColumns(rows(100, { group: null }), true)
		expect(columns.map((c) => c.sheets.length + c.edges.length)).toEqual([25, 25, 25, 25])
		expect(columns[1].sheets[0].todo).toBe("t25")
	})

	it("fits the highest pile into the space", () => {
		const columns = pileColumns(rows(99), false)
		for (const height of [150, 200, 400]) {
			const { sheet, edge } = pileHeights(columns, height, 20)
			expect(6 * sheet + 93 * edge).toBeLessThanOrEqual(height + 0.001)
		}
		expect(pileHeights(pileColumns(rows(3), false), 300, 20)).toEqual({ sheet: 20, edge: 3 })
	})

	it("spreads out to a readable size on a big map, and stays on the map", () => {
		const space = { x: 30, y: 49, width: 10, height: 8 }
		const grid = { cols: 75, rows: 57 }
		expect(pileFrame(space, 15, false, grid, 1440)).toEqual({ left: 450, top: 735, width: 150, height: 120, spread: false })
		expect(pileFrame(space, 15, true, grid, 1440)).toEqual({ left: 225, top: 57 * 15 - 340, width: 600, height: 340, spread: true })
		expect(pileFrame({ ...space, x: 0, y: 0 }, 15, true, grid, 375)).toMatchObject({ left: 0, top: 0, width: 351 })
		// Zoomed in, the space itself is big enough.
		expect(pileFrame(space, 60, true, grid, 1440)).toMatchObject({ width: 600, height: 480, spread: false })
	})

	it("puts boxes that do not fit into another line", () => {
		expect(boxLines([20, 20, 20], 70, 4)).toBe(1)
		expect(boxLines([20, 20, 20], 67, 4)).toBe(2)
		expect(boxLines([], 67, 4)).toBe(0)
	})

	it("finds the edge under the pointer", () => {
		expect(edgeAt(100, 100, 50, 10)).toBe(0)
		expect(edgeAt(149, 100, 50, 10)).toBe(9)
		expect(edgeAt(500, 100, 50, 10)).toBe(9)
		expect(edgeAt(100, 100, 0, 0)).toBe(-1)
	})

	it("belongs to my personal space only", () => {
		const spaces = [
			{ name: "team", space_type: "Team", owners: [{ user: "a" }] },
			{ name: "ben", space_type: "Personal", owners: [{ user: "b" }] },
			{ name: "anna", space_type: "Personal", owners: [{ user: "a" }] },
		]
		expect(mySpaceOf(spaces, "a").name).toBe("anna")
		expect(mySpaceOf(spaces, "c")).toBeNull()
		expect(mySpaceOf(spaces, undefined)).toBeNull()
	})
})
