import { describe, expect, it } from "vitest"
import { DOUBLE_MS, DOUBLE_SLOP, clampSpot, isDoubleClick, keepsContextMenu, spotAt, walkGesture, walkStep } from "./ophiceWalk.js"

const rightClick = (extra = {}) => ({ button: 2, clientX: 100, clientY: 100, ...extra })

describe("Ophice: walk with the right mouse button (#2311)", () => {
	it("a right click walks; with Shift it runs", () => {
		expect(walkGesture(rightClick())).toEqual({ run: false })
		expect(walkGesture(rightClick({ shiftKey: true }))).toEqual({ run: true })
	})

	it("the left button never walks, not even Ctrl+click on a Mac (a context menu with button 0)", () => {
		expect(walkGesture(rightClick({ button: 0 }))).toBeNull()
		expect(walkGesture(rightClick({ button: 0, ctrlKey: true }))).toBeNull()
	})

	it("Ctrl, ⌘ or Alt with the right click does not walk", () => {
		expect(walkGesture(rightClick({ ctrlKey: true }))).toBeNull()
		expect(walkGesture(rightClick({ metaKey: true }))).toBeNull()
		expect(walkGesture(rightClick({ altKey: true }))).toBeNull()
	})

	it("a right press that moved like a drag is not a click", () => {
		expect(walkGesture(rightClick(), { x: 98, y: 101 })).toEqual({ run: false })
		expect(walkGesture(rightClick(), { x: 90, y: 100 })).toBeNull()
	})

	it("the browser menu stays on my chip, panels and inputs, not on the ground or other chips", () => {
		const at = (match) => ({ closest: (selector) => (selector.includes(match) ? {} : null) })
		expect(keepsContextMenu(at("my-chip"))).toBe(true)
		expect(keepsContextMenu(at("data-no-pan"))).toBe(true)
		expect(keepsContextMenu(at("input"))).toBe(true)
		expect(keepsContextMenu({ closest: () => null })).toBe(false)
		expect(keepsContextMenu(null)).toBe(false)
	})
})

describe("Ophice: walking to a spot (#2107)", () => {
	it("finds the map spot under the pointer, chip centred on it", () => {
		const view = { panX: 10, panY: 20, originX: 5, originY: 5, tile: 40 }
		// 135 − 10 − 5 = 120 px = 3 tiles; minus half a chip.
		expect(spotAt(135, 145, view)).toEqual({ x: 2.5, y: 2.5 })
		expect(spotAt(1, 1, { ...view, tile: 0 })).toBeNull()
	})

	it("keeps the target on the grid", () => {
		expect(clampSpot({ x: -3, y: 50 }, 40, 25)).toEqual({ x: 0, y: 24 })
	})

	it("walks a step towards the target and arrives within one step", () => {
		const first = walkStep({ x: 0, y: 0 }, { x: 3, y: 4 }, 1)
		expect(first.x).toBeCloseTo(0.6)
		expect(first.y).toBeCloseTo(0.8)
		expect(first.arrived).toBe(false)
		expect(walkStep({ x: 2.8, y: 3.8 }, { x: 3, y: 4 }, 1)).toEqual({ x: 3, y: 4, arrived: true, stuck: false })
	})

	it("slides along a chip that blocks one axis", () => {
		// A chip right of me blocks x, y stays free.
		const isFree = (from, to) => to.x < 0.5
		const step = walkStep({ x: 0, y: 0 }, { x: 3, y: 3 }, 1, isFree)
		expect(step.x).toBe(0)
		expect(step.y).toBeCloseTo(Math.SQRT1_2)
		expect(step.stuck).toBe(false)
	})

	it("checks the second axis from where the first one left the chip", () => {
		const seen = []
		walkStep({ x: 0, y: 0 }, { x: 3, y: 4 }, 1, (from, to) => (seen.push([from, to]), true))
		expect(seen[1][0].x).toBeCloseTo(0.6)
		expect(seen[1][0].y).toBe(0)
	})

	it("a frame with no or negative time waits: not stuck, never backwards", () => {
		expect(walkStep({ x: 1, y: 1 }, { x: 3, y: 3 }, 0)).toEqual({ x: 1, y: 1, arrived: false, stuck: false })
		expect(walkStep({ x: 1, y: 1 }, { x: 3, y: 3 }, -0.02)).toEqual({ x: 1, y: 1, arrived: false, stuck: false })
	})

	it("is stuck when both axes are blocked, also right before the target", () => {
		expect(walkStep({ x: 1, y: 1 }, { x: 3, y: 3 }, 1, () => false)).toEqual({ x: 1, y: 1, arrived: false, stuck: true })
		expect(walkStep({ x: 2.9, y: 3 }, { x: 3, y: 3 }, 1, () => false)).toEqual({ x: 2.9, y: 3, arrived: false, stuck: true })
	})
})

describe("Ophice: a double right-click runs (#2416)", () => {
	const first = { x: 100, y: 100, t: 1000 }

	it("counts a second click close in time and place", () => {
		expect(isDoubleClick(first, { x: 104, y: 98, t: 1250 })).toBe(true)
		expect(isDoubleClick(first, { x: 100 + DOUBLE_SLOP, y: 100, t: 1000 + DOUBLE_MS })).toBe(true)
	})

	it("is not a double click without a first one", () => {
		expect(isDoubleClick(null, first)).toBe(false)
	})

	it("is not a double click when too slow or too far", () => {
		expect(isDoubleClick(first, { x: 100, y: 100, t: 1000 + DOUBLE_MS + 1 })).toBe(false)
		expect(isDoubleClick(first, { x: 100, y: 100 + DOUBLE_SLOP + 1, t: 1100 })).toBe(false)
	})

	it("never counts a click from before the first one", () => {
		expect(isDoubleClick(first, { x: 100, y: 100, t: 900 })).toBe(false)
	})
})
