import { beforeEach, describe, expect, it, vi } from "vitest"
import { createSSRApp, h } from "vue"
import { renderToString } from "@vue/server-renderer"

const call = vi.fn()
vi.mock("frappe-ui", () => ({ call: (...args) => call(...args), FeatherIcon: { props: ["name"], setup: (p) => () => h("i", { "data-icon": p.name }) } }))
vi.mock("@spa/composables/useUserRealtime.js", () => ({ useUserRealtime: () => ({}) }))
vi.mock("@spa/utils/datetime.js", () => ({ formatDate: (value) => value }))
vi.mock("@spa/utils/notify.js", () => ({ notify: { error: vi.fn() } }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))

const { today } = await import("../todayStore.js")
const { pile, stateOf, takeOrPutBack } = await import("../pileStore.js")

const space = { x: 2, y: 3, width: 10, height: 8 }
async function render(open) {
	const { default: PileLayer } = await import("./PileLayer.vue")
	return renderToString(createSSRApp(PileLayer, { space, tile: 40, cols: 60, rows: 40, open }))
}
const row = (todo, more = {}) => ({ todo, summary: `Text of ${todo}`, date: null, overdue: false, group: "late", taken: false, ...more })
const count = (html, id) => (html.match(new RegExp(`data-testid="${id}"`, "g")) || []).length

beforeEach(() => {
	call.mockReset()
	Object.assign(today, { items: [], suggestions: [], closed: false, loaded: true, failed: false })
	Object.assign(pile, { rows: Array.from({ length: 99 }, (_, i) => row(`t${i}`)), total: 2000, closed: false, loaded: true, failed: false, inside: [], box: null, saving: {} })
})

describe("my ToDo pile (#2498)", () => {
	it("shows readable sheets, edges and boxes while I am there", async () => {
		const html = await render(true)
		expect(count(html, "pile-sheet")).toBe(6)
		expect(count(html, "pile-edges")).toBe(1)
		expect(count(html, "pile-box")).toBe(8)
		expect(html).toContain("Text of t5")
		expect(html).not.toContain("Text of t6")
	})

	it("shows no text and nothing to click from afar", async () => {
		const html = await render(false)
		expect(html).not.toContain("Text of")
		expect(html).not.toContain("<button")
		expect(count(html, "pile-box")).toBe(8)
	})

	it("takes a ToDo onto today and puts it back", async () => {
		const [first] = pile.rows
		call.mockImplementation(async (method) => ({ items: method.endsWith(".plan_today") ? [{ todo: "t0", done: false }] : [], suggestions: [], closed: false }))
		const taking = takeOrPutBack(first)
		expect(stateOf(first)).toBe("taken") // at once, not after the answer
		await taking
		expect(stateOf(first)).toBe("taken")
		await takeOrPutBack(first)
		expect(stateOf(first)).toBe("")
		expect(call.mock.calls.map(([method, args]) => [method.split(".").pop(), args.todo])).toEqual([["plan_today", "t0"], ["unplan_today", "t0"]])
	})

	it("says why nothing can be taken once the day is closed", async () => {
		pile.closed = true
		expect(await render(true)).toContain("You have closed the day.")
	})
})
