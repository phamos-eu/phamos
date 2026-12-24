import { describe, expect, it, vi } from "vitest"
import { createSSRApp, h } from "vue"
import { renderToString } from "@vue/server-renderer"

vi.mock("frappe-ui", () => ({
	Button: { setup: (_, { slots, attrs }) => () => h("button", attrs, slots.default?.()) },
	FeatherIcon: { setup: () => () => h("i") },
}))
vi.mock("@spa/components/UserAvatar.vue", () => ({ default: { setup: () => () => h("b") } }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))

const NOW = 1000000
async function render(notice) {
	const { default: BurnNotice } = await import("./BurnNotice.vue")
	const full = { with: "cara@x", full_name: "Cara Muster", deadline: NOW + 300000, total: 600, burn_by_me: false, burn_by_peer: false, state: "", ...notice }
	return renderToString(createSSRApp(BurnNotice, { notice: full, now: NOW }))
}

describe("a chat that can still be burned (PM, 2026-12-23)", () => {
	it("is only a small flame when nobody asks, with the time left", async () => {
		const html = await render({})
		expect(html).toContain('data-testid="burn-flame"')
		expect(html).not.toContain('data-testid="burn-question"')
		expect(html).toContain("--share:0.5")
		expect(html).toContain("You can still burn it together for 5 min.")
	})

	it("asks by itself when the other one wants to burn it", async () => {
		const html = await render({ burn_by_peer: true })
		expect(html).toContain("Cara would like to burn your last chat")
		expect(html).toContain('data-testid="burn-yes"')
		expect(html).toContain('data-testid="burn-keep"')
	})

	it("stays out of the way while I wait for the answer", async () => {
		const html = await render({ burn_by_me: true })
		expect(html).toContain("Waiting for Cara")
		expect(html).not.toContain('data-testid="burn-question"')
	})

	it("says when it is gone", async () => {
		expect(await render({ burn_by_me: true, state: "burned" })).toContain("The chat with Cara is gone.")
	})
})
