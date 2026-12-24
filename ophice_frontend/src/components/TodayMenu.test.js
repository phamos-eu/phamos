import { beforeEach, describe, expect, it, vi } from "vitest"
import { createSSRApp, h } from "vue"
import { renderToString } from "@vue/server-renderer"

vi.mock("frappe-ui", () => ({ call: vi.fn(), FeatherIcon: { props: ["name"], setup: (p) => () => h("i", { "data-icon": p.name }) } }))
vi.mock("@spa/composables/useUserRealtime.js", () => ({ useUserRealtime: () => ({}) }))
vi.mock("@spa/utils/notify.js", () => ({ notify: { error: vi.fn() } }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))

const { timer } = await import("@spa/timerStore.js")
const { today } = await import("../todayStore.js")

async function render(size) {
	const { default: TodayMenu } = await import("./TodayMenu.vue")
	return renderToString(createSSRApp(TodayMenu, { size }))
}
const item = (todo, more = {}) => ({ todo, summary: todo, done: false, overdue: false, project: null, task: null, ...more })
const running = { state: "running", goal: "Call Ben", project_name: "One", expected_time: 3600, elapsed_seconds: 1060 }

beforeEach(() => {
	Object.assign(timer, { state: { available: true, session: null }, loaded: true, loadedAt: Date.now() })
	Object.assign(today, { items: [], suggestions: [], others: 0, closed: false, loaded: true, failed: false })
})

describe('the "Today" menu (#2489)', () => {
	it("holds no timer: that is a menu of its own (PM, 2026-12-24)", async () => {
		timer.state.session = running
		for (const size of ["icon", "strip", "open"]) {
			const html = await render(size)
			expect(html).not.toContain("0:42")
			expect(html).not.toContain("Start timer")
		}
	})

	it("lists the priorities with what is done and marks the one the timer runs for", async () => {
		timer.state.session = running
		today.items = [item("Call Ben"), item("Write offer"), item("Old", { done: true })]
		const html = await render("open")
		expect(html).toContain("1 of 3 done")
		expect(html.match(/data-testid="today-running"/g)).toHaveLength(1)
		// Not for the running one, not for the done one.
		expect(html.match(/data-testid="today-play"/g)).toHaveLength(1)
	})

	it("keeps my other open ToDos in view, also once something is planned, but not on a closed day", async () => {
		today.suggestions = [
			{ todo: "t1", summary: "Pay invoice", reason: "overdue" },
			{ todo: "t2", summary: "Some day", reason: "" },
		]
		for (const items of [[], [item("Call Ben")], Array.from({ length: 7 }, (_, i) => item(`n${i}`))]) {
			today.items = items
			const html = await render("open")
			expect(html.match(/data-testid="today-suggestion"/g)).toHaveLength(2)
			expect(html).toContain('data-testid="today-add-input"')
		}
		Object.assign(today, { items: [], suggestions: [], closed: true })
		const html = await render("open")
		expect(html).toContain("Done for the day.")
		expect(html).not.toContain('data-testid="today-add-input"')
	})

	it("says how many more there are when it lists the first ones only", async () => {
		Object.assign(today, { suggestions: [{ todo: "t1", summary: "Pay invoice", reason: "" }], others: 2000 })
		const html = await render("open")
		expect(html).toContain(">2000<")
		expect(html).toContain("Type to find the other 1999.")
		today.others = 1
		expect(await render("open")).not.toContain('data-testid="today-more"')
	})

	it("says overdue on the small line, so the name keeps the width, and no more once it is done", async () => {
		today.items = [item("Call Ben", { overdue: true })]
		expect(await render("open")).toMatch(/data-testid="today-work"[^>]*>(<!--.*?-->)*<span[^>]*>overdue</)
		today.items = [item("Call Ben", { overdue: true, done: true })]
		expect(await render("open")).not.toContain("overdue")
	})

	it("works without an Employee: priorities, no play buttons", async () => {
		timer.state = { available: false, session: null }
		today.items = [item("Call Ben")]
		const html = await render("open")
		expect(html).toContain("Call Ben")
		expect(html).not.toContain('data-testid="today-play"')
	})
})
