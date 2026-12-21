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

	it("is wired to the same setters as before, and the people list is gone", () => {
		const page = readFileSync(join(HERE, "../views/Ophice.vue"), "utf8")
		const menu = page.slice(page.indexOf("<StatusMenu"), page.indexOf("</StatusMenu>"))
		expect(menu).toContain('@auto-cockpit="setAutoCockpit"')
		expect(menu).toContain('@hide="setHideDetails"')
		expect(menu).toContain(':auto-cockpit="autoCockpit"')
		expect(menu).toContain(':hide-details="hideDetails"')
		expect(page).not.toMatch(/PeopleSidebar/)
		expect(existsSync(join(HERE, "PeopleSidebar.vue"))).toBe(false)
		expect(page).toContain("<PersonSearch")
	})
})
