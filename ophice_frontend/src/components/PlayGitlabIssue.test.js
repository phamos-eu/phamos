import { beforeEach, describe, expect, it, vi } from "vitest"
import { readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { createSSRApp, effectScope, h, nextTick, reactive } from "vue"
import { renderToString } from "@vue/server-renderer"

// Play on a GitLab issue (#2492): from its row in the dialog on my own chip to the start form.
const call = vi.fn()
const stub = (tag) => ({ setup: (_, { slots }) => () => h(tag, slots.default?.()) })
vi.mock("frappe-ui", () => ({ call: (...args) => call(...args), FeatherIcon: stub("i") }))
vi.mock("@spa/composables/useUserRealtime.js", () => ({ useUserRealtime: () => ({}) }))
vi.mock("@spa/components/timesheet/TimerControl.vue", () => ({ default: { setup: () => () => h("b") } }))
vi.mock("@spa/utils/datetime.js", () => ({ toDatetimeLocalValue: () => "", formatForApi: () => "", parseDatetimeLocalValue: () => null }))
vi.mock("@spa/utils/notify.js", () => ({ notify: { error: vi.fn() } }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))

const { timer } = await import("@spa/timerStore.js")
const { default: MyGitlabIssues } = await import("./MyGitlabIssues.vue")
const { default: TimerMenu } = await import("./TimerMenu.vue")
const { timerPreset } = await import("../utils/today.js")
const { default: StartTimerDialog } = await import("@spa/components/timesheet/StartTimerDialog.vue")

const ISSUE = { name: "gl-1", gitlab_issue: "gl-1", issue_id: "12", title: "Fix login", project: "P1", project_name: "One" }
const OTHER = { ...ISSUE, name: "gl-2", gitlab_issue: "gl-2", issue_id: "13" }
const count = (html, id) => html.split(`data-testid="${id}"`).length - 1

/** The component's own state and what it emits and exposes, without a page around it. */
function setup(component, props = {}) {
	vi.spyOn(console, "warn").mockImplementation(() => {})
	const out = { emitted: [], exposed: {} }
	const context = { emit: (...args) => out.emitted.push(args), expose: (api) => (out.exposed = api), attrs: {}, slots: {} }
	out.state = effectScope().run(() => component.setup(reactive(props), context))
	vi.restoreAllMocks()
	return out
}
/** Rendered with its state changed first: nothing is loaded on a server render. */
function render(component, change, props = {}) {
	const app = createSSRApp(
		{
			...component,
			// Both named: Vue only hands the context to a setup that declares it.
			setup(props, context) {
				const state = component.setup(props, context)
				change(state)
				return state
			},
		},
		props
	)
	app.provide("timerInline", true)
	for (const name of ["Button", "Dialog", "FormControl", "ErrorMessage"]) app.component(name, stub("div"))
	return renderToString(app)
}

beforeEach(() => {
	call.mockReset()
	call.mockResolvedValue({})
	Object.assign(timer, { state: { available: true, can_start: true, session: null }, loaded: true, loadedAt: Date.now(), stopRequest: null, startPreset: null, startRequest: 0 })
})

describe("the GitLab issues in my dialog", () => {
	const list = () => render(MyGitlabIssues, (state) => (state.data.value = { total: 2, rows: [ISSUE, OTHER] }))

	it("each has a play button", async () => {
		const html = await list()
		expect(count(html, "my-gitlab-play")).toBe(2)
		expect(count(html, "my-gitlab-running")).toBe(0)
	})

	it("the one whose timer runs or is paused says so instead, also with the same title as another", async () => {
		timer.state.session = { state: "running", goal: "Fix login", gitlab_issue: "gl-1" }
		let html = await list()
		expect(count(html, "my-gitlab-play")).toBe(1)
		expect(html).toMatch(/data-testid="my-gitlab-running"[^>]*>running</)
		timer.state.session.state = "paused"
		html = await list()
		expect(html).toMatch(/data-testid="my-gitlab-running"[^>]*>paused</)
	})

	it("without an Employee there is no play button", async () => {
		timer.state = { available: false, session: null }
		expect(count(await list(), "my-gitlab-play")).toBe(0)
	})
})

describe("play in the timer's menu, from outside", () => {
	const item = { ...ISSUE, summary: ISSUE.title }

	it("asks for the start form, filled in; nothing is started", async () => {
		await setup(TimerMenu, { size: "open" }).exposed.startFor(timerPreset(item))
		expect(timer.startRequest).toBe(1)
		expect(timer.startPreset).toEqual({ project: "P1", project_name: "One", task: "", goal: "Fix login", minutes: null, gitlab_issue: "gl-1", issue_id: "12", todo: "" })
		expect(call).not.toHaveBeenCalled()
	})

	it.each([
		[true, 1],
		[false, 0],
	])("another timer is stopped first (stopped: %s)", async (stopped, started) => {
		timer.state.session = { state: "running", goal: "Else" }
		const played = setup(TimerMenu, { size: "open" }).exposed.startFor(timerPreset(item))
		// The menu opens first.
		await new Promise((resolve) => setTimeout(resolve, 0))
		expect(timer.startRequest).toBe(0)
		timer.stopRequest.resolve(stopped)
		await played
		expect(timer.startRequest).toBe(started)
	})
})

describe("the start form", () => {
	const preset = { project: "P1", project_name: "One", task: "", goal: "Fix login", gitlab_issue: "gl-1", issue_id: "12" }
	async function opened(preset) {
		const props = reactive({ modelValue: false, preset })
		vi.spyOn(console, "warn").mockImplementation(() => {})
		const state = effectScope().run(() => StartTimerDialog.setup(props, { emit() {}, expose() {}, attrs: {}, slots: {} }))
		vi.restoreAllMocks()
		props.modelValue = true
		await nextTick()
		return state
	}
	const started = () => call.mock.calls.find(([method]) => method.endsWith(".start_timer"))?.[1]

	it("books the issue it was opened for", async () => {
		const state = await opened(preset)
		await state.submit()
		expect(started()).toMatchObject({ project: "P1", goal: "Fix login", gitlab_issue: "gl-1" })
	})

	it("opened empty it books no issue", async () => {
		const state = await opened(null)
		state.project.value = { name: "P1" }
		state.goal.value = "Else"
		await state.submit()
		expect(started()).toMatchObject({ project: "P1", gitlab_issue: null })
	})

	it("names the issue, and says why there is no Project", async () => {
		const form = (preset) => render(StartTimerDialog, (state) => state.fillIn(preset), { modelValue: true })
		const linked = await form(preset)
		expect(linked).toContain("Booked on GitLab issue #12")
		expect(count(linked, "start-no-project")).toBe(0)
		const unlinked = await form({ ...preset, project: "", project_name: "" })
		expect(unlinked).toContain("Booked on GitLab issue #12")
		expect(count(unlinked, "start-no-project")).toBe(1)
	})
})

it("the page hands play on to the menu, which must be open for the form", () => {
	const page = readFileSync(join(dirname(fileURLToPath(import.meta.url)), "../views/Ophice.vue"), "utf8")
	expect(page).toContain('<MyGitlabIssues @play="playFromMyChip" />')
	expect(page).toMatch(/function playFromMyChip[\s\S]*?statusOpen\.value = false[\s\S]*?back-to-map[\s\S]*?timerMenu\.value\?\.startFor\(timerPreset\(item\)\)/)
})
