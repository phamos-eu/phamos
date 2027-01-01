// A name typed into a list counts without "Add" when the visitor goes on (#2542).
import { createSSRApp } from "vue"
import { renderToString } from "vue/server-renderer"
import ConfiguratorFlow from "./ConfiguratorFlow.vue"
import QuestionScreen from "./QuestionScreen.vue"

/** Runs `check` where a component's setup() runs: no DOM here, and setup() needs the render context. */
const inSetup = (check) => () =>
	renderToString(
		createSSRApp({
			setup() {
				check()
				return () => null
			},
		})
	)

/** The flow on `screenId` with the list under `refName` and "Shopware 6" typed into it, not added. */
function typed(screenId, refName, updateName) {
	const flow = ConfiguratorFlow.setup(
		{ catalog: { modules: [], hosting: [], sla: [] }, lang: "en", storage: null },
		{ expose() {}, emit() {} }
	)
	flow.goto(screenId)
	let list
	const screen = refName === "otherApps" ? flow.screen.value.other : flow.screen.value
	const field = QuestionScreen.setup(
		{ screen, value: flow.valueOf(screen), items: [], modules: [] },
		{ expose: (api) => (list = api), emit: (_event, value) => flow[updateName](value) }
	)
	field.draft.value = " Shopware 6 "
	flow[refName].value = list
	return { flow, field }
}

describe("typed but not added names", () => {
	for (const move of ["next", "back"]) {
		it(`${move} keeps another system`, inSetup(() => {
			const { flow, field } = typed("integrations", "question", "update")
			flow[move]()
			expect(flow.answers.answers.integrations).toEqual(["Shopware 6"])
			expect(field.draft.value).toBe("")
			expect(flow.screen.value.id).not.toBe("integrations")
		}))
	}

	it("continuing keeps another app", inSetup(() => {
		const { flow } = typed("apps", "otherApps", "updateOther")
		flow.next()
		expect(flow.answers.answers.other_apps).toEqual(["Shopware 6"])
	}))

	it("skipping drops it", inSetup(() => {
		const { flow, field } = typed("integrations", "question", "update")
		flow.skip(true)
		expect(flow.answers.answers.integrations).toEqual([])
		expect(flow.answers.skipped).toContain("integrations")
		expect(field.draft.value).toBe("")
	}))
})
