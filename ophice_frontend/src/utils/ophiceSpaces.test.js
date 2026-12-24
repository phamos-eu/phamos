import { describe, expect, it } from "vitest"
import { placeDefault, spaceAt, tileRect } from "./ophiceSpaces.js"

describe("tileRect", () => {
	it("covers both tiles, whichever way the drag went", () => {
		expect(tileRect([5.4, 6.9], [2.1, 3.2], 40, 25)).toEqual({ x: 2, y: 3, width: 4, height: 4 })
	})
	it("stays on the grid", () => {
		expect(tileRect([-3, -1], [99, 99], 40, 25)).toEqual({ x: 0, y: 0, width: 40, height: 25 })
	})
})

describe("spaceAt", () => {
	const spaces = [{ name: "a", x: 0, y: 0, width: 10, height: 8 }, { name: "b", x: 10, y: 0, width: 5, height: 5 }]
	it("finds the space under a point; edges belong to the space on their right", () => {
		expect(spaceAt(spaces, 9.99, 7.5).name).toBe("a")
		expect(spaceAt(spaces, 10, 0).name).toBe("b")
		expect(spaceAt(spaces, 12, 6)).toBe(null)
	})
})

describe("placeDefault", () => {
	const sizes = { Team: [20, 15] }
	it("uses the type's default size at the clicked tile", () => {
		expect(placeDefault({ x: 3, y: 4 }, "Team", sizes, 80, 50)).toEqual({ x: 3, y: 4, width: 20, height: 15 })
	})
	it("moves back onto the grid and never gets bigger than it", () => {
		expect(placeDefault({ x: 70, y: 45 }, "Team", sizes, 80, 50)).toEqual({ x: 60, y: 35, width: 20, height: 15 })
		expect(placeDefault({ x: 0, y: 0 }, "Team", sizes, 10, 10)).toEqual({ x: 0, y: 0, width: 10, height: 10 })
	})
})
