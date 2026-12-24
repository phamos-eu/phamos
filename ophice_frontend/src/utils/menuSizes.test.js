import { readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { describe, expect, it } from "vitest"
import { meetingSizes } from "./menuSizes.js"

describe("the menus in a meeting (#2489)", () => {
	it("start as strips, so they leave the video free; folded ones stay folded", () => {
		const sizes = { timer: "open", today: "open", cockpits: "strip", tools: "icon" }
		expect(meetingSizes(sizes)).toEqual({ timer: "strip", today: "strip", cockpits: "strip", tools: "icon" })
		// My own sizes are not touched: they are back after the meeting.
		expect(sizes.timer).toBe("open")
	})

	it("each meeting starts anew, and nothing I open in one is stored", () => {
		const page = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "../views/Ophice.vue"), "utf8")
		expect(page).toMatch(/watch\(inTiles, \(on\) => on && \(callSizes\.value = meetingSizes\(wideSizes\.value\)\)/)
		const set = page.slice(page.indexOf("function setMenuSize("), page.indexOf("localStorage.setItem(MENUS_KEY"))
		expect(set).toMatch(/if \(inTiles\.value\) \{[\s\S]*?callSizes\.value = [\s\S]*?return/)
	})
})
