import { describe, expect, it, vi } from "vitest"
import { createSSRApp } from "vue"
import { renderToString } from "@vue/server-renderer"
import { keepsContextMenu } from "../utils/ophiceWalk.js"

vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))

const spaces = ["Sales", "HR"].map((space_name, i) => ({
	name: `s${i}`, space_name, x: i * 10, y: 0, width: 5, height: 5, space_type: "Team Room", color: "", owners: [],
}))
async function buttons(props) {
	const { default: SpaceLayer } = await import("./SpaceLayer.vue")
	const html = await renderToString(createSSRApp(SpaceLayer, { spaces, cols: 40, rows: 40, tile: 20, ...props }))
	return [...html.matchAll(/<button[^>]*data-testid="space-name"[^>]*>.*?<\/button>/g)].map(([button]) => button)
}

describe("the name of a space (#2482)", () => {
	it("is a button only where there is a calendar, and never while editing", async () => {
		const named = { s0: { user: "sales@example.com", full_name: "Sales" } }
		const found = await buttons({ named })
		expect(found).toHaveLength(1)
		expect(found[0]).toContain("Sales")
		expect(found[0]).toContain('type="button"')
		expect(found[0]).toContain("data-pans")
		expect(await buttons({})).toEqual([])
		expect(await buttons({ named, editing: true })).toEqual([])
	})

	it("says what a click does, and which calendar is open", async () => {
		const named = {
			s0: { user: "sales@example.com", full_name: "Sales" },
			s1: { user: "hr@example.com", full_name: "HR" },
		}
		const [sales, hr] = await buttons({ named, shownCalendar: "hr@example.com" })
		expect(sales).toContain('title="Show the calendar of Sales\n')
		expect(sales).toContain('aria-label="Show the calendar of Sales"')
		expect(sales).not.toContain("aria-haspopup")
		expect(sales).toContain('aria-pressed="false"')
		expect(hr).toContain('aria-pressed="true"')
	})

	it("walks with the right button like the ground around it", () => {
		const under = (attributes) => ({ closest: (selectors) => selectors.split(",").some((s) => s.trim().startsWith("button") && !(s.includes(":not([data-pans])") && attributes.includes("data-pans"))) || null })
		expect(keepsContextMenu(under(["data-pans"]))).toBe(false)
		expect(keepsContextMenu(under([]))).toBe(true)
	})
})
