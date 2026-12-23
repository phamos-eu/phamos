import { describe, expect, it } from "vitest"
import { covers, slideOff } from "./ophiceStep.js"

const MIN = 0.8
const GRID = { cols: 20, rows: 20 }

describe("covers", () => {
	it("is true on top of an online chip, false next to it or on an offline one", () => {
		expect(covers([{ x: 5, y: 5 }], { x: 5.3, y: 5 }, MIN)).toBe(true)
		expect(covers([{ x: 5, y: 5 }], { x: 6, y: 5 }, MIN)).toBe(false)
		expect(covers([{ x: 5, y: 5, offline: true }], { x: 5, y: 5 }, MIN)).toBe(false)
	})
})

// #2356: walking over someone is allowed; a stop on top of them slides on, so no chip hides another.
describe("slideOff", () => {
	it("leaves a spot that covers nobody where it is", () => {
		expect(slideOff({ x: 3, y: 3 }, [1, 0], [{ x: 5, y: 5 }], MIN, GRID)).toEqual({ x: 3, y: 3 })
	})

	it("slides a chip that stopped on someone further along the way it walked", () => {
		const others = [{ x: 5, y: 5 }]
		const spot = slideOff({ x: 5.2, y: 5 }, [1, 0], others, MIN, GRID)
		expect(spot.y).toBe(5)
		expect(spot.x).toBeGreaterThan(5.2)
		expect(covers(others, spot, MIN)).toBe(false)
		expect(spot.x - 5).toBeLessThan(MIN + 0.11)
	})

	it("slides past a row of chips standing close together", () => {
		const others = [{ x: 5, y: 5 }, { x: 5.7, y: 5 }, { x: 6.4, y: 5 }]
		const spot = slideOff({ x: 5, y: 5 }, [1, 0], others, MIN, GRID)
		expect(covers(others, spot, MIN)).toBe(false)
	})

	it("walks right when the direction is unknown", () => {
		const spot = slideOff({ x: 5, y: 5 }, [0, 0], [{ x: 5, y: 5 }], MIN, GRID)
		expect(spot.x).toBeGreaterThan(5)
		expect(spot.y).toBe(5)
	})

	it("stays on the grid and gives up after maxTiles", () => {
		expect(slideOff({ x: 19, y: 5 }, [1, 0], [{ x: 19, y: 5 }], MIN, GRID)).toEqual({ x: 19, y: 5 })
	})

	it("stops where keep refuses the next step (the edge of a meeting space)", () => {
		const spot = slideOff({ x: 5, y: 5 }, [1, 0], [{ x: 5, y: 5 }], MIN, { ...GRID, keep: (s) => s.x <= 5.3 })
		expect(spot.x).toBeCloseTo(5.3)
		expect(spot.x).toBeLessThanOrEqual(5.3)
	})

	it("ignores offline chips", () => {
		expect(slideOff({ x: 5, y: 5 }, [1, 0], [{ x: 5, y: 5, offline: true }], MIN, GRID)).toEqual({ x: 5, y: 5 })
	})
})
