import { describe, expect, it } from "vitest"
import { pick_tab } from "./tab_bridge.js"

describe("pick_tab", () => {
	it("is the visible ERP tab focused last", () => {
		expect(pick_tab([{ tab: "a", focused_at: 10 }, { tab: "b", focused_at: 30 }, { tab: "c", focused_at: 20 }])).toBe("b")
	})

	it("is nothing when no ERP tab is in front (another site is)", () => {
		expect(pick_tab([])).toBe(null)
		expect(pick_tab(undefined)).toBe(null)
	})
})
