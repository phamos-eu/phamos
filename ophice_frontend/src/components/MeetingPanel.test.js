import { describe, expect, it, vi } from "vitest"
import { createSSRApp, h } from "vue"
import { renderToString } from "@vue/server-renderer"

// #2445: a refused or failed join_call must not leave the panel on "Joining the call…".
vi.mock("frappe-ui", () => ({
	Button: { setup: (_, { slots, attrs }) => () => h("button", attrs, slots.default?.()) },
	FeatherIcon: { setup: () => () => h("i") },
}))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text) => text }))
vi.mock("./VideoCall.vue", () => ({ default: { setup: () => () => h("div", { "data-testid": "video" }) } }))

async function render(area) {
	const { default: MeetingPanel } = await import("./MeetingPanel.vue")
	return renderToString(createSSRApp(MeetingPanel, { area, rect: { x: 0, y: 0, w: 400, h: 300 }, bounds: { x: 0, y: 0, w: 1000, h: 800 } }))
}

describe("meeting panel, joining the call (#2445)", () => {
	it("says it is joining while the room is on its way", async () => {
		const html = await render({ name: "a", title: "Garden", has_call: 1 })
		expect(html).toContain('data-testid="meeting-joining"')
		expect(html).not.toContain("meeting-call-retry")
	})

	it("shows why it could not join and offers to try again", async () => {
		const html = await render({ name: "a", title: "Garden", has_call: 1, call_error: "Step into the area to join its call." })
		expect(html).toContain("Step into the area to join its call.")
		expect(html).toContain('data-testid="meeting-call-retry"')
		expect(html).not.toContain('data-testid="meeting-joining"')
	})
})
