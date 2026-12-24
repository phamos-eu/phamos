import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { effectScope, nextTick, ref } from "vue"

const call = vi.fn()
vi.mock("frappe-ui", () => ({ call: (...args) => call(...args) }))
vi.mock("vue", async (original) => ({ ...(await original()), onBeforeUnmount: () => {} }))
const { PROJECTS_KEY, STAND_MS, usePlaceTimesheet } = await import("./usePlaceTimesheet.js")

const areas = ref([
	{ name: "books", kind: "Meeting", x: 0, y: 0, width: 4, height: 4 },
	{ name: "door", kind: "Start", x: 10, y: 0, width: 4, height: 4 },
])
const spaces = ref([{ name: "team", x: 0, y: 0, width: 20, height: 20 }])
const P1 = { project: "P1", project_name: "Accounting" }
let me
let store
let scope
let place
const walk = async (x, y = 1) => {
	Object.assign(me.value, { x, y })
	await nextTick()
}
const stand = (ms = STAND_MS) => vi.advanceTimersByTimeAsync(ms)

beforeEach(() => {
	vi.useFakeTimers()
	store = {}
	vi.stubGlobal("localStorage", { getItem: (key) => store[key] ?? null, setItem: (key, value) => (store[key] = value) })
	call.mockReset()
	call.mockResolvedValue({ own: null, fitting: P1 })
	me = ref({ x: 30, y: 30 })
	scope = effectScope()
	place = scope.run(() => usePlaceTimesheet({ me, areas, spaces }))
})
afterEach(() => {
	scope.stop()
	vi.useRealTimers()
})

describe("the fitting timesheet where I stand (#2493)", () => {
	it("walking through asks nothing and shows nothing", async () => {
		// Six seconds on the way through, never standing still.
		for (let x = 0; x < 4; x += 0.2) {
			await walk(x)
			await stand(300)
		}
		await walk(30, 30)
		await stand()
		expect(call).not.toHaveBeenCalled()
		expect(place.offer.value).toBeNull()
	})

	it("comes after a few seconds of standing, stays while I walk about in there, and goes when I leave", async () => {
		await walk(1)
		await stand(STAND_MS - 1)
		expect(place.offer.value).toBeNull()
		await stand(1)
		expect(place.offer.value).toEqual({ ...P1, place: "area:books" })
		expect(call).toHaveBeenCalledWith("phamos.api.ophice_timesheet.project_of_place", { area: "books", space: null, last: null })
		await walk(2)
		await stand()
		expect(place.offer.value?.project).toBe("P1")
		expect(call).toHaveBeenCalledTimes(1)
		await walk(5)
		expect(place.offer.value).toBeNull()
		await stand()
		expect(call).toHaveBeenLastCalledWith(expect.any(String), { area: null, space: "team", last: null })
	})

	it("a change of my status or of the map is not a step: the seconds go on", async () => {
		await walk(1)
		for (let i = 0; i < 4; i++) {
			await stand(STAND_MS / 4)
			me.value = { ...me.value, status: i }
			areas.value = [...areas.value]
			await nextTick()
		}
		expect(call).toHaveBeenCalledTimes(1)
	})

	it("of two questions the newer one counts, whichever answer comes first", async () => {
		await walk(1)
		await stand()
		let slow
		call.mockReturnValueOnce(new Promise((resolve) => (slow = resolve)))
		place.refresh()
		call.mockResolvedValueOnce({ own: null, fitting: { project: "P2", project_name: "Two" } })
		place.refresh()
		await stand(0)
		slow({ own: null, fitting: P1 })
		await stand(0)
		expect(place.offer.value.project).toBe("P2")
	})

	it("an answer that comes once I have left is not for the place I am in now", async () => {
		let answer
		call.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)))
		await walk(1)
		await stand()
		await walk(30, 30)
		answer({ own: null, fitting: P1 })
		await stand(0)
		expect(place.offer.value).toBeNull()
	})

	it("shows nothing without a fitting project, without an answer, or when the server fails", async () => {
		for (const answer of [async () => ({ own: null, fitting: null }), async () => null, () => Promise.reject(new Error("down"))]) {
			call.mockImplementationOnce(answer)
			await walk(1)
			await stand()
			expect(place.offer.value).toBeNull()
			await walk(30, 30)
		}
		// After a failure the next step in here tries again.
		call.mockRejectedValueOnce(new Error("down"))
		await walk(1)
		await stand()
		await walk(1.5)
		await stand()
		expect(place.offer.value?.project).toBe("P1")
	})

	it("sends my last project of this area along; it is kept in this browser", async () => {
		await walk(1)
		place.remember("P9")
		expect(JSON.parse(store[PROJECTS_KEY])).toEqual({ books: "P9" })
		await stand()
		expect(call).toHaveBeenLastCalledWith(expect.any(String), { area: "books", space: null, last: "P9" })
	})

	it("remembers nothing where everyone arrives, nor on the open floor", async () => {
		for (const x of [11, 6]) {
			await walk(x)
			place.remember("P9")
		}
		expect(store).toEqual({})
	})

	it("asks again when a project was just set here, not before I stood here", async () => {
		await walk(1)
		place.refresh()
		expect(call).not.toHaveBeenCalled()
		await stand()
		call.mockResolvedValue({ own: null, fitting: { project: "P2", project_name: "Two" } })
		place.refresh()
		await stand(0)
		expect(place.offer.value.project).toBe("P2")
	})
})
