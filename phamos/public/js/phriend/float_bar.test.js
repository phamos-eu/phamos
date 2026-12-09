import { describe, expect, it } from "vitest"
import { can_float, count_label, crop_rect, crop_window_size } from "./float_bar.js"

const __ = (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i])

describe("can_float", () => {
	it("needs Document Picture-in-Picture", () => {
		expect(can_float({ documentPictureInPicture: { requestWindow() {} } })).toBe(true)
		expect(can_float({ documentPictureInPicture: {} })).toBe(false)
		expect(can_float({})).toBe(false)
		expect(can_float(undefined)).toBe(false)
	})
})

describe("count_label", () => {
	it("says how many images there are, and when there is no more room", () => {
		expect(count_label(0, 5, __)).toBe("No images yet")
		expect(count_label(1, 5, __)).toBe("1 image")
		expect(count_label(3, 5, __)).toBe("3 images")
		expect(count_label(5, 5, __)).toBe("5 images (the most)")
	})
})

describe("crop_rect", () => {
	it("turns a drag on the shown copy into picture pixels, either way round", () => {
		expect(crop_rect({ x: 10, y: 20 }, { x: 60, y: 70 }, 2, 1000, 1000)).toEqual({ x: 20, y: 40, w: 100, h: 100 })
		expect(crop_rect({ x: 60, y: 70 }, { x: 10, y: 20 }, 2, 1000, 1000)).toEqual({ x: 20, y: 40, w: 100, h: 100 })
	})

	it("stays inside the picture", () => {
		expect(crop_rect({ x: -50, y: -50 }, { x: 900, y: 900 }, 1, 400, 300)).toEqual({ x: 0, y: 0, w: 400, h: 300 })
	})

	it("is nothing for a click", () => {
		expect(crop_rect({ x: 10, y: 10 }, { x: 12, y: 11 }, 1, 400, 300)).toBe(null)
	})
})

describe("crop_window_size", () => {
	it("keeps the picture's shape within most of the screen", () => {
		// 1920x1080 on a 1920x1080 screen: 70% wide, the buttons' row below
		expect(crop_window_size(1920, 1080, 1920, 1080)).toEqual({ width: 1230, height: 756 })
	})

	it("never gets narrower than the bar", () => {
		expect(crop_window_size(100, 2000, 1920, 1080).width).toBe(380)
	})
})

describe("can_float, forced in-page", () => {
	it("is false when phriend:in-page is set, to try the in-page bar in Chrome", () => {
		const win = { documentPictureInPicture: { requestWindow() {} }, localStorage: { getItem: (k) => (k === "phriend:in-page" ? "1" : null) } }
		expect(can_float(win)).toBe(false)
	})
})
