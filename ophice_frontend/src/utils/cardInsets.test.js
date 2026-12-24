import { describe, expect, it } from "vitest"
import { edgeCards, insetsFrom, visibleRect } from "./cardInsets.js"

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

	it("a menu dragged onto the map covers no side, but the markers keep off it", () => {
		const rect = { left: 600, right: 664, top: 200, bottom: 500 }
		expect(insetsFrom([{ side: "free", rect }], view)).toEqual({ left: 0, right: 0, top: 0, bottom: 0 })
		expect(edgeCards([{ side: "free", rect }], view)).toEqual({ insets: { left: 0, right: 0, top: 0, bottom: 0 }, blocks: [rect] })
	})

	it("the markers keep off a dragged menu that is as wide as a phone, too", () => {
		const phone = { width: 390, height: 800 }
		const rect = { left: 12, right: 378, top: 300, bottom: 500 }
		expect(edgeCards([{ side: "free", rect }], phone)).toEqual({ insets: { left: 0, right: 0, top: 0, bottom: 0 }, blocks: [rect] })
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

	it("counts a card that can sit anywhere on the side it takes least from", () => {
		const cards = [{ side: "auto", rect: { left: 12, right: 332, top: 500, bottom: 800 } }]
		expect(insetsFrom(cards, view).left).toBe(332)
		cards[0].rect = { left: 1000, right: 1320, top: 300, bottom: 800 }
		expect(insetsFrom(cards, view).right).toBe(440)
		// The guest's call card (#2450): wide, at the top, right of the chat. Not "right": it
		// would take 40 % of the width.
		cards[0].rect = { left: 384, right: 1428, top: 64, bottom: 442 }
		expect(insetsFrom(cards, view)).toEqual({ left: 0, right: 0, top: 360, bottom: 0 })
		// The guest chat on a phone: along the bottom.
		cards[0].rect = { left: 12, right: 363, top: 480, bottom: 800 }
		expect(insetsFrom(cards, { width: 375, height: 812 })).toEqual({ left: 0, right: 0, top: 0, bottom: 325 })
	})

	it("gives the visible rectangle", () => {
		expect(visibleRect(view, { left: 76, right: 300, top: 0, bottom: 50 })).toEqual({ left: 76, top: 0, width: 1064, height: 850 })
		expect(visibleRect(view, null)).toEqual({ left: 0, top: 0, width: 1440, height: 900 })
	})
})

describe("edgeCards", () => {
	it("only a card along most of a side moves the markers' edge; small ones are passed", () => {
		const search = { left: 12, right: 268, top: 12, bottom: 50 }
		const zoom = { left: 12, right: 138, top: 858, bottom: 888 }
		const cards = [
			{ side: "top", rect: search },
			{ side: "bottom", rect: zoom },
			{ side: "right", rect: { left: 1364, right: 1428, top: 12, bottom: 888 } },
			{ side: "left", rect: { left: 0, right: 0, top: 0, bottom: 0 } },
		]
		expect(edgeCards(cards, view)).toEqual({ insets: { left: 0, right: 76, top: 0, bottom: 0 }, blocks: [search, zoom] })
	})
})
