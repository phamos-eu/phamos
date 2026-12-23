import { describe, expect, it, vi } from "vitest"

vi.mock("vue", async (importOriginal) => ({ ...(await importOriginal()), onBeforeUnmount: () => {} }))
const { useCardInsets } = await import("./useCardInsets.js")

class FakeElement {
	constructor(rect) {
		this.rect = rect
		this.isConnected = true
	}
	getBoundingClientRect() {
		return this.rect
	}
}
globalThis.Element = FakeElement

describe("useCardInsets (#2449)", () => {
	it("measures the cards that are there, and forgets a card that closes", () => {
		const cards = useCardInsets(() => ({ width: 1000, height: 800 }))
		const sidebar = new FakeElement({ left: 924, right: 988, top: 12, bottom: 788 })
		cards.track("sidebar", "right")(sidebar)
		expect(cards.insets.right).toBe(76)
		sidebar.rect = { left: 700, right: 988, top: 12, bottom: 788 }
		expect(cards.measure().right).toBe(300)
		expect(cards.coveredRight.sidebar).toBe(300)
		cards.track("sidebar", "right")(null)
		expect(cards.insets.right).toBe(0)
		expect(cards.coveredRight.sidebar).toBeUndefined()
	})

	it("a card dragged onto the map covers no side any more, back in its place it does", () => {
		const cards = useCardInsets(() => ({ width: 1000, height: 800 }))
		const search = new FakeElement({ left: 12, right: 268, top: 12, bottom: 50 })
		cards.track("search", "top")(search)
		expect(cards.insets.top).toBe(50)
		search.rect = { left: 400, right: 656, top: 500, bottom: 538 }
		cards.track("search", "free")(search)
		expect(cards.insets).toEqual({ left: 0, right: 0, top: 0, bottom: 0 })
		search.rect = { left: 12, right: 268, top: 12, bottom: 50 }
		cards.track("search", "top")(search)
		expect(cards.insets.top).toBe(50)
	})

	it("gives the same callback for the same card, so a render does not re-register it", () => {
		const cards = useCardInsets(() => ({ width: 1000, height: 800 }))
		expect(cards.track("zoom", "bottom")).toBe(cards.track("zoom", "bottom"))
	})

	it("finds the card after a leading comment of a component's template", () => {
		const cards = useCardInsets(() => ({ width: 1000, height: 800 }))
		const card = new FakeElement({ left: 924, right: 988, top: 12, bottom: 788 })
		cards.track("sidebar", "right")({ $el: { nextSibling: card } })
		expect(cards.insets.right).toBe(76)
	})

	it("reads a component's root element", () => {
		const cards = useCardInsets(() => ({ width: 1000, height: 800 }))
		cards.track("people", "left")({ $el: new FakeElement({ left: 12, right: 76, top: 12, bottom: 788 }) })
		expect(cards.insets.left).toBe(76)
	})
})
