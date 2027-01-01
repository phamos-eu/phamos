import { afterEach, describe, expect, it, vi } from "vitest"
import { existsSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { createRenderer, createSSRApp, h, nextTick, shallowRef } from "vue"
import { renderToString } from "@vue/server-renderer"

// #2448: the people list is gone; its two settings live in the dialog on my own chip. Since #2490
// that is one sheet: nothing folded, nothing behind another button.
vi.mock("frappe-ui", () => ({
	FeatherIcon: { setup: () => () => h("i") },
}))
const notified = vi.hoisted(() => [])
vi.mock("@spa/utils/notify.js", () => ({ notify: { error: (message) => notified.push(message) } }))
vi.mock("@spa/components/UserAvatar.vue", () => ({ default: { setup: () => () => h("i") } }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]) }))
vi.mock("../utils/ophiceTime.js", () => ({
	fromLocalInput: () => null,
	myZone: () => "Europe/Berlin",
	toLocalInput: () => "",
	tomorrowAt: () => new Date(),
}))
const HERE = dirname(fileURLToPath(import.meta.url))

async function render(props, slots) {
	const { default: StatusMenu } = await import("./StatusMenu.vue")
	return renderToString(createSSRApp({ render: () => h(StatusMenu, { status: null, onSave: async () => {}, ...props }, slots) }))
}
const checked = (html, id) => new RegExp(`<input[^>]*data-testid="${id}"[^>]*checked`).test(html) || new RegExp(`<input[^>]*checked[^>]*data-testid="${id}"`).test(html)

describe("my day in the dialog on my own chip (#2490)", () => {
	const cockpit = { route: "/personal-cockpit", title: "Personal Cockpit", logo: "x.png" }
	const day = { default: () => h("p", "slot content") }

	it("shows everything at once: status, my day, the Personal Cockpit, flag, notifications, switches", async () => {
		const html = await render({ cockpit }, day)
		expect(html).toContain("slot content")
		expect(html).toContain("Open Personal Cockpit")
		for (const id of ["status-away", "status-settings", "flag-button", "encounter-bell"]) expect(html).toContain(`data-testid="${id}"`)
	})

	it("has no button for a cockpit I may not open", async () => {
		expect(await render({}, day)).not.toContain("open-personal-cockpit")
	})

	it("marks my status and offers note and time only where they apply", async () => {
		const pressed = (html) => html.match(/aria-pressed="true" data-testid="(status-[a-z]+)"/)?.[1]
		const available = await render({})
		expect(pressed(available)).toBe("status-available")
		expect(available).not.toContain("status-note")
		const brb = await render({ status: { kind: "brb", note: "Coffee" } })
		expect(pressed(brb)).toBe("status-brb")
		expect(brb).toContain('value="Coffee"')
		expect(brb).not.toContain("status-back-at")
		expect(await render({ status: { kind: "away", until: "2026-10-14T12:00:00Z" } })).toContain("status-back-at")
	})

	it("says on each status what happens when someone walks up to me (#2292)", async () => {
		const html = await render({})
		const meaning = (id) => html.match(new RegExp(`title="([^"]*)"[^>]*data-testid="${id}"`))?.[1]
		expect(meaning("status-available")).toContain("microphone and camera are on right away")
		expect(meaning("status-brb")).toContain("You join muted")
		expect(meaning("status-away")).toBe("Nobody can walk up to you or call you.")
	})
})

describe("a status that can't be saved (#2490)", () => {
	const refuse = () => Promise.reject(new Error("No connection"))
	afterEach(() => vi.unstubAllGlobals())

	/** The dialog as it is open on the page, without its markup; `close()` takes it away. */
	async function open(props) {
		const { default: StatusMenu } = await import("./StatusMenu.vue")
		vi.stubGlobal("window", { addEventListener() {}, removeEventListener() {} })
		let state
		const { createApp } = createRenderer({ createComment: () => ({}), insert() {}, remove() {}, parentNode: () => null, nextSibling: () => null })
		const app = createApp({ ...StatusMenu, render: () => null, setup: (given, context) => (state = StatusMenu.setup(given, context)) }, { status: { kind: "brb", note: "" }, ...props })
		app.mount({})
		return { state, close: () => app.unmount() }
	}

	it("says so in the dialog while it is open", async () => {
		notified.length = 0
		const { state, close } = await open({ onSave: refuse })
		await state.save()
		expect(state.error.value).toBe("No connection")
		close()
		expect(notified).toEqual([])
	})

	it("says so in a message when the dialog was closed right after typing", async () => {
		notified.length = 0
		const { state, close } = await open({ onSave: refuse })
		state.typed()
		close()
		await vi.waitFor(() => expect(notified).toEqual(["No connection"]))
	})

	it("says so in a message when it was closed while saving", async () => {
		notified.length = 0
		const { state, close } = await open({ onSave: refuse })
		const saving = state.save()
		close()
		await saving
		expect(notified).toEqual(["No connection"])
	})
})

describe("a status that changes while the dialog is open (#2515)", () => {
	afterEach(() => vi.unstubAllGlobals())

	/** The dialog on a page whose status can change; `saves` are the requests on their way. */
	async function open(first = null) {
		const { default: StatusMenu } = await import("./StatusMenu.vue")
		vi.stubGlobal("window", { addEventListener() {}, removeEventListener() {} })
		let state
		const status = shallowRef(first)
		const saves = []
		// As the page does it: a finished save brings the stored status back.
		const onSave = (values) =>
			new Promise((resolve, reject) => {
				const done = () => resolve((status.value = values.kind ? { ...values } : null))
				saves.push({ values, done, refuse: () => reject(new Error("No connection")) })
			})
		const Dialog = { ...StatusMenu, render: () => null, setup: (given, context) => (state = StatusMenu.setup(given, context)) }
		const { createApp } = createRenderer({ createComment: () => ({}), insert() {}, remove() {}, parentNode: () => null, nextSibling: () => null })
		createApp({ render: () => h(Dialog, { status: status.value, onSave }) }).mount({})
		const arrived = (count) => vi.waitFor(() => expect(saves).toHaveLength(count))
		return { state, status, saves, arrived }
	}
	const settled = () => new Promise((resolve) => setTimeout(resolve))

	it("keeps the last click while an older one is still being saved", async () => {
		const { state, saves, arrived } = await open()
		state.choose("brb")
		state.choose("")
		await arrived(1)
		saves[0].done()
		await arrived(2)
		await settled()
		expect(state.kind.value).toBe("")
		saves[1].done()
		await settled()
		expect(state.kind.value).toBe("")
	})

	it("does not go back or complain when only the older save failed", async () => {
		const { state, saves, arrived } = await open({ kind: "brb", note: "" })
		state.choose("")
		state.choose("brb")
		await arrived(1)
		state.choose("")
		saves[0].refuse()
		await arrived(2)
		await settled()
		expect(state.kind.value).toBe("")
		expect(state.error.value).toBe("")
		saves[1].done()
		await arrived(3)
		saves[2].refuse()
		await settled()
		// The newest one failed: the buttons show what is stored, and it says so.
		expect(state.kind.value).toBe("brb")
		expect(state.error.value).toBe("No connection")
	})

	it("takes over a note from another tab, but not over what I am typing", async () => {
		const { state, status } = await open({ kind: "brb", note: "Coffee" })
		status.value = { kind: "brb", note: "Back at the door" }
		await nextTick()
		expect(state.note.value).toBe("Back at the door")
		state.note.value = "On the ph"
		state.typed()
		status.value = { kind: "brb", note: "Coffee" }
		await nextTick()
		expect(state.note.value).toBe("On the ph")
		status.value = null
		await nextTick()
		expect(state.kind.value).toBe("")
	})
})

describe("status menu settings (#2448)", () => {
	it("shows both settings with their current values", async () => {
		const on = await render({ autoCockpit: true, hideDetails: true })
		expect(on).toContain("Open cockpits in their spaces")
		expect(on).toContain("Hide my details")
		expect(checked(on, "auto-cockpit")).toBe(true)
		expect(checked(on, "hide-details")).toBe(true)
		const off = await render({ autoCockpit: false, hideDetails: false })
		expect(checked(off, "auto-cockpit")).toBe(false)
		expect(checked(off, "hide-details")).toBe(false)
	})

	it("switches the timer reminders, only for who has a timer (#2494)", async () => {
		const onTimerReminders = () => {}
		expect(checked(await render({ timerReminders: true, onTimerReminders }), "timer-reminders")).toBe(true)
		expect(checked(await render({ timerReminders: false, onTimerReminders }), "timer-reminders")).toBe(false)
		expect(await render({ timerReminders: true })).not.toContain("timer-reminders")
		const page = readFileSync(join(HERE, "../views/Ophice.vue"), "utf8")
		expect(page).toContain(':on-timer-reminders="timer.state?.available ? setTimerReminders : null"')
		expect(page).toMatch(/<TimerMenu [^>]*:remind="timerReminders" :status="me\?\.status"/)
	})

	it("holds my flag and the chat notifications, from the old sidebar (#2496)", async () => {
		const html = await render({ bell: "muted" })
		expect(html).toContain('data-testid="flag-button"')
		expect(html).toContain("Chat notifications muted")
		const planted = await render({ flag: { color: "red", pattern: "plain" } })
		expect(planted).toContain('data-testid="flag-planted"')
		expect(planted).not.toContain('data-testid="flag-button"')
	})

	it("opens from my chip only, with my day in it; the timer is on the map (#2496, #2489)", () => {
		const page = readFileSync(join(HERE, "../views/Ophice.vue"), "utf8")
		const menu = page.slice(page.indexOf("<StatusMenu"), page.indexOf("</StatusMenu>"))
		for (const part of ["<MyAppointments />", "<MyGitlabIssues @play=\"playFromMyChip\" />"]) expect(menu).toContain(part)
		expect(page).not.toContain("MyTimesheet")
		for (const wire of ['@flag-place="startFlagPlacing"', '@flag-drag="onFlagDrag"', '@bell="clickBell"', ':at="statusAt"']) expect(menu).toContain(wire)
		// Planted, the dragged row is gone before its `dragend`: the drop itself ends the drag and
		// closes the dialog. A cancelled drag or a refused spot leaves it open, to try again.
		const drop = page.slice(page.indexOf("function onFlagDrop("), page.indexOf("function upsertFlag("))
		expect(drop).toContain("onFlagDrag(false)")
		expect(drop).toMatch(/if \(plantFlag\(.*\)\) statusOpen\.value = false/)
		expect(page.slice(page.indexOf("function onFlagDrag("), page.indexOf("function startFlagPlacing("))).not.toContain("statusOpen")
		expect(page).not.toMatch(/OphiceSidebar/)
		expect(existsSync(join(HERE, "OphiceSidebar.vue"))).toBe(false)
	})

	it("offers to lift the fog only where there is fog (#2484)", async () => {
		expect(await render({})).not.toContain("Lift the fog")
		expect(checked(await render({ onFogLifted: () => {}, fogLifted: true }), "status-fog-lifted")).toBe(true)
		expect(checked(await render({ onFogLifted: () => {} }), "status-fog-lifted")).toBe(false)
	})

	it("is wired to the same setters as before, and the people list is gone", () => {
		const page = readFileSync(join(HERE, "../views/Ophice.vue"), "utf8")
		const menu = page.slice(page.indexOf("<StatusMenu"), page.indexOf("</StatusMenu>"))
		expect(menu).toContain('@auto-cockpit="setAutoCockpit"')
		expect(menu).toContain('@hide="setHideDetails"')
		expect(menu).toContain(':auto-cockpit="autoCockpit"')
		expect(menu).toContain(':hide-details="hideDetails"')
		expect(page).not.toMatch(/PeopleSidebar/)
		expect(existsSync(join(HERE, "PeopleSidebar.vue"))).toBe(false)
		expect(page).toContain("<MapSearch")
	})
})
