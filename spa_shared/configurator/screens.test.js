import { describe, expect, it } from "vitest"
import { buildScreens, buildStages } from "./screens.js"

const __ = (text) => text

describe("stage introductions", () => {
	it("every stage with questions after the start has an introduction", () => {
		const screens = buildScreens(__, { hosting: [{ name: "h" }], sla: [{ name: "s" }], apps: [{ name: "a" }] })
		const asked = new Set(screens.filter((s) => s.key).map((s) => s.stage))
		for (const stage of buildStages(__)) {
			if (stage.id === "A" || !asked.has(stage.id)) continue
			expect(stage.intro?.length, stage.id).toBeGreaterThan(0)
		}
	})

	it("examples sit on the screens, not behind a dialog", () => {
		const screens = buildScreens(__)
		const withExamples = screens.filter((s) => s.examples)
		expect(withExamples.map((s) => s.id)).toEqual(["different", "challenge", "wish"])
	})
})
