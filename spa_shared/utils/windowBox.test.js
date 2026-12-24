import { describe, expect, it } from "vitest"
import { resizedBox } from "./windowBox.js"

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
