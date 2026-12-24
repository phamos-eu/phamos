import { beforeEach, describe, expect, it, vi } from "vitest"
import { createSSRApp, h } from "vue"
import { renderToString } from "@vue/server-renderer"

vi.mock("frappe-ui", () => ({ call: vi.fn(), FeatherIcon: { props: ["name"], setup: (p) => () => h("i", { "data-icon": p.name }) } }))
vi.mock("@spa/components/timesheet/TimerControl.vue", () => ({ default: { props: ["startButton"], setup: (p) => () => h("b", { "data-start": String(p.startButton) }, "timer control") } }))
vi.mock("@spa/composables/useUserRealtime.js", () => ({ useUserRealtime: () => ({}) }))
vi.mock("@spa/utils/notify.js", () => ({ notify: { error: vi.fn() } }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))

const { timer } = await import("@spa/timerStore.js")
const { today } = await import("../todayStore.js")

async function render(size, props = {}) {
	const { default: TodayMenu } = await import("./TodayMenu.vue")
	return renderToString(createSSRApp(TodayMenu, { size, ...props }))
}
const item = (todo, more = {}) => ({ todo, summary: todo, done: false, overdue: false, project: null, task: null, ...more })
const running = { state: "running", goal: "Call Ben", project_name: "One", expected_time: 3600, elapsed_seconds: 1060 } // 42:20 left: a slow import must not cross a minute

beforeEach(() => {
	Object.assign(timer, { state: { available: true, session: null }, loaded: true, loadedAt: Date.now() })
	Object.assign(today, { items: [], suggestions: [], others: 0, closed: false, loaded: true, failed: false })
})

describe('the "Today" menu (#2489)', () => {
	it("shows the running time in every size", async () => {
		timer.state.session = running
		expect(await render("icon")).toContain("0:42")
		expect(await render("strip")).toContain("0:42")
		expect(await render("open")).toContain("timer control")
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

	it("works without an Employee: priorities, no timer and no play buttons", async () => {
		timer.state = { available: false, session: null }
		today.items = [item("Call Ben")]
		const html = await render("open")
		expect(html).toContain("Call Ben")
		expect(html).not.toContain("timer control")
		expect(html).not.toContain('data-testid="today-play"')
		// It says why, instead of just showing nothing.
		expect(html).toContain("Timers need an active Employee linked to your user.")
	})
})

describe("the reminder on the Today menu (#2494)", () => {
	const idle = { available: true, session: null, can_start: true, idle_since: "2026-12-24 10:00:00", server_now: "2026-12-24 10:45:00" }
	const reminds = (html) => html.includes("ophice-today--reminds")

	it("shows one line with the button that solves it and Not now, and no second start button", async () => {
		timer.state = idle
		const html = await render("open", { remind: true })
		expect(reminds(html)).toBe(true)
		expect(html).toContain("No timer for 45 min")
		expect(html.match(/data-testid="timer-reminder-act"[^>]*>([^<]*)</)[1]).toBe("Start")
		expect(html).toContain('data-testid="timer-reminder-not-now"')
		expect(html).toContain('data-start="false"')
	})

	it("only changes its colour when folded or a strip, with the line as tooltip", async () => {
		timer.state = idle
		for (const size of ["icon", "strip"]) {
			const html = await render(size, { remind: true })
			expect(reminds(html)).toBe(true)
			expect(html).toMatch(/title="(Today: )?No timer for 45 min"/)
			expect(html).not.toContain('data-testid="timer-reminder"')
		}
	})

	it("offers the break while I am away, and to stop a timer well over its time", async () => {
		timer.state = { available: true, session: { ...running, name: "TR-1" } }
		const button = (html) => html.match(/data-testid="timer-reminder-act"[^>]*>([^<]*)</)?.[1]
		expect(button(await render("open", { remind: true }))).toBeUndefined()
		expect(button(await render("open", { remind: true, status: { kind: "away", since: "x", until: new Date(Date.now() + 1000).toISOString() } }))).toBe("Pause")
		timer.state = { available: true, session: { ...running, name: "TR-1", elapsed_seconds: 3600 + 20 * 60 } }
		const over = await render("open", { remind: true })
		expect(button(over)).toBe("Stop")
		expect(over).toContain("20 min over the expected time")
	})

	it("looks as always when the switch is off or I have no timer", async () => {
		timer.state = idle
		const off = await render("open", { remind: false })
		expect(reminds(off)).toBe(false)
		expect(off).toContain('data-start="true"')
		expect(off).not.toContain("Timers need an active Employee")
		timer.state = { available: false, session: null }
		expect(reminds(await render("open", { remind: true }))).toBe(false)
	})
})
