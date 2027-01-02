// The list of dates next to the calendar (#2615).
import { createSSRApp, reactive } from "vue"
import { renderToString } from "vue/server-renderer"
import { describe, expect, it } from "vitest"
import TimelineScreen from "./TimelineScreen.vue"
import { fromIso } from "./weeks.js"

const MODULES = [
	{ module: "MOD-SALES", title: "Sales", go_live_date: "" },
	{ module: "MOD-HR", title: "HR", go_live_date: "2027-01-18" },
]
const base = { start: "2027-01-11", goLive: "2027-01-18", modules: MODULES, specialDates: [], wentLive: null, today: fromIso("2027-01-04") }

/** The screen's own state, with the events it sends. */
function open(extra = {}) {
	const events = []
	const props = reactive({ ...base, ...extra })
	const screen = TimelineScreen.setup(props, { emit: (...args) => events.push(args), expose: () => {} })
	return { props, screen, events }
}
/** Runs `check` inside a component's setup(), which the screen's setup() needs. */
const inSetup = (check) => () =>
	renderToString(
		createSSRApp({
			setup() {
				check()
				return () => null
			},
		})
	)
const key = (screen) => screen.activeKey.value

describe("TimelineScreen", () => {
	it("marks every chosen week with the numbers of its rows, two rows in one week both", async () => {
		const html = await renderToString(createSSRApp(TimelineScreen, base))
		expect(html).toContain('title="Project start"')
		expect(html).toContain('title="Live by, HR"') // rows 2 and 4 share the week
		expect(html).toContain("Together with the system") // Sales has no date of its own
		expect(html).not.toContain("Pick in calendar")
	})

	it("counts the rows that don't fit when more than three share a week", async () => {
		const modules = ["A", "B", "C"].map((title) => ({ module: title, title, go_live_date: "2027-01-18" }))
		const html = await renderToString(createSSRApp(TimelineScreen, { ...base, modules }))
		expect(html).toContain('title="Live by, A, B, C"')
		expect(html).toContain("+2")
	})

	it("the first click sets the start, the next one the go-live", inSetup(() => {
		const { props, screen, events } = open({ start: "", goLive: "", modules: [] })
		expect(key(screen)).toBe("start")
		screen.onPick("2027-01-11")
		expect(events.pop()).toEqual(["range", { start: "2027-01-11", goLive: "" }])
		props.start = "2027-01-11"
		expect(key(screen)).toBe("goLive")
	}))

	it("a chosen module gets the clicked week and stays chosen", inSetup(() => {
		const { screen, events } = open()
		screen.choose(2) // key 3
		screen.onPick("2027-02-01")
		expect(events.pop()).toEqual(["module", "MOD-SALES", "2027-02-01"])
		expect(key(screen)).toBe("module:MOD-SALES")
	}))

	it("Esc takes back only the date of the chosen row", inSetup(() => {
		const { screen, events } = open()
		screen.choose(3)
		screen.onClear()
		expect(events.pop()).toEqual(["module", "MOD-HR", ""])
		screen.choose(1)
		screen.onClear()
		expect(events.pop()).toEqual(["range", { start: "2027-01-11", goLive: "" }])
	}))

	it("a number without a row changes nothing", inSetup(() => {
		const { screen } = open()
		screen.choose(8)
		expect(key(screen)).toBe("goLive")
	}))
})
