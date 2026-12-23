import { describe, expect, it } from "vitest"
import { EDGE_MARGIN, edgeOrigin, edgeSpot, isInside } from "./edgeMarkers.js"

const part = { left: 100, top: 50, width: 1000, height: 600 }
const inFrame = (spot) =>
	spot.x >= part.left + EDGE_MARGIN - 0.001 &&
	spot.x <= part.left + part.width - EDGE_MARGIN + 0.001 &&
	spot.y >= part.top + EDGE_MARGIN - 0.001 &&
	spot.y <= part.top + part.height - EDGE_MARGIN + 0.001

describe("markers for people off the visible map", () => {
	it("someone straight above my chip is marked straight above it, wherever I stand", () => {
		for (const x of [200, 600, 1000]) {
			const origin = edgeOrigin(part, { x, y: 500 })
			const spot = edgeSpot(part, origin, { x, y: -400 })
			expect(spot.x).toBeCloseTo(x)
			expect(spot.y).toBeCloseTo(part.top + EDGE_MARGIN)
			expect(spot.angle).toBeCloseTo(-90)
		}
	})

	it("sits on the line from my chip to them, at the edge", () => {
		const chip = { x: 250, y: 500 }
		const at = { x: 1450, y: 200 }
		const spot = edgeSpot(part, edgeOrigin(part, chip), at)
		expect(spot.x).toBeCloseTo(part.left + part.width - EDGE_MARGIN)
		expect((spot.y - chip.y) / (spot.x - chip.x)).toBeCloseTo((at.y - chip.y) / (at.x - chip.x))
	})

	it("my chip under a card or off the window: markers stay in the frame and spread out", () => {
		for (const chip of [{ x: 300, y: 700 }, { x: -900, y: 2000 }]) {
			const origin = edgeOrigin(part, chip)
			expect(isInside(part, origin)).toBe(true)
			const [a, b] = [{ x: 150, y: 1000 }, { x: 900, y: 1000 }].map((at) => edgeSpot(part, origin, at))
			expect(inFrame(a) && inFrame(b)).toBe(true)
			expect(b.x - a.x).toBeGreaterThan(60)
		}
	})

	it("my chip right at the edge: the marker never leaves the frame", () => {
		const origin = edgeOrigin(part, { x: 102, y: 52 })
		for (const at of [{ x: -50, y: 300 }, { x: 102, y: -20 }, { x: 5000, y: 60 }, { x: 60, y: 20 }]) {
			expect(inFrame(edgeSpot(part, origin, at))).toBe(true)
		}
	})
})
