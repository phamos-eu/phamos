import { describe, expect, it } from "vitest"
import { overlaps, spot_beside } from "./park.js"

const ball = { width: 64, height: 76 }
const box = ({ left, top }) => ({ left, top, right: left + ball.width, bottom: top + ball.height })

describe("Phriend beside its dialog (#2617)", () => {
	const cases = {
		"a wide window": [{ left: 270, top: 100, right: 1170, bottom: 700 }, { width: 1440, height: 800 }],
		"room on the left only": [{ left: 200, top: 100, right: 1000, bottom: 700 }, { width: 1020, height: 800 }],
		"room below only": [{ left: 20, top: 100, right: 920, bottom: 500 }, { width: 940, height: 800 }],
		"room above only": [{ left: 20, top: 200, right: 920, bottom: 780 }, { width: 940, height: 800 }],
	}
	for (const [name, [panel, view]] of Object.entries(cases))
		it(`covers nothing and stays in the window: ${name}`, () => {
			const spot = box(spot_beside(ball, panel, view))
			expect(overlaps(spot, panel)).toBe(false)
			expect(spot.left).toBeGreaterThanOrEqual(0)
			expect(spot.right).toBeLessThanOrEqual(view.width)
			expect(spot.top).toBeGreaterThanOrEqual(0)
			expect(spot.bottom).toBeLessThanOrEqual(view.height)
		})
	it("keeps clear of the header and the buttons when there is no room", () => {
		const spot = box(spot_beside(ball, { left: 10, top: 10, right: 365, bottom: 790 }, { width: 375, height: 800 }))
		expect(spot.top).toBeGreaterThan(100)
		expect(spot.bottom).toBeLessThan(700)
	})
})
