import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { existsSync, readFileSync } from "node:fs"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"
import { createSSRApp, effectScope, h, reactive } from "vue"
import { renderToString } from "@vue/server-renderer"

// The second round of #2468: no bar at the bottom any more. Everything it did is in the dialog at
// the chip (one person, a guest) or in the one in the middle (several people).
const server = vi.hoisted(() => ({ answer: null }))
vi.mock("frappe-ui", () => ({
	Button: { props: ["disabled"], setup: (props, { slots }) => () => h("button", { disabled: props.disabled }, slots.default?.()) },
	FeatherIcon: { setup: () => () => h("i") },
	// No answer yet, unless a test gives one.
	call: () => (server.answer ? Promise.resolve(server.answer) : new Promise(() => {})),
	toast: () => {},
}))
vi.mock("@spa/utils/i18n.js", () => ({
	__: (text, args = []) => text.replace(/\{(\d)\}/g, (_, i) => args[i]),
}))
vi.mock("@spa/components/UserAvatar.vue", () => ({ default: { setup: () => () => h("i") } }))
vi.mock("../utils/ophiceTime.js", () => ({ relativeTime: () => "" }))
vi.mock("./WorkingOnCard.vue", () => ({ default: { setup: () => () => h("i") } }))

const HERE = dirname(fileURLToPath(import.meta.url))
const ANNA = { user: "anna@example.com", full_name: "Anna" }
const BEN = { user: "ben@example.com", full_name: "Ben" }
const GUEST = { user: "guest:1", full_name: "Gina", guest: true }
const at = { x: 100, y: 100 }
const DIALOGS = {
	ChatWithMenu: () => import("./ChatWithMenu.vue"),
	GuestInviteMenu: () => import("./GuestInviteMenu.vue"),
	PeopleDialog: () => import("./PeopleDialog.vue"),
}

beforeEach(() => {
	vi.stubGlobal("window", { innerWidth: 1280, innerHeight: 800, addEventListener() {}, removeEventListener() {} })
	// SharedChats asks again now and then; no timers left behind here.
	vi.stubGlobal("setInterval", () => 0)
})
afterEach(() => vi.unstubAllGlobals())

async function render(name, props) {
	const { default: component } = await DIALOGS[name]()
	return renderToString(createSSRApp(component, props))
}
/** The opening tag of the element with this test id, or "". */
const tag = (html, id) => html.match(new RegExp(`<[^>]*data-testid="${id}"[^>]*>`))?.[0] || ""
const enabled = (html, id) => Boolean(tag(html, id)) && !/\sdisabled/.test(tag(html, id))

async function emittedBy(name, props, run) {
	const { default: component } = await DIALOGS[name]()
	const emitted = []
	const scope = effectScope()
	vi.spyOn(console, "warn").mockImplementation(() => {})
	const state = scope.run(() =>
		component.setup(reactive(props), { emit: (event, ...args) => emitted.push([event, ...args]), expose() {}, attrs: {}, slots: {} })
	)
	run(state)
	scope.stop()
	vi.restoreAllMocks()
	return emitted
}

describe("the dialog of one person (#2468)", () => {
	it("has every action of the old bar, and the shared chats without another click", async () => {
		const html = await render("ChatWithMenu", { person: ANNA, at, onMap: true })
		for (const id of ["go-to", "chat-with-dm", "chat-with-new", "meeting-point"]) expect(enabled(html, id), id).toBe(true)
		expect(tag(html, "shared-chats")).not.toBe("")
	})

	it("keeps chat and meeting point for someone who is not on the map", async () => {
		const html = await render("ChatWithMenu", { person: ANNA, at, onMap: false })
		expect(tag(html, "go-to")).toBe("")
		for (const id of ["chat-with-dm", "chat-with-new", "meeting-point"]) expect(enabled(html, id), id).toBe(true)
	})

	it("has their day only where calendars of colleagues are shown (#2481)", async () => {
		expect(tag(await render("ChatWithMenu", { person: ANNA, at }), "calendar-strip")).toBe("")
		expect(tag(await render("ChatWithMenu", { person: ANNA, at, calendars: true }), "calendar-strip")).not.toBe("")
	})

	it("closed by hand ends the selection too; an action keeps it", async () => {
		expect(await emittedBy("ChatWithMenu", { person: ANNA, at }, (s) => s.dismiss())).toEqual([["dismiss"], ["close"]])
		expect(await emittedBy("ChatWithMenu", { person: ANNA, at }, (s) => s.act("open-channel", "c1"))).toEqual([["open-channel", "c1"], ["close"]])
	})
})

describe("the dialog of a guest (#2468)", () => {
	it("goes to them on the map, without chat", async () => {
		const html = await render("GuestInviteMenu", { guest: GUEST, at, onMap: true })
		expect(enabled(html, "go-to")).toBe(true)
		expect(tag(html, "chat-with-dm")).toBe("")
		expect(tag(await render("GuestInviteMenu", { guest: GUEST, at, onMap: false }), "go-to")).toBe("")
	})

	it("closed by hand ends the selection too", async () => {
		expect(await emittedBy("GuestInviteMenu", { guest: GUEST, at }, (s) => s.dismiss())).toEqual([["dismiss"], ["close"]])
	})
})

describe("the dialog of several people (#2468)", () => {
	const ACTIONS = ["go-to", "selection-chat", "selection-new-chat", "selection-meeting-point", "selection-clear"]

	it("has every action of the old bar, and the shared chats without another click", async () => {
		const html = await render("PeopleDialog", { people: [ANNA, BEN], chatUsers: [ANNA.user, BEN.user], anyOnMap: true })
		for (const id of ACTIONS) expect(enabled(html, id), id).toBe(true)
		expect(html).toContain("2 people")
		expect(tag(html, "people-dialog-handle")).not.toBe("")
		expect(tag(html, "shared-chats")).not.toBe("")
	})

	it("guests only: go to and clear, no chat and no meeting point", async () => {
		const html = await render("PeopleDialog", { people: [GUEST, { ...GUEST, user: "guest:2" }], chatUsers: [], anyOnMap: true })
		expect(ACTIONS.filter((id) => enabled(html, id))).toEqual(["go-to", "selection-clear"])
		expect(tag(html, "shared-chats")).toBe("")
	})
})

describe("Calendar in the dialog of several people (#2481)", () => {
	const people = (count) => Array.from({ length: count }, (_, i) => ({ user: `p${i}@example.com`, full_name: `P${i}` }))
	const button = async (chosen, props = {}) => {
		const chatUsers = chosen.filter((p) => !p.guest).map((p) => p.user)
		return enabled(await render("PeopleDialog", { people: chosen, chatUsers, calendars: true, ...props }), "selection-calendar")
	}

	it("is there for two to ten people, not for guests or where calendars are switched off", async () => {
		expect(await button([ANNA, BEN])).toBe(true)
		expect(await button([ANNA, GUEST])).toBe(true)
		expect(await button(people(10))).toBe(true)
		expect(await button(people(11))).toBe(false)
		expect(await button([GUEST, { ...GUEST, user: "guest:2" }])).toBe(false)
		expect(await button([ANNA, BEN], { calendars: false })).toBe(false)
	})
})

describe("who is left out of the shared chats (#2468)", () => {
	afterEach(() => (server.answer = null))

	/** The list as it looks once the server has answered. */
	async function listWith(skipped, guests = []) {
		const rows = [{ channel: "c1", label: "Celia", type: "DM", unread: 0, others: { count: 0, people: [] } }]
		server.answer = { only_us: rows, with_others: [], total_only_us: 1, total_with_others: 0, skipped }
		const { default: component } = await import("./SharedChats.vue")
		const scope = effectScope()
		vi.spyOn(console, "warn").mockImplementation(() => {})
		const state = scope.run(() => component.setup(reactive({ users: ["celia", "ben"], guests }), { emit() {}, expose() {}, attrs: {}, slots: {} }))
		await vi.waitFor(() => expect(state.data.value).toBeTruthy())
		const html = await renderToString(createSSRApp({ ...component, setup: () => state }, { users: ["celia", "ben"], guests }))
		scope.stop()
		vi.restoreAllMocks()
		return html
	}

	it("names everyone without Raven above the list", async () => {
		const html = await listWith(["Ben", "Cara"])
		expect(html.replaceAll("&#39;", "'")).toContain("Ben, Cara can't chat: no Raven access.")
		expect(html.indexOf("shared-chats-skipped")).toBeLessThan(html.indexOf(">Only us<"))
	})

	it("names the guests selected too", async () => {
		const html = (await listWith(["Ben"], ["Gina"])).replaceAll("&#39;", "'")
		expect(html).toContain("Ben, Gina can't chat: no Raven access.")
		let passedOn
		await emittedBy("PeopleDialog", { people: [ANNA, BEN, GUEST], chatUsers: [ANNA.user, BEN.user] }, (state) => (passedOn = state.guests.value))
		expect(passedOn).toEqual(["Gina"])
	})

	it("says nothing when everyone can chat", async () => {
		const html = await listWith([])
		expect(html).toContain("Only us")
		expect(html).not.toContain("shared-chats-skipped")
	})
})

describe("the page (#2468)", () => {
	const page = readFileSync(join(HERE, "../views/Ophice.vue"), "utf8")

	it("has no selection bar; several people get the dialog in the middle", () => {
		expect(page).not.toContain('data-testid="selection-bar"')
		expect(page).not.toContain("sharedChatsOpen")
		expect(page).toMatch(/<PeopleDialog\s+v-if="me && selectedUsers.length > 1 && !placingPin && !calendarPeople"/)
		expect(existsSync(join(HERE, "PeopleDialog.vue"))).toBe(true)
	})
})
