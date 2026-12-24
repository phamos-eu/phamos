import { describe, expect, it, vi } from "vitest"
import { createSSRApp, h, ref } from "vue"
import { renderToString } from "@vue/server-renderer"

const calendar = vi.hoisted(() => ({ row: null }))
vi.mock("frappe-ui", () => ({
	Button: { setup: (_props, { slots }) => () => h("button", slots.default?.()) },
	FeatherIcon: { setup: () => () => h("i") },
	call: () => new Promise(() => {}),
}))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))
vi.mock("@spa/utils/notify.js", () => ({ notify: { error: vi.fn() } }))
vi.mock("@spa/utils/datetime.js", () => ({
	getFirstDayOfWeekIndex: () => 1,
	nowAsUserDate: () => new Date(2026, 11, 8, 9, 0),
	parseSystemDatetimeToUserDate: (text) => new Date(text.replace(" ", "T")),
}))
vi.mock("@spa/calendar/usePeopleCalendars.js", () => ({
	usePeopleCalendars: () => ({ rows: ref([calendar.row]), asking: ref(""), ask: vi.fn(), refresh: vi.fn() }),
}))

const BEN = { user: "ben@example.com", full_name: "Ben" }
const READ = { calendar: BEN.user, connected: true, level: "details", available: true, complete: true, loading: false, requested: false, entries: [] }
const HIDDEN = { ...READ, level: "none", available: false, complete: false, reason: "not_shared" }

async function strip(row) {
	calendar.row = row
	const { default: CalendarStrip } = await import("./CalendarStrip.vue")
	const page = await renderToString(createSSRApp(CalendarStrip, { person: BEN }))
	const html = page.replace(/<!--[\s\S]*?-->/g, "")
	return { html, button: ["calendar", "ask", "connect"].filter((name) => html.includes(`data-testid="strip-${name}"`)).join() }
}

describe("the day of one person in the dialog on their chip (#2481)", () => {
	it("says until when they are free and shows the busy hours", async () => {
		const entry = { id: "1", title: "Demo", start: "2026-12-08 14:00:00", end: "2026-12-08 15:00:00" }
		const { html, button } = await strip({ ...READ, entries: [entry] })
		expect(html).toContain("Free until 14:00")
		expect(html).toMatch(/left:60%;width:10%/)
		expect(button).toBe("calendar")
	})

	it("a calendar that is not shared offers to ask, and never says free", async () => {
		const { html, button } = await strip(HIDDEN)
		expect(html).toContain("Ask for access")
		expect(html).not.toMatch(/[Ff]ree/)
		expect(button).toBe("ask")
	})

	it("after asking there is nothing to click twice", async () => {
		const { html, button } = await strip({ ...HIDDEN, requested: true })
		expect(html).toContain("Asked for access")
		expect(button).toBe("")
	})

	it("without a calendar of theirs there is no button, without mine it connects it", async () => {
		const nobody = await strip({ ...HIDDEN, connected: false, level: null, reason: "no_calendar" })
		expect(nobody.html).toContain("Calendar not connected")
		expect(nobody.button).toBe("")
		expect((await strip({ ...HIDDEN, level: null, reason: "not_connected" })).button).toBe("connect")
	})

	it("hidden appointments are said, not taken for free time", async () => {
		const { html } = await strip({ ...READ, complete: false })
		expect(html).toContain("Some appointments are hidden")
		expect(html).not.toMatch(/[Ff]ree/)
	})
})
