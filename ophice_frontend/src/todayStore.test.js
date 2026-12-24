import { beforeEach, describe, expect, it, vi } from "vitest"

const call = vi.hoisted(() => vi.fn())
vi.mock("frappe-ui", () => ({ call }))
const { loadToday, planToday, setDone, today } = await import("./todayStore.js")

const day = (...done) => ({ items: done.map((value, i) => ({ todo: `t${i}`, done: value })), suggestions: [], closed: false })
const shown = () => today.items.map((item) => item.done)
/** Every request waits until the test answers it: `answers[0].resolve(day(...))`. */
let answers
beforeEach(() => {
	answers = []
	call.mockReset()
	call.mockImplementation((method) => new Promise((resolve, reject) => answers.push({ method: method.split(".").pop(), resolve, reject })))
	Object.assign(today, { items: [], suggestions: [], closed: false, loaded: false, failed: false })
})
const settle = () => new Promise((resolve) => setTimeout(resolve))

describe("today's priorities, one state for menu and dialog (#2489)", () => {
	it("a read from before a tick never takes the tick back", async () => {
		loadToday()
		const ticked = setDone("t0", true)
		answers[1].resolve(day(true))
		await ticked
		answers[0].resolve(day(false))
		await settle()
		expect(shown()).toEqual([true])
	})

	it("a read asked for while a tick is being saved waits until it is saved", async () => {
		const ticked = setDone("t0", true)
		loadToday()
		expect(answers.map((a) => a.method)).toEqual(["set_done"])
		answers[0].resolve(day(true))
		await ticked
		expect(answers.map((a) => a.method)).toEqual(["set_done", "get_today"])
		answers[1].resolve(day(true, false))
		await settle()
		expect(shown()).toEqual([true, false])
	})

	it("two changes at once: reads again when both are saved, whatever their order", async () => {
		const both = [setDone("t0", true), planToday("t1")]
		answers[1].resolve(day(false, false)) // saved first, does not know the tick
		answers[0].resolve(day(true))
		await Promise.all(both)
		expect(answers).toHaveLength(3)
		answers[2].resolve(day(true, false))
		await settle()
		expect(shown()).toEqual([true, false])
	})

	it("a refused change tells its caller and reads what is stored", async () => {
		const ticked = setDone("t0", true)
		answers[0].reject(new Error("no"))
		await expect(ticked).rejects.toThrow("no")
		expect(answers[1].method).toBe("get_today")
	})

	it("a failed first read says so, a later one keeps what is there", async () => {
		loadToday()
		answers[0].reject(new Error("offline"))
		await settle()
		expect(today.failed).toBe(true)
		loadToday()
		answers[1].resolve(day(false))
		await settle()
		loadToday()
		answers[2].reject(new Error("offline"))
		await settle()
		expect(today.failed).toBe(false)
		expect(shown()).toEqual([false])
	})
})
