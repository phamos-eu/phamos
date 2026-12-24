import { afterEach, describe, expect, it, vi } from "vitest"
import { letGo, spacePresses } from "./cardKeys.js"

const button = () => ({ matches: () => true, blur: vi.fn() })
const card = { contains: () => true }
afterEach(() => vi.unstubAllGlobals())

describe("the keyboard on the cards over the map (#2489)", () => {
	it("Space on a button stays there; everything else goes on to the map", () => {
		const press = (key, target) => {
			const event = { key, target, currentTarget: card, stopPropagation: vi.fn() }
			spacePresses(event)
			return event.stopPropagation.mock.calls.length
		}
		expect([press(" ", {}), press(" ", card), press("w", {})]).toEqual([1, 0, 0])
	})

	it("after a mouse click the button lets go, after Enter it does not", () => {
		const at = button()
		vi.stubGlobal("document", { activeElement: at })
		letGo({ detail: 0, currentTarget: card })
		expect(at.blur).not.toHaveBeenCalled()
		letGo({ detail: 1, currentTarget: card })
		expect(at.blur).toHaveBeenCalled()
		const dialog = { focus: vi.fn() }
		letGo({ detail: 1, currentTarget: card }, dialog)
		expect(dialog.focus).toHaveBeenCalled()
	})

	it("never takes the keyboard from a text field", () => {
		const field = { ...button(), matches: () => false }
		vi.stubGlobal("document", { activeElement: field })
		letGo({ detail: 1, currentTarget: card })
		expect(field.blur).not.toHaveBeenCalled()
	})
})
