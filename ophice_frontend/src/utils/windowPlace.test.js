import { describe, expect, it } from "vitest"
import { parsePlace, parseSize, placeOf, placeStyle, sizeStyle } from "./windowPlace.js"

const room = { width: 1000, height: 800 }

describe("a card one can drag", () => {
	it("is remembered from the nearest sides", () => {
		expect(placeOf({ left: 900, top: 20, width: 64, height: 300 }, room)).toEqual({ x: "right", dx: 36, y: "top", dy: 20 })
		expect(placeOf({ left: 30, top: 700, width: 64, height: 40 }, room)).toEqual({ x: "left", dx: 30, y: "bottom", dy: 60 })
	})

	it("never leaves the map", () => {
		expect(placeOf({ left: 2000, top: -50, width: 64, height: 40 }, room)).toEqual({ x: "right", dx: 4, y: "top", dy: 4 })
		// Higher than the map: its top, with the handle, stays in reach.
		expect(placeOf({ left: 5, top: 5, width: 64, height: 900 }, room)).toMatchObject({ y: "top", dy: 4 })
		expect(placeStyle({ x: "right", dx: 36, y: "top", dy: 20 }, { width: 64, height: 300 })).toEqual({
			right: "max(4px, min(36px, 100% - 68px))",
			top: "max(4px, min(20px, 100% - 304px))",
		})
	})

	it("has a size of its own when it can be resized, never bigger than the map (#2481)", () => {
		expect(sizeStyle({ width: 940, height: 600 })).toEqual({ width: "min(940px, 100% - 8px)", height: "min(600px, 100% - 8px)" })
		expect(parseSize('{"width":500,"height":400,"more":1}')).toEqual({ width: 500, height: 400 })
		for (const text of [null, "", "nope", "{}", '{"width":-1,"height":4}', '{"width":"1px"}']) expect(parseSize(text)).toBe(null)
	})

	it("ignores anything else that was stored", () => {
		expect(parsePlace('{"x":"left","dx":3,"y":"top","dy":4,"more":1}')).toEqual({ x: "left", dx: 3, y: "top", dy: 4 })
		for (const text of [null, "", "nope", "{}", '{"x":"up","dx":1,"y":"top","dy":1}']) expect(parsePlace(text)).toBe(null)
	})
})
