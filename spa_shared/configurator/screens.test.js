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

describe("hosting and support (#2378)", () => {
	const ids = (available) => buildScreens(__, available).map((s) => s.id)

	it("are one screen with two blocks", () => {
		const list = ids({ hosting: [{ name: "h" }], sla: [{ name: "s" }], apps: [] })
		expect(list).toContain("operation")
		expect(list).not.toContain("hosting")
		expect(list).not.toContain("sla")
		const screen = buildScreens(__, { hosting: [{ name: "h" }], sla: [] }).find((s) => s.id === "operation")
		expect(screen.blocks.map((b) => b.field)).toEqual(["hosting", "sla"])
	})

	it("the screen is left out without Items, kept with Items in one block", () => {
		expect(ids({ hosting: [], sla: [], apps: [] })).not.toContain("operation")
		expect(ids({ hosting: [], sla: [{ name: "s" }], apps: [] })).toContain("operation")
	})
})

describe("number of users (#2569)", () => {
	it("is the first question of stage D, with and without hosting Items", () => {
		for (const hosting of [[], [{ name: "h" }]]) {
			const first = buildScreens(__, { hosting, sla: [], apps: [] }).find((s) => s.stage === "D")
			expect(first).toMatchObject({ id: "number_of_users", key: "number_of_users", type: "number", min: 1, max: 100000 })
		}
	})
})

describe("apps screen (#2377)", () => {
	it("stays without catalog apps, for the apps a visitor types in", () => {
		expect(buildScreens(__, { apps: [] }).map((s) => s.id)).toContain("apps")
	})
})

describe("timeline (#2379)", () => {
	it("one screen asks start and go-live, with what start means", () => {
		const screens = buildScreens(__, { apps: [] })
		const ids = screens.map((s) => s.id)
		expect(ids).toContain("timeline")
		expect(ids).not.toContain("start_date")
		expect(ids).not.toContain("go_live_target")
		const timeline = screens.find((s) => s.id === "timeline")
		expect(timeline.why).toMatch(/workshop/)
		expect(timeline.blocks.map((b) => b.field)).toEqual(["start_date", "go_live_target"])
	})
})
