import { effectScope, nextTick, reactive } from "vue"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { blockAt, landBlocks } from "../utils/fog.js"
import { useFog } from "./useFog.js"

const START = { cleared: "", lifted: false, radius: 5 }

describe("useFog (#2090)", () => {
	let state, sent, scope, fog
	beforeEach(() => {
		vi.useFakeTimers()
		state = reactive({ me: { user: "me@x", x: 10, y: 10 }, air: false, home: [], spaces: [], areas: [] })
		sent = []
		scope = effectScope()
		fog = scope.run(() =>
			useFog({
				me: () => state.me,
				home: () => state.home,
				spaces: () => state.spaces,
				areas: () => state.areas,
				airborne: () => state.air,
				send: async (blocks) => sent.push(blocks),
			})
		)
	})
	afterEach(() => {
		scope.stop()
		vi.useRealTimers()
	})
	const clearAt = (x, y) => fog.isClear(x + 0.5, y + 0.5)

	it("without fog everything shows and nothing is sent", async () => {
		fog.start(null)
		state.me.x = 30
		await nextTick()
		await vi.advanceTimersByTimeAsync(5000)
		expect(fog.active.value).toBe(false)
		expect(clearAt(90, 60)).toBe(true)
		expect(sent).toEqual([])
	})

	it("walking clears the way and it stays clear; the server gets it in one go", async () => {
		fog.start(START)
		expect(clearAt(10, 10)).toBe(true)
		expect(clearAt(40, 10)).toBe(false)
		state.me.x = 40
		await nextTick()
		expect(clearAt(40, 10)).toBe(true)
		expect(clearAt(10, 10)).toBe(true)
		await vi.advanceTimersByTimeAsync(2100)
		expect(sent).toHaveLength(1)
		expect(sent[0]).toContain(blockAt(40.5, 10.5))
	})

	it("a flight clears only where it lands", async () => {
		fog.start(START)
		state.air = true
		state.me.x = 40
		await nextTick()
		expect(clearAt(40, 10)).toBe(false)
		state.me.x = 80
		state.air = false
		await nextTick()
		expect(clearAt(40, 10)).toBe(false)
		expect(clearAt(80, 10)).toBe(true)
	})

	it("stepping into a space or an area clears all of it, but not the whole Office", async () => {
		state.spaces = [
			{ space_type: "Office", x: 0, y: 0, width: 60, height: 40 },
			{ space_type: "Team", x: 60, y: 0, width: 40, height: 20 },
		]
		state.areas = [{ x: 20, y: 24, width: 30, height: 8 }]
		fog.start(START)
		expect(clearAt(50, 30)).toBe(false)
		state.me = { user: "me@x", x: 61, y: 2 }
		await nextTick()
		expect(clearAt(98, 18)).toBe(true)
		expect(clearAt(50, 30)).toBe(false)
		state.me = { user: "me@x", x: 21, y: 25 }
		await nextTick()
		expect(clearAt(48, 30)).toBe(true)
	})

	it("people show inside my circle, and everywhere once we met (#2485)", async () => {
		fog.start({ ...START, met: ["team@x"] })
		const far = (user) => ({ user, x: 60, y: 60 })
		expect(fog.sees(far("team@x"))).toBe(true)
		expect(fog.sees(far("new@x"))).toBe(false)
		expect(fog.sees({ user: "new@x", x: 13, y: 12 })).toBe(true)
		// In my circle is not met yet: no edge marker, no flag.
		expect(fog.knows("new@x")).toBe(false)
		fog.meet("new@x")
		expect(fog.sees(far("new@x"))).toBe(true)
		fog.lifted.value = true
		expect(fog.sees(far("other@x"))).toBe(true)
		// Met while lifted: not kept, like on the server.
		fog.meet("other@x")
		fog.lifted.value = false
		expect(fog.sees(far("other@x"))).toBe(false)
	})

	it("a new space brings the fog back on its ground, unless I stand in it (#2487)", async () => {
		fog.start(START)
		fog.clear(landBlocks({ x: 40, y: 40, width: 20, height: 20 }))
		fog.onSpace({ x: 44, y: 44, width: 8, height: 8, clear: false })
		expect(clearAt(47, 47)).toBe(false)
		expect(clearAt(41, 41)).toBe(true)
		// Not sent as cleared any more.
		await vi.advanceTimersByTimeAsync(2100)
		expect(sent[0]).not.toContain(blockAt(47.5, 47.5))
		// It moved, and I knew it where it was.
		fog.onSpace({ x: 90, y: 60, width: 8, height: 8, clear: true })
		expect(clearAt(93, 63)).toBe(true)
		const here = { x: 6, y: 6, width: 10, height: 10 }
		state.spaces = [{ space_type: "Team", ...here }]
		fog.onSpace({ ...here, clear: false })
		expect(clearAt(14, 14)).toBe(true)
	})

	it("my team's new space is clear up to its edges, and not sent as walked (#2487)", async () => {
		fog.start(START)
		await vi.advanceTimersByTimeAsync(2100)
		const before = sent.length
		// Its edges lie in the middle of blocks.
		fog.onSpace({ x: 91, y: 61, width: 8, height: 8, clear: true, home: true })
		expect([clearAt(91, 61), clearAt(98, 68), clearAt(101, 71)]).toEqual([true, true, false])
		await vi.advanceTimersByTimeAsync(2100)
		expect(sent).toHaveLength(before)
	})

	it("my own space is clear from the start; lifted fog hides and records nothing", async () => {
		state.home = [{ x: 80, y: 60, width: 10, height: 8 }]
		fog.start(START)
		expect(clearAt(88, 66)).toBe(true)
		await vi.advanceTimersByTimeAsync(2100)
		fog.lifted.value = true
		expect(clearAt(40, 70)).toBe(true)
		state.me.x = 40
		await nextTick()
		await vi.advanceTimersByTimeAsync(2100)
		expect(sent).toHaveLength(1)
	})
})
