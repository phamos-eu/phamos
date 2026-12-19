import { describe, expect, it } from "vitest"
import { BUBBLE_SIZE_KEY, fitBubbleSize, readBubbleSize } from "./bubbleSize.js"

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
