import { beforeEach, describe, expect, it, vi } from "vitest"
import { nextTick, ref } from "vue"

const call = vi.fn()
vi.mock("frappe-ui", () => ({ call: (...args) => call(...args) }))
vi.mock("@spa/utils/notify.js", () => ({ notify: { error: vi.fn() } }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))
vi.mock("vue", async (original) => ({ ...(await original()), onMounted: () => {}, onBeforeUnmount: () => {} }))

const { requestTimerStart, timer } = await import("@spa/timerStore.js")
const { notify } = await import("@spa/utils/notify.js")
const { PUT_AWAY_KEY, useTimerReminder } = await import("./useTimerReminder.js")

const idle = { available: true, session: null, can_start: true, idle_since: "2026-12-24 10:00:00", server_now: "2026-12-24 10:45:00" }
const running = { available: true, session: { name: "TR-1", state: "running", expected_time: 3600, elapsed_seconds: 60 } }

let store
let busy
let status
const use = () => useTimerReminder({ on: () => true, status: () => status.value, busy: () => busy.value, tick: ref(Date.now()), start: requestTimerStart })

beforeEach(() => {
	store = {}
	busy = ref(false)
	status = ref(null)
	call.mockReset()
	notify.error.mockReset()
	vi.stubGlobal("localStorage", { getItem: (key) => store[key] ?? null, setItem: (key, value) => (store[key] = value) })
	Object.assign(timer, { state: idle, loadedAt: Date.now(), startRequest: 0, stopRequest: null })
})

describe("what the reminder's buttons do (#2494)", () => {
	it("starts nothing by itself: the button opens the start step, once per moment", () => {
		const reminder = use()
		expect(reminder.text.value).toBe("No timer for 45 min")
		expect([timer.startRequest, call.mock.calls.length]).toEqual([0, 0])
		reminder.react()
		expect(timer.startRequest).toBe(1)
		expect(call).not.toHaveBeenCalled()
		// Cancelled there: it does not come back for this moment.
		expect(reminder.text.value).toBe("")
	})

	it("opens the stop step for a timer well over its time", () => {
		timer.state = { ...running, session: { ...running.session, elapsed_seconds: 3 * 3600 } }
		const reminder = use()
		expect(reminder.button.value).toBe("Stop")
		reminder.react()
		expect(timer.stopRequest).toBeTruthy()
		expect(call).not.toHaveBeenCalled()
	})

	it("pauses with one click, with the note and the time of my status", async () => {
		timer.state = running
		status.value = { kind: "away", since: "x", note: "Dentist", until: new Date(Date.now() + 600000).toISOString() }
		const paused = { available: true, session: { ...running.session, state: "paused" } }
		call.mockResolvedValue(paused)
		const reminder = use()
		expect(reminder.button.value).toBe("Pause")
		await reminder.react()
		const [method, args] = call.mock.calls[0]
		expect(method).toMatch(/pause_timer$/)
		expect(args).toMatchObject({ name: "TR-1", break_goal: "Dentist" })
		expect(Math.abs(args.break_expected_seconds - 600)).toBeLessThan(5)
		expect(timer.state).toEqual(paused)
		expect(reminder.text.value).toBe("")
	})

	it("keeps the line when the pause fails, and says why", async () => {
		timer.state = running
		status.value = { kind: "away", since: "x", until: "" }
		call.mockRejectedValue(new Error("No connection"))
		const reminder = use()
		await reminder.react()
		expect(notify.error).toHaveBeenCalledWith("No connection")
		expect(reminder.button.value).toBe("Pause")
	})

	it("Not now lasts for the day, also after a reload, and sends nothing", () => {
		const reminder = use()
		reminder.notNow()
		expect(reminder.text.value).toBe("")
		expect(JSON.parse(store[PUT_AWAY_KEY]).kinds).toEqual(["idle"])
		expect(call).not.toHaveBeenCalled()
		expect(use().text.value).toBe("")
	})

	it("is quiet while a step of the timer is open", async () => {
		const reminder = use()
		busy.value = true
		await nextTick()
		expect(reminder.text.value).toBe("")
	})
})
