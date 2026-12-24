import { beforeEach, describe, expect, it, vi } from "vitest"
import { createSSRApp, effectScope, h, nextTick, reactive } from "vue"
import { renderToString } from "@vue/server-renderer"

// The fitting timesheet where I stand (#2493): the line on the timer's menu, and setting the project.
const call = vi.fn()
const stub = (tag) => ({ setup: (_, { slots }) => () => h(tag, slots.default?.()) })
vi.mock("frappe-ui", () => ({ call: (...args) => call(...args), FeatherIcon: stub("i"), Button: stub("button"), Dialog: stub("div"), FormControl: stub("div") }))
vi.mock("@spa/composables/useUserRealtime.js", () => ({ useUserRealtime: () => ({}) }))
vi.mock("@spa/components/timesheet/TimerControl.vue", () => ({ default: { setup: () => () => h("b") } }))
vi.mock("@spa/utils/notify.js", () => ({ notify: { error: vi.fn() } }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))

const { timer } = await import("@spa/timerStore.js")
const { default: TimerMenu } = await import("./TimerMenu.vue")
const { timerPreset } = await import("../utils/today.js")
const { default: AreaDialog } = await import("./AreaDialog.vue")
const { default: SpaceProject } = await import("./SpaceProject.vue")

const OFFER = { project: "P1", project_name: "Accounting", place: "area:books" }
const LINE = 'data-testid="timer-place"'
const REMINDER = 'data-testid="timer-reminder"'
const running = (project) => ({ available: true, session: { name: "TR-1", state: "running", project, goal: "x", expected_time: 3600, elapsed_seconds: 60 } })
const idle = { available: true, session: null, can_start: true, idle_since: "2026-12-24 10:00:00", server_now: "2026-12-24 10:45:00" }

const menu = (props = {}) => renderToString(createSSRApp(TimerMenu, { size: "open", offer: OFFER, ...props }))

/** The component's own state and what it emits, without a page around it. */
function setup(component, props = {}) {
	vi.spyOn(console, "warn").mockImplementation(() => {})
	const out = { emitted: [], props: reactive(props) }
	const context = { emit: (...args) => out.emitted.push(args), expose: () => {}, attrs: {}, slots: {} }
	out.state = effectScope().run(() => component.setup(out.props, context))
	vi.mocked(console.warn).mockRestore()
	return out
}
const settled = () => new Promise((resolve) => setTimeout(resolve, 0))

beforeEach(() => {
	call.mockReset()
	call.mockResolvedValue(null)
	vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} })
	Object.assign(timer, { state: { available: true, can_start: true, session: null }, loaded: true, loadedAt: Date.now(), stopRequest: null, startPreset: null, startRequest: 0 })
})

describe('the line on the timer\'s menu', () => {
	it("names the project of the place, with one play button", async () => {
		const html = await menu()
		expect(html.split(LINE)).toHaveLength(2)
		expect(html).toContain("Accounting")
		expect(html).toContain('aria-label="Start the timer for Accounting"')
		expect(await menu({ offer: null })).not.toContain(LINE)
		// No room and no reason for it when folded.
		for (const size of ["icon", "strip"]) expect(await menu({ size })).not.toContain("Accounting")
	})

	it("stays away while that timer runs, and when none can be started", async () => {
		timer.state = running("P1")
		expect(await menu()).not.toContain(LINE)
		timer.state = running("P2")
		expect(await menu()).toContain(LINE)
		timer.state = { available: true, session: null, can_start: false, blocking_drafts: [{ name: "D1" }] }
		expect(await menu()).not.toContain(LINE)
		timer.state = { available: false, session: null }
		expect(await menu()).not.toContain(LINE)
	})

	it("play opens the start form with the project; what runs is stopped first", async () => {
		const { state } = setup(TimerMenu, { size: "open", offer: OFFER })
		await state.startFor(timerPreset(state.fitting.value))
		expect(timer.startPreset).toMatchObject({ project: "P1", project_name: "Accounting", goal: "" })
		expect(timer.startRequest).toBe(1)
		timer.state = running("P2")
		const played = state.startFor(timerPreset(OFFER))
		// The menu opens first.
		await new Promise((resolve) => setTimeout(resolve, 0))
		expect([timer.startRequest, Boolean(timer.stopRequest)]).toEqual([1, true])
		timer.stopRequest.resolve(true)
		await played
		expect(timer.startRequest).toBe(2)
		expect(call).not.toHaveBeenCalled()
	})
})

describe("together with the reminders (#2494)", () => {
	it("there is one line only, and its Start takes the project of the place", async () => {
		timer.state = idle
		const html = await menu({ remind: true })
		expect(html).toContain(REMINDER)
		expect(html).not.toContain(LINE)
		await setup(TimerMenu, { size: "open", remind: true, offer: OFFER }).state.react()
		expect(timer.startPreset).toMatchObject({ project: "P1" })
		await setup(TimerMenu, { size: "open", remind: true, offer: null }).state.react()
		expect(timer.startPreset).toBeNull()
		expect(timer.startRequest).toBe(2)
	})

	it("folded, its button takes that project only while the menu reminds me", async () => {
		await setup(TimerMenu, { size: "strip", remind: true, offer: OFFER }).state.openTimer()
		expect([timer.startRequest, timer.startPreset]).toEqual([1, null])
		timer.state = idle
		await setup(TimerMenu, { size: "strip", remind: true, offer: OFFER }).state.openTimer()
		expect(timer.startPreset).toMatchObject({ project: "P1" })
	})

	it("Not now means this line too, until I am somewhere else", async () => {
		timer.state = idle
		const { state, props } = setup(TimerMenu, { size: "open", remind: true, offer: OFFER })
		state.putAway()
		expect([state.reminder.value, state.fitting.value]).toEqual(["", null])
		// Asked again for the same place: still not now.
		props.offer = { ...OFFER }
		await nextTick()
		expect(state.fitting.value).toBeNull()
		props.offer = { ...OFFER, place: "area:other" }
		await nextTick()
		expect(state.fitting.value?.place).toBe("area:other")
	})
})

describe("setting the project", () => {
	const PROJECT = { project: "P1", project_name: "Accounting" }

	it("the area dialog saves what it knows, and leaves the project alone when it got none to see", async () => {
		const saved = []
		const area = { name: "a1", title: "Books", kind: "Meeting", x: 0, y: 0, width: 2, height: 2 }
		const open = async (answer) => {
			call.mockResolvedValue(answer)
			const dialog = setup(AreaDialog, { area, onSave: async (values) => saved.push(values), onDelete: async () => {}, canEditMap: false, canSetAccess: false })
			await settled()
			return dialog.state
		}
		let state = await open({ own: PROJECT, fitting: PROJECT })
		await state.save()
		state.project.value = null
		await state.save()
		state = await open(null)
		await state.save()
		expect(saved.map((values) => values.timesheet_project)).toEqual(["P1", "", undefined])
	})

	it("the area dialog says what is used without one", async () => {
		call.mockResolvedValue({ own: null, fitting: PROJECT })
		const { state } = setup(AreaDialog, { area: { name: "a1", x: 0, y: 0, width: 2, height: 2 }, onSave: async () => {}, onDelete: async () => {} })
		await settled()
		expect(state.projectHint.value).toBe("Without one, it is Accounting, from the space.")
	})

	it("a space's project is stored at once; a refusal is shown and changes nothing", async () => {
		call.mockResolvedValue({ own: null, fitting: null })
		const { state, emitted } = setup(SpaceProject, { space: { name: "s1" } })
		await settled()
		await state.store(PROJECT)
		expect(call).toHaveBeenCalledWith("phamos.api.ophice_timesheet.set_space_project", { space: "s1", project: "P1" })
		expect(emitted).toEqual([["changed"]])
		call.mockRejectedValueOnce({ messages: ["Please pick an open project."] })
		await state.store({ project: "gone", project_name: "Gone" })
		expect([state.error.value, state.project.value, emitted.length]).toEqual(["Please pick an open project.", null, 1])
	})
})
