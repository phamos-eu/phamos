import { beforeEach, describe, expect, it, vi } from "vitest"
import { createSSRApp, effectScope, h, nextTick, reactive } from "vue"
import { renderToString } from "@vue/server-renderer"

// A ToDo and the time on it (#2495): the line below a priority, and the ToDo in the start and stop form.
const call = vi.fn()
const stub = (tag) => ({ setup: (_, { slots }) => () => h(tag, slots.default?.()) })
vi.mock("frappe-ui", () => ({ call: (...args) => call(...args), FeatherIcon: stub("i") }))
vi.mock("@spa/composables/useUserRealtime.js", () => ({ useUserRealtime: () => ({}) }))
vi.mock("@spa/components/timesheet/TimerControl.vue", () => ({ default: { setup: () => () => h("b") } }))
vi.mock("@spa/utils/datetime.js", () => ({
	toDatetimeLocalValue: () => "",
	formatForApi: () => "",
	parseDatetimeLocalValue: () => null,
	parseSystemDatetimeToUserDate: () => null,
}))
vi.mock("@spa/utils/notify.js", () => ({ notify: { error: vi.fn() } }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))

const { timer } = await import("@spa/timerStore.js")
const { today } = await import("../todayStore.js")
const { default: TodayMenu } = await import("./TodayMenu.vue")
const { default: StartTimerDialog } = await import("@spa/components/timesheet/StartTimerDialog.vue")
const { default: StopTimerDialog } = await import("@spa/components/timesheet/StopTimerDialog.vue")

const item = (todo, more = {}) => ({ todo, summary: `Do ${todo}`, done: false, overdue: false, ...more })
const NOW = "2026-12-24 12:00:00"
// 17 minutes and 40 seconds: a slow import must not cross a minute.
const session = { name: "TR-1", state: "running", goal: "x", todo: "t1", todo_open: true, from_time: "2026-12-24 11:42:00", elapsed_seconds: 1060, expected_time: 3600 }

function render(component, props = {}) {
	const app = createSSRApp(component, props)
	app.provide("timerInline", true)
	for (const name of ["Button", "Dialog", "FormControl", "ErrorMessage"]) app.component(name, stub("div"))
	return renderToString(app)
}
/** The component's own state, without a page around it. */
function setup(component, props) {
	vi.spyOn(console, "warn").mockImplementation(() => {})
	const state = effectScope().run(() => component.setup(props, { emit() {}, expose() {}, attrs: {}, slots: {} }))
	vi.restoreAllMocks()
	return state
}
const sent = (method) => call.mock.calls.find(([name]) => name.endsWith(`.${method}`))?.[1]

beforeEach(() => {
	call.mockReset()
	call.mockResolvedValue({})
	Object.assign(timer, { state: { available: true, session: null, server_now: NOW }, loaded: true, loadedAt: Date.now() })
	Object.assign(today, { items: [], suggestions: [], others: 0, closed: false, loaded: true, failed: false })
})

describe("the line below a priority", () => {
	/** What each priority says below its text; null without a line. */
	async function lines() {
		const rows = (await render(TodayMenu, { size: "open" })).split('data-testid="today-item"').slice(1)
		return rows.map((row) => row.match(/data-testid="today-work"[^>]*>(.*?)<\/div>/)?.[1].replace(/<!--.*?-->|<[^>]*>/g, "|").replace(/\|+/g, "|") ?? null)
	}

	it("says what it belongs to and my time on it today, and is not there without either", async () => {
		today.items = [item("t1", { project_name: "Ophice", task_subject: "The map", seconds_today: 4800 }), item("t2", { seconds_today: 0 }), item("t3", { seconds_today: 600 })]
		expect(await lines()).toEqual(["|Ophice › The map|1:20 today|", null, "|0:10 today|"])
	})

	it("counts up for the ToDo the timer was started from, only for that one", async () => {
		timer.state.session = session
		today.items = [item("t1", { seconds_today: 4800 }), item("t2", { seconds_today: 600 })]
		expect(await lines()).toEqual(["|1:37 today|", "|0:10 today|"])
	})

	it("does not count last night's hours of a forgotten timer as today", async () => {
		timer.state.session = { ...session, from_time: "2026-12-23 18:00:00", elapsed_seconds: 64800 }
		today.items = [item("t1", { seconds_today: 600 })]
		expect(await lines()).toEqual(["|0:10 today|"])
	})

	it("is read again once the timer stopped: its time is booked now", async () => {
		timer.state.session = session
		setup(TodayMenu, reactive({ size: "open" }))
		timer.state = { available: true, session: null, server_now: NOW }
		await nextTick()
		expect(call.mock.calls.map(([name]) => name)).toEqual(["phamos.api.ophice_today.get_today"])
	})

	it("counts a stop that waits for the time-limit decision once, and is read again for it", async () => {
		const stopped = { ...session, state: "limit_exceeded" }
		timer.state.session = session
		setup(TodayMenu, reactive({ size: "open" }))
		timer.state = { available: true, session: stopped, server_now: NOW }
		await nextTick()
		expect(call.mock.calls.map(([name]) => name)).toEqual(["phamos.api.ophice_today.get_today"])
		today.items = [item("t1", { seconds_today: 1060 })]
		expect(await lines()).toEqual(["|0:17 today|"])
	})
})

describe("the ToDo in the timer's forms", () => {
	async function opened(component, props) {
		const live = reactive({ modelValue: false, ...props })
		const state = setup(component, live)
		live.modelValue = true
		await nextTick()
		return state
	}

	it("the start form sends the ToDo it was opened for, and none when opened empty", async () => {
		const state = await opened(StartTimerDialog, { preset: { project: "P1", goal: "Do t1", todo: "t1" } })
		await state.submit()
		expect(sent("start_timer")).toMatchObject({ project: "P1", todo: "t1" })
		call.mockClear()
		const empty = await opened(StartTimerDialog, { preset: null })
		empty.project.value = { name: "P1" }
		empty.goal.value = "Else"
		await empty.submit()
		expect(sent("start_timer")).toMatchObject({ project: "P1", todo: null })
	})

	it("the stop form offers to tick off a ToDo that is still open", async () => {
		const offered = async (more) => (await render(StopTimerDialog, { modelValue: true, session: { ...session, ...more } })).includes('data-testid="stop-close-todo"')
		expect(await offered({})).toBe(true)
		expect(await offered({ todo_open: false })).toBe(false)
	})

	it("ticks it off only when asked, and asks anew each time", async () => {
		const props = { session }
		const state = await opened(StopTimerDialog, props)
		const stop = async () => {
			call.mockClear()
			state.result.value = "Done"
			state.workingMode.value = "Focus"
			await state.submit()
			return sent("stop_timer").close_todo
		}
		expect(await stop()).toBe(0)
		state.closeTodo.value = true
		expect(await stop()).toBe(1)
		await state.open()
		expect(state.closeTodo.value).toBe(false)
	})
})
