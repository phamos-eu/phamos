import { describe, expect, it, vi } from "vitest"
import { nextTick, reactive } from "vue"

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

	it("a hidden card covers nothing (the menus in a meeting, #2559)", () => {
		const cards = useCardInsets(() => ({ width: 1000, height: 800 }))
		const menu = new FakeElement({ left: 924, right: 988, top: 12, bottom: 400 })
		cards.track("menu", "right")(menu)
		expect(cards.coveredRight.menu).toBe(76)
		menu.rect = { left: 0, right: 0, top: 0, bottom: 0 }
		cards.measure()
		expect(cards.coveredRight.menu).toBeUndefined()
		expect(cards.insets.right).toBe(0)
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

	it("tells the edge markers: a tall sidebar moves their edge, a small card is only passed", () => {
		const cards = useCardInsets(() => ({ width: 1000, height: 800 }))
		expect(cards.edge.value).toEqual({ insets: { left: 0, right: 0, top: 0, bottom: 0 }, blocks: [] })
		const zoom = { left: 12, right: 138, top: 758, bottom: 788 }
		cards.track("sidebar", "right")(new FakeElement({ left: 924, right: 988, top: 12, bottom: 788 }))
		cards.track("zoom", "bottom")(new FakeElement(zoom))
		expect(cards.edge.value).toEqual({ insets: { left: 0, right: 76, top: 0, bottom: 0 }, blocks: [zoom] })
	})

	it("a card dragged away from the right covers nothing there any more", () => {
		const cards = useCardInsets(() => ({ width: 1000, height: 800 }))
		const menu = new FakeElement({ left: 924, right: 988, top: 12, bottom: 300 })
		cards.track("menu", "right")(menu)
		expect(cards.coveredRight.menu).toBe(76)
		menu.rect = { left: 400, right: 464, top: 200, bottom: 488 }
		cards.track("menu", "free")(menu)
		expect(cards.coveredRight.menu).toBeUndefined()
	})

	it("reads the cards again when the window changes its size", async () => {
		const view = reactive({ width: 1000, height: 800 })
		const cards = useCardInsets(() => view)
		const zoom = new FakeElement({ left: 12, right: 138, top: 758, bottom: 788 })
		cards.track("zoom", "bottom")(zoom)
		zoom.rect = { left: 12, right: 138, top: 558, bottom: 588 }
		view.height = 600
		await nextTick()
		expect(cards.edge.value.blocks).toEqual([zoom.rect])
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
