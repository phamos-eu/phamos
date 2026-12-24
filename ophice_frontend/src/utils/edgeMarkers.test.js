import { describe, expect, it } from "vitest"
import { EDGE_MARGIN, edgeOrigin, edgeSpot, isInside, lineUpAtEdge, stackAtEdge } from "./edgeMarkers.js"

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

	/** The markers of people at these points, seen from my chip. */
	const markersOf = (chip, people, scale = 1) => people.map((at) => ({ at, scale, spot: edgeSpot(part, edgeOrigin(part, chip), at) }))
	const gap = (a, b) => Math.hypot(a.x - b.x, a.y - b.y)

	it("one marker alone stays on the line from my chip, its arrow points along it", () => {
		const [spot] = lineUpAtEdge(part, markersOf({ x: 600, y: 500 }, [{ x: 600, y: -400 }]))
		expect(spot).toMatchObject({ x: 600, y: part.top + EDGE_MARGIN })
		expect(spot.angle).toBeCloseTo(-90)
	})

	it("a smaller marker sits closer to the edge", () => {
		const [spot] = lineUpAtEdge(part, markersOf({ x: 600, y: 300 }, [{ x: 600, y: -400 }], 0.5))
		expect(spot.y).toBeCloseTo(part.top + EDGE_MARGIN / 2)
	})

	it("people in the same direction stand side by side, overlapping only slightly", () => {
		const spots = lineUpAtEdge(part, markersOf({ x: 600, y: 500 }, [{ x: 600, y: -400 }, { x: 602, y: -500 }, { x: 598, y: -600 }]))
		const xs = spots.map((s) => s.x).sort((a, b) => a - b)
		expect(xs[1] - xs[0]).toBeCloseTo(32)
		expect(xs[2] - xs[1]).toBeCloseTo(32)
		// Around where they are, and all on the edge.
		expect((xs[0] + xs[1] + xs[2]) / 3).toBeCloseTo(600, 0)
		for (const spot of spots) expect(spot.y).toBeCloseTo(part.top + EDGE_MARGIN)
	})

	it("a small card at the edge: markers stand beside it, or around the corner", () => {
		const search = { left: 112, right: 368, top: 62, bottom: 100 }
		const [beside] = lineUpAtEdge(part, markersOf({ x: 340, y: 500 }, [{ x: 340, y: -400 }]), [search])
		expect(beside).toMatchObject({ x: search.right + EDGE_MARGIN, y: part.top + EDGE_MARGIN })
		expect(beside.angle).toBeLessThan(-90)
		const [corner] = lineUpAtEdge(part, markersOf({ x: 140, y: 500 }, [{ x: 140, y: -400 }]), [search])
		expect(corner).toMatchObject({ x: part.left + EDGE_MARGIN, y: search.bottom + EDGE_MARGIN })
	})

	it("a crowd in one direction goes around the corner and past the card, nobody hidden", () => {
		const search = { left: 112, right: 368, top: 62, bottom: 100 }
		const crowd = Array.from({ length: 30 }, (_, i) => ({ x: 140 + i, y: -400 - i }))
		const spots = lineUpAtEdge(part, markersOf({ x: 140, y: 500 }, crowd), [search])
		for (const [i, a] of spots.entries()) {
			expect(inFrame(a)).toBe(true)
			expect(a.x > search.left && a.x < search.right && a.y > search.top && a.y < search.bottom).toBe(false)
			for (const b of spots.slice(i + 1)) expect(gap(a, b)).toBeGreaterThan(20)
		}
	})

	it("more people than the edge has room for still all stay on it", () => {
		const crowd = Array.from({ length: 300 }, (_, i) => ({ x: 600 + 5000 * Math.cos(i), y: 350 + 5000 * Math.sin(i) }))
		const spots = lineUpAtEdge(part, markersOf({ x: 600, y: 350 }, crowd))
		expect(spots.every(inFrame)).toBe(true)
	})

	it("walking a little moves the markers a little: no jumps", () => {
		const people = [{ x: 500, y: -400 }, { x: 560, y: -450 }, { x: 700, y: -300 }, { x: 1500, y: -200 }]
		let before = null
		for (let x = 300; x <= 900; x += 1) {
			const spots = lineUpAtEdge(part, markersOf({ x, y: 500 }, people)).map((s) => s.x).sort((a, b) => a - b)
			if (before) spots.forEach((s, i) => expect(Math.abs(s - before[i])).toBeLessThan(8))
			before = spots
		}
	})

	it("the nearest lies on top, the picked above all, and the markers keep their order", () => {
		const markers = [{ far: 2 }, { far: 9, picked: true }, { far: 30 }, { far: 1 }]
		expect(stackAtEdge(markers)).toEqual([2, 4, 1, 3])
		expect(markers.map((m) => m.far)).toEqual([2, 9, 30, 1])
		expect(stackAtEdge([])).toEqual([])
	})
})
