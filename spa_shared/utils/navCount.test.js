// Run with `yarn test:spa` (vitest globals, see personal_frontend/vitest.config.js).
import { navCount } from "./navCount.js"

describe("navCount", () => {
	it("shows a positive count, capped at 99+", () => {
		expect([navCount(1), navCount(12), navCount(100)]).toEqual(["1", "12", "99+"])
	})

	it("shows nothing for zero, missing or broken counts", () => {
		expect([navCount(0), navCount(null), navCount(undefined), navCount("x"), navCount(-2)]).toEqual([null, null, null, null, null])
	})
})
