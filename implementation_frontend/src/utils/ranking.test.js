// Run with `yarn test:spa` (vitest globals, see personal_frontend/vitest.config.js).
import { moved, sameOrder } from "./ranking.js"

const items = [{ name: "a" }, { name: "b" }, { name: "c" }]
const names = (list) => list.map((item) => item.name).join("")

describe("ranking", () => {
	it("moves one item up or down and stops at the ends", () => {
		expect(names(moved(items, 2, -1))).toBe("acb")
		expect(names(moved(items, 0, 1))).toBe("bac")
		expect(names(moved(items, 0, -1))).toBe("abc")
		expect(names(moved(items, 2, 1))).toBe("abc")
		expect(names(items)).toBe("abc")
	})

	it("knows when nothing has moved", () => {
		expect(sameOrder(items, [...items])).toBe(true)
		expect(sameOrder(items, moved(items, 0, 1))).toBe(false)
	})
})
