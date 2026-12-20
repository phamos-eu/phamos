import { describe, expect, it } from "vitest"
import { BUBBLE_SIZE_KEY, fitBubbleSize, readBubbleSize, saveBubbleSize } from "./bubbleSize.js"

const storage = (value) => ({ getItem: (key) => (key === BUBBLE_SIZE_KEY ? value : null) })

describe("1:1 chat size (#2414)", () => {
	it("is null until resized", () => {
		expect(readBubbleSize(storage(null))).toBe(null)
		expect(readBubbleSize(storage("broken"))).toBe(null)
	})
	it("reads the stored size, kept within the limits", () => {
		expect(readBubbleSize(storage('{"width":400,"height":300}'))).toEqual({ width: 400, height: 300 })
		expect(readBubbleSize(storage('{"width":10,"height":5000}'))).toEqual({ width: 220, height: 720 })
	})
	it("rounds to whole px", () => {
		expect(fitBubbleSize({ width: 300.6, height: 200.2 })).toEqual({ width: 301, height: 200 })
	})
})

describe("saveBubbleSize", () => {
	it("a blocked or full storage costs only the memory", () => {
		const storage = { setItem: () => { throw new Error("QuotaExceededError") } }
		expect(() => saveBubbleSize({ width: 300, height: 200 }, storage)).not.toThrow()
	})
	it("remembers the size for the next chat", () => {
		const kept = {}
		const storage = { setItem: (k, v) => (kept[k] = v), getItem: (k) => kept[k] }
		saveBubbleSize({ width: 300, height: 200 }, storage)
		expect(readBubbleSize(storage)).toEqual({ width: 300, height: 200 })
	})
})
