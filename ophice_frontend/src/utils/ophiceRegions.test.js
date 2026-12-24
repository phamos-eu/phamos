import { describe, expect, it } from "vitest"
import { covered, inLoaded, regionsOf, visibleTiles } from "./ophiceRegions.js"

describe("regions (#2432)", () => {
	it("turns the camera into the tiles it shows", () => {
		// Panned so tile (10, 5) sits at the view's top left, 20 px tiles, 400 × 200 px view.
		const tiles = visibleTiles({ pan: { x: -200, y: -100 }, origin: { x: 0, y: 0 }, tile: 20, width: 400, height: 200 })
		expect(tiles).toEqual({ x0: 10, y0: 5, x1: 30, y1: 15 })
		expect(visibleTiles({ pan: { x: 0, y: 0 }, origin: { x: 0, y: 0 }, tile: 0, width: 400, height: 200 })).toBeNull()
	})

	it("finds the regions of a view, never below zero", () => {
		expect(regionsOf({ x0: -3, y0: 5, x1: 41, y1: 19.9 }, 20)).toEqual([0, 0, 2, 0])
	})

	it("asks for more only when the view leaves what was loaded", () => {
		const loaded = [0, 0, 2, 1]
		expect(covered(loaded, { x0: 5, y0: 5, x1: 55, y1: 35 }, 20, 120, 80)).toBe(true)
		expect(covered(loaded, { x0: 5, y0: 5, x1: 65, y1: 35 }, 20, 120, 80)).toBe(false)
		expect(covered(null, { x0: 0, y0: 0, x1: 1, y1: 1 }, 20, 120, 80)).toBe(false)
		// Past the grid's last region there is nothing more: a 50 × 30 grid has regions 0–2 × 0–1.
		expect(covered(loaded, { x0: 0, y0: 0, x1: 300, y1: 300 }, 20, 50, 30)).toBe(true)
	})

	it("knows whether a chip is in the loaded regions", () => {
		expect(inLoaded([1, 1, 2, 2], 25, 59.5, 20)).toBe(true)
		expect(inLoaded([1, 1, 2, 2], 61, 30, 20)).toBe(false)
		expect(inLoaded(null, 999, 999, 20)).toBe(true)
	})
})
