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
	it("marks every chosen week, and names all of its rows", async () => {
		const html = await renderToString(createSSRApp(TimelineScreen, base))
		expect(html).toContain('title="Project start"')
		expect(html).toContain('title="Live by, HR"') // both in the same week
		expect(html).toContain("Together with the system") // Sales has no date of its own
		expect(html).not.toContain("Pick in calendar")
	})

	it("counts the modules that don't fit when more than four share a week", async () => {
		const modules = ["A", "B", "C", "D", "E"].map((title) => ({ module: title, title, go_live_date: "2027-01-18" }))
		const html = await renderToString(createSSRApp(TimelineScreen, { ...base, modules }))
		expect(html).toContain('title="Live by, A, B, C, D, E"')
		expect(html).toContain("+2")
	})

	it("modules in one week share it in their colours, a ninth one gets a ring", async () => {
		const at = (title, date) => ({ module: title, title, go_live_date: date })
		let html = await renderToString(createSSRApp(TimelineScreen, { ...base, modules: [at("A", "2027-01-25"), at("B", "2027-01-25")] }))
		expect(html).toMatch(/linear-gradient\(to bottom, [^"]*--date-1[^"]* 0% 50%, [^"]*--date-2[^"]* 50% 100%\)/)
		html = await renderToString(createSSRApp(TimelineScreen, { ...base, modules: [..."ABCDEFGH"].map((m) => at(m, "2027-01-25")) }))
		expect(html).not.toContain("background-color:transparent")
		html = await renderToString(createSSRApp(TimelineScreen, { ...base, modules: [..."ABCDEFGHI"].map((m) => at(m, "2027-01-25")) }))
		expect(html).toContain("border-color:var(--date-1);background-color:transparent")
	})

	it("names the year once, and again only where it differs from the date above", async () => {
		const years = async (extra) => {
			const html = await renderToString(createSSRApp(TimelineScreen, { ...base, ...extra }))
			return [...html.matchAll(/Week \d+ \(from [^)]*?(20\d\d)?\)/g)].map((m) => m[1] || "")
		}
		expect(await years({})).toEqual(["2027", "", ""]) // start, go-live, HR
		expect(await years({ start: "2026-12-14" })).toEqual(["2026", "2027", ""])
		expect(await years({ goLive: "2028-02-14" })).toEqual(["2027", "2028", "2027"])
		expect(await years({ start: "", goLive: "" })).toEqual(["2027"]) // HR is the first date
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
		screen.choose(2) // the third row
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
