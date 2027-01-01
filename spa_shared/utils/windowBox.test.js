import { describe, expect, it } from "vitest"
import { centeredSize, resizedBox } from "./windowBox.js"

const BOX = { left: 100, top: 100, width: 400, height: 300 }
const MIN = { width: 220, height: 150 }

describe("resizing a floating window", () => {
	it("by the corner bottom right the top left stays", () => {
		expect(resizedBox(BOX, "se", 50, -20, MIN)).toEqual({ left: 100, top: 100, width: 450, height: 280 })
	})
	it("by the corner top left the bottom right stays", () => {
		expect(resizedBox(BOX, "nw", -30, 40, MIN)).toEqual({ left: 70, top: 140, width: 430, height: 260 })
	})
	it("an edge changes one direction only", () => {
		expect(resizedBox(BOX, "e", 10, 99, MIN)).toEqual({ ...BOX, width: 410 })
	})
	it("never smaller than allowed, and the opposite side still stays", () => {
		expect(resizedBox(BOX, "nw", 999, 999, MIN)).toEqual({ left: 280, top: 250, width: 220, height: 150 })
	})
})

describe("resizing a centered frame", () => {
	const SIZE = { width: 600, height: 400 }
	const ROOM = { width: 1000, height: 700 }

	it("grows on both sides, whichever side is dragged", () => {
		expect(centeredSize(SIZE, "e", 50, 99, MIN, ROOM)).toEqual({ width: 700 })
		expect(centeredSize(SIZE, "w", -50, 99, MIN, ROOM)).toEqual({ width: 700 })
		expect(centeredSize(SIZE, "s", 99, -30, MIN, ROOM)).toEqual({ height: 340 })
		expect(centeredSize(SIZE, "n", 99, 30, MIN, ROOM)).toEqual({ height: 340 })
	})
	it("a corner changes both directions", () => {
		expect(centeredSize(SIZE, "nw", -10, -20, MIN, ROOM)).toEqual({ width: 620, height: 440 })
	})
	it("never smaller than allowed", () => {
		expect(centeredSize(SIZE, "se", -999, -999, MIN, ROOM)).toEqual(MIN)
	})
	it("is full once it reaches its room, also when the room is smaller than the smallest size", () => {
		expect(centeredSize(SIZE, "se", 200, 999, MIN, ROOM)).toEqual({ width: "full", height: "full" })
		expect(centeredSize({ width: 200, height: 400 }, "e", -5, 0, MIN, { width: 200, height: 700 })).toEqual({ width: 200 })
	})
})
