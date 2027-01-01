import { describe, expect, it } from "vitest"
import { menuSizesFrom } from "./menuSizes.js"

describe("the sizes of the map's menus (#2563)", () => {
	const defaults = { timer: "open", tools: "icon", view: "icon" }

	it("a menu left as the compact strip is folded to one icon", () => {
		expect(menuSizesFrom({ timer: "strip", tools: "strip", view: "open" }, defaults)).toEqual({ timer: "icon", tools: "icon", view: "open" })
	})

	it("anything else stored is ignored", () => {
		for (const stored of [null, {}, [], { timer: "huge", other: "open" }]) expect(menuSizesFrom(stored, defaults)).toEqual(defaults)
	})
})
