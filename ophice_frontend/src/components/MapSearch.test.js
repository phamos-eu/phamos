import { describe, expect, it, vi } from "vitest"
import { readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { createSSRApp, h } from "vue"
import { renderToString } from "@vue/server-renderer"

vi.mock("frappe-ui", () => ({ call: vi.fn(), FeatherIcon: { setup: () => () => h("i") } }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text) => text }))
const HERE = dirname(fileURLToPath(import.meta.url))

async function rootClass(props) {
	const { default: MapSearch } = await import("./MapSearch.vue")
	const html = await renderToString(createSSRApp(MapSearch, props))
	return html.match(/<div[^>]*data-testid="map-search"[^>]*>/)[0]
}

describe("the search and a call with one person (#2448)", () => {
	it("goes behind the call's window, and is in front without a call", async () => {
		expect(await rootClass({ behind: true })).toContain("map-search--behind")
		expect(await rootClass({ behind: false })).not.toContain("map-search--behind")
	})

	it("comes to the front again while I am in it", () => {
		const source = readFileSync(join(HERE, "MapSearch.vue"), "utf8")
		expect(source).toMatch(/\.map-search--behind:not\(:focus-within\)\s*{\s*z-index: var\(--ophice-z-map-overlay\)/)
	})

	it("the page says when a call is open", () => {
		const page = readFileSync(join(HERE, "../views/Ophice.vue"), "utf8")
		expect(page).toContain(':behind="bubbleList.some(isCallBubble)"')
	})
})
