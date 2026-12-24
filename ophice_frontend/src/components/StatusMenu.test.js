import { describe, expect, it, vi } from "vitest"
import { existsSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { createSSRApp, h } from "vue"
import { renderToString } from "@vue/server-renderer"

// #2448: the people list is gone; its two settings live in the status menu, unchanged.
vi.mock("frappe-ui", () => ({
	Button: { setup: (_, { slots }) => () => h("button", slots.default?.()) },
	FeatherIcon: { setup: () => () => h("i") },
	FormControl: { setup: () => () => h("input") },
}))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text) => text }))
vi.mock("../utils/ophiceTime.js", () => ({
	fromLocalInput: () => null,
	myZone: () => "Europe/Berlin",
	toLocalInput: () => "",
	tomorrowAt: () => new Date(),
}))
const HERE = dirname(fileURLToPath(import.meta.url))

async function render(props) {
	const { default: StatusMenu } = await import("./StatusMenu.vue")
	return renderToString(createSSRApp(StatusMenu, { status: null, onSave: async () => {}, ...props }))
}
const checked = (html, id) => new RegExp(`<input[^>]*data-testid="${id}"[^>]*checked`).test(html) || new RegExp(`<input[^>]*checked[^>]*data-testid="${id}"`).test(html)

describe("status menu settings (#2448)", () => {
	it("shows both settings with their current values", async () => {
		const on = await render({ autoCockpit: true, hideDetails: true })
		expect(on).toContain("Open cockpits in their spaces")
		expect(on).toContain("Hide my details")
		expect(checked(on, "auto-cockpit")).toBe(true)
		expect(checked(on, "hide-details")).toBe(true)
		const off = await render({ autoCockpit: false, hideDetails: false })
		expect(checked(off, "auto-cockpit")).toBe(false)
		expect(checked(off, "hide-details")).toBe(false)
	})

	it("holds my flag and the chat notifications, from the old sidebar (#2496)", async () => {
		const html = await render({ bell: "muted" })
		expect(html).toContain('data-testid="flag-button"')
		expect(html).toContain("Chat notifications muted")
		const planted = await render({ flag: { color: "red", pattern: "plain" } })
		expect(planted).toContain('data-testid="flag-planted"')
		expect(planted).not.toContain('data-testid="flag-button"')
	})

	it("opens from my chip only, with my timesheet timer in it (#2496)", () => {
		const page = readFileSync(join(HERE, "../views/Ophice.vue"), "utf8")
		const menu = page.slice(page.indexOf("<StatusMenu"), page.indexOf("</StatusMenu>"))
		expect(menu).toContain("<MyTimesheet />")
		for (const wire of ['@flag-place="startFlagPlacing"', '@flag-drag="onFlagDrag"', '@bell="clickBell"', ':at="statusAt"']) expect(menu).toContain(wire)
		// Planted, the dragged row is gone before its `dragend`: the drop itself ends the drag and
		// closes the dialog. A cancelled drag or a refused spot leaves it open, to try again.
		const drop = page.slice(page.indexOf("function onFlagDrop("), page.indexOf("function upsertFlag("))
		expect(drop).toContain("onFlagDrag(false)")
		expect(drop).toMatch(/if \(plantFlag\(.*\)\) statusOpen\.value = false/)
		expect(page.slice(page.indexOf("function onFlagDrag("), page.indexOf("function startFlagPlacing("))).not.toContain("statusOpen")
		expect(page).not.toMatch(/OphiceSidebar/)
		expect(existsSync(join(HERE, "OphiceSidebar.vue"))).toBe(false)
	})

	it("is wired to the same setters as before, and the people list is gone", () => {
		const page = readFileSync(join(HERE, "../views/Ophice.vue"), "utf8")
		const menu = page.slice(page.indexOf("<StatusMenu"), page.indexOf("</StatusMenu>"))
		expect(menu).toContain('@auto-cockpit="setAutoCockpit"')
		expect(menu).toContain('@hide="setHideDetails"')
		expect(menu).toContain(':auto-cockpit="autoCockpit"')
		expect(menu).toContain(':hide-details="hideDetails"')
		expect(page).not.toMatch(/PeopleSidebar/)
		expect(existsSync(join(HERE, "PeopleSidebar.vue"))).toBe(false)
		expect(page).toContain("<MapSearch")
	})
})
