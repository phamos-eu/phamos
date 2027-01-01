import { describe, expect, it } from "vitest"
import { phriendStart } from "./phriendStart.js"

// Phriend's place on the map until it is dragged (#2559).
describe("phriendStart", () => {
	it("stands left of the menus", () => {
		expect(phriendStart(76, 1024)).toEqual({ right: 100, bottom: 24 })
		expect(phriendStart(300, 1024)).toEqual({ right: 324, bottom: 24 })
	})
	it("stands left of the menu icons on a phone", () => {
		expect(phriendStart(54, 375)).toEqual({ right: 78, bottom: 24 })
	})
	it("stays on a phone's screen, clear of the zoom card, when a menu is open", () => {
		expect(phriendStart(300, 375)).toEqual({ right: 24, bottom: 24 })
	})
})
