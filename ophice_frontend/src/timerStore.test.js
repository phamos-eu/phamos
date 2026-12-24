import { expect, it, vi } from "vitest"

const call = vi.hoisted(() => vi.fn())
vi.mock("frappe-ui", () => ({ call }))
vi.mock("@/config", () => ({ default: { api: "x" } }))
const { loadTimer, timer } = await import("@spa/timerStore.js")

it("a failed read keeps the running timer and what is typed for it (#2489)", async () => {
	call.mockRejectedValueOnce(new Error("offline"))
	await loadTimer()
	expect([timer.loaded, timer.state]).toEqual([true, null])
	const state = { available: true, session: { name: "TR-1", state: "running" } }
	call.mockResolvedValueOnce(state)
	await loadTimer()
	call.mockRejectedValueOnce(new Error("offline"))
	await loadTimer()
	expect(timer.state).toEqual(state)
})
