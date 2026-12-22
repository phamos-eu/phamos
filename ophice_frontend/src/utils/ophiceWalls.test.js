import { describe, expect, it } from "vitest"
import { inWall, throughWalls } from "./ophiceWalls.js"

const vault = { x: 10, y: 10, width: 6, height: 4 }

describe("closed areas are walls (#2442)", () => {
	it("a step into a wall stops at its edge", () => {
		expect(throughWalls([vault], { x: 8.9, y: 11 }, { x: 9.6, y: 11 })).toEqual({ x: 8.9, y: 11 })
	})
	it("a diagonal step slides along the wall", () => {
		expect(throughWalls([vault], { x: 8.9, y: 9 }, { x: 9.6, y: 9.8 })).toEqual({ x: 9.6, y: 9 })
	})
	it("outside every wall nothing changes", () => {
		expect(throughWalls([vault], { x: 1, y: 1 }, { x: 2, y: 2 })).toEqual({ x: 2, y: 2 })
		expect(throughWalls([], { x: 1, y: 1 }, { x: 12, y: 12 })).toEqual({ x: 12, y: 12 })
	})
	it("a chip already inside may walk out", () => {
		expect(inWall([vault], 12, 11)).toBe(true)
		expect(throughWalls([vault], { x: 12, y: 11 }, { x: 12, y: 9 })).toEqual({ x: 12, y: 9 })
	})
})
