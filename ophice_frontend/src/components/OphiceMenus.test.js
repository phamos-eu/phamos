import { describe, expect, it, vi } from "vitest"
import { createSSRApp, h } from "vue"
import { renderToString } from "@vue/server-renderer"

vi.mock("frappe-ui", () => ({
	Dropdown: { setup: (_, { slots }) => () => h("div", slots.default?.()) },
	FeatherIcon: { props: ["name"], setup: (p) => () => h("i", { "data-icon": p.name }) },
}))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))

const cockpits = [{ route: "/personal-cockpit", title: "Personal Cockpit", logo: "x.png" }]
async function render(props) {
	const { default: OphiceMenus } = await import("./OphiceMenus.vue")
	const sizes = { cockpits: "open", tools: "open", view: "open", ...props.sizes }
	return renderToString(createSSRApp(OphiceMenus, { scales: [0.8, 1, 1.2], cockpits, canEditMap: true, ...props, sizes }))
}

describe("the menus at the right (#2496)", () => {
	it("are three, each with its own size", async () => {
		const html = await render({ sizes: { cockpits: "icon" } })
		expect([...html.matchAll(/data-testid="menu-(cockpits|tools|view)" data-size="(\w+)"/g)].map((m) => m[1] + m[2])).toEqual(["cockpitsicon", "toolsopen", "viewopen"])
		// Folded, a menu is one icon and nothing else.
		expect(html).not.toContain('data-testid="cockpit-shortcut"')
		expect(html).toContain('data-testid="areas-button"')
		expect(html).toContain("The map has its own zoom.")
	})

	it("are open or folded, nothing in between (#2563)", async () => {
		const buttons = (html) => [...html.matchAll(/data-testid="(menu-(?!cockpits|tools|view|handle)\w+)"/g)].map((m) => m[1])
		expect(buttons(await render({}))).toEqual(["menu-fold", "menu-fold", "menu-fold"])
		expect(buttons(await render({ sizes: { cockpits: "icon", tools: "icon", view: "icon" } }))).toEqual(["menu-icon", "menu-icon", "menu-icon"])
	})

	it("leave out what I may not use", async () => {
		const html = await render({ canEditMap: false, canBuild: false, canClaim: false, cockpits: [] })
		expect(html).not.toContain('data-testid="menu-tools"')
		expect(html).not.toContain('data-testid="menu-cockpits"')
		expect(html).toContain('data-testid="menu-view"')
	})

	it("hold nothing about me: that is on my own chip", async () => {
		const html = await render({})
		for (const id of ["status-button", "flag-button", "encounter-bell"]) expect(html).not.toContain(id)
	})
})
