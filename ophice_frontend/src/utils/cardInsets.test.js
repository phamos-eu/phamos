import { describe, expect, it } from "vitest"
import { insetsFrom, visibleRect } from "./cardInsets.js"

const view = { width: 1440, height: 900 }

describe("insetsFrom (#2449)", () => {
	it("takes the covered width or height per side, the widest card counts", () => {
		const insets = insetsFrom(
			[
				{ side: "right", rect: { left: 1140, right: 1428, top: 12, bottom: 888 } },
				{ side: "right", rect: { left: 900, right: 1128, top: 12, bottom: 300 } },
				{ side: "left", rect: { left: 12, right: 76, top: 12, bottom: 888 } },
				{ side: "bottom", rect: { left: 88, right: 200, top: 850, bottom: 888 } },
			],
			view
		)
		expect(insets).toEqual({ left: 76, right: 540, top: 0, bottom: 50 })
	})

	it("ignores hidden cards and never covers more than 40 % of a side", () => {
		const insets = insetsFrom(
			[
				{ side: "left", rect: { left: 0, right: 0, top: 0, bottom: 0 } },
				{ side: "right", rect: { left: 100, right: 1440, top: 0, bottom: 900 } },
			],
			view
		)
		expect(insets).toEqual({ left: 0, right: 576, top: 0, bottom: 0 })
	})

	it("counts a card dragged anywhere on the side its middle is nearer to", () => {
		const cards = [{ side: "auto", rect: { left: 12, right: 332, top: 500, bottom: 800 } }]
		expect(insetsFrom(cards, view).left).toBe(332)
		cards[0].rect = { left: 1000, right: 1320, top: 500, bottom: 800 }
		expect(insetsFrom(cards, view).right).toBe(440)
	})

	it("gives the visible rectangle", () => {
		expect(visibleRect(view, { left: 76, right: 300, top: 0, bottom: 50 })).toEqual({ left: 76, top: 0, width: 1064, height: 850 })
		expect(visibleRect(view, null)).toEqual({ left: 0, top: 0, width: 1440, height: 900 })
	})
})
