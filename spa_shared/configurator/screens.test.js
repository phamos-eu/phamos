import { readFileSync } from "fs"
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

describe("module cards (#2375)", () => {
	it("no screen asks how far a module should go", () => {
		const texts = buildScreens(__, { apps: [{ name: "a" }] }).map((s) => `${s.question || ""} ${s.why || ""}`)
		expect(texts.join(" ")).not.toMatch(/how far/i)
	})

	it("a card has no control that appears when it is chosen, so its size stays", () => {
		const card = readFileSync(new URL("./ModuleCard.vue", import.meta.url), "utf8")
		const template = card.slice(0, card.indexOf("<script"))
		expect(template).not.toMatch(/<select/)
		expect(template).not.toMatch(/v-if="chosen"\s*class/)
		expect(template).not.toMatch(/v-for="hint/)
	})
})
