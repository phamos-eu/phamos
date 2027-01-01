import { describe, expect, it } from "vitest"
import { WIDTH, clamp_scale, is_zoom_wheel, parse_scale, wheel_scale } from "./size.js"

const wheel = (deltaY, more = {}) => ({ deltaY, deltaMode: 0, ...more })

describe("Phriend's size (#2592)", () => {
	it("grows when scrolling up or pinching out, shrinks the other way", () => {
		expect(wheel_scale(1, wheel(-5))).toBeGreaterThan(1)
		expect(wheel_scale(1, wheel(5))).toBeLessThan(1)
		expect(wheel_scale(wheel_scale(1, wheel(-5)), wheel(5))).toBeCloseTo(1)
	})
	it("stays between 40 and 160 px", () => {
		let scale = 1
		for (let i = 0; i < 100; i++) scale = wheel_scale(scale, wheel(-120))
		expect(scale * WIDTH).toBe(160)
		for (let i = 0; i < 100; i++) scale = wheel_scale(scale, wheel(120))
		expect(scale * WIDTH).toBe(40)
	})
	it("takes a mouse notch as one step, in pixels or lines", () => {
		expect(wheel_scale(1, wheel(-120))).toBeLessThan(1.3)
		expect(wheel_scale(1, wheel(-3, { deltaMode: 1 }))).toBeGreaterThan(1.1)
	})
	it("only reacts with Ctrl or Cmd, which is also how a pinch arrives", () => {
		expect(is_zoom_wheel({ ctrlKey: true })).toBe(true)
		expect(is_zoom_wheel({ metaKey: true })).toBe(true)
		expect(is_zoom_wheel({ shiftKey: true })).toBe(false)
	})
	it("remembers a size and survives a broken value", () => {
		expect(parse_scale("1.5")).toBe(1.5)
		expect(parse_scale("99")).toBe(clamp_scale(99))
		for (const broken of [null, "", "big", "0", "-2"]) expect(parse_scale(broken)).toBe(1)
	})
})
