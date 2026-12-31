import { beforeEach, describe, expect, it, vi } from "vitest"
import { createSSRApp, h } from "vue"
import { renderToString } from "@vue/server-renderer"

// The chat over the map is a window like the cockpit chat's (PM, 2026-12-23), docked it is only the chat.
vi.mock("frappe-ui", () => ({ FeatherIcon: { setup: () => () => h("i") }, Avatar: { setup: () => () => h("i") } }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text) => text }))
vi.mock("@spa/components/UserAvatar.vue", () => ({ default: { setup: () => () => h("i") } }))

const PEOPLE = [
	{ user: "a@x", full_name: "Anna", online: true, status: null },
	{ user: "me@x", full_name: "Mia", online: true, status: null },
]

async function render(props) {
	const { default: ChannelChat } = await import("@spa/components/ChannelChat.vue")
	return renderToString(
		createSSRApp(ChannelChat, {
			messages: [{ name: "m1", owner: "a@x", text: "Lunch?", creation: "2026-12-23 10:00:00" }],
			title: "Town Square",
			me: "me@x",
			nameOf: (u) => u,
			onSend: () => true,
			people: PEOPLE,
			peopleLabel: "Here now",
			ravenUrl: "/raven/phamos/general",
			hue: 120,
			...props,
		})
	)
}

describe("the chat over the map", () => {
	beforeEach(() => vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} }))

	it("is a window: the people, a bar with Raven and close, edges to resize, in the space's colour", async () => {
		const html = await render()
		expect(html).toContain("Here now (2)")
		expect(html.match(/data-testid="channel-chat-person"/g).length).toBe(2)
		expect(html).toContain('href="/raven/phamos/general"')
		expect(html).toContain('data-testid="channel-chat-close"')
		expect(html.match(/data-testid="window-edge-/g).length).toBe(8)
		expect(html).toContain("--area-h:120")
		expect(html).not.toContain("channel-chat--solid")
	})

	it("stays beside the toolbar, also where it was dragged on a wider screen", async () => {
		const stored = { phamos_ophice_channel_chat_place: '{"left":900,"top":40}', phamos_ophice_channel_chat_window_size: '{"width":600,"height":400}' }
		vi.stubGlobal("localStorage", { getItem: (key) => stored[key] ?? null, setItem: () => {} })
		const html = await render({ coveredRight: 76 })
		expect(html).toContain("left:max(4px, min(900px, 100% - 80px - min(600px, max(220px, 100% - 76px - 8px))))")
	})

	it("docked, it is only the chat", async () => {
		const html = await render({ docked: true })
		expect(html).toContain("Lunch?")
		for (const part of ["channel-chat-people", "channel-chat-bar", "window-edge-"]) expect(html).not.toContain(part)
	})

	it("shows Raven's reactions and quotes; the hover bar and emoji button only where switched on (#2476)", async () => {
		const messages = [
			{ name: "m1", owner: "a@x", text: "Lunch?", creation: "2026-12-23 10:00:00", reactions: [{ emoji: "👍", count: 2, users: ["a@x", "me@x"] }] },
			{ name: "m2", owner: "me@x", text: "Yes", creation: "2026-12-23 10:01:00", reply_to: { name: "m1", owner: "a@x", full_name: "Anna", text: "Lunch?" } },
		]
		const plain = await render({ docked: true, messages })
		expect(plain).toContain("👍 2")
		expect(plain).toContain("channel-msg__reaction--mine")
		expect(plain).toContain('data-testid="channel-chat-quoted"')
		for (const part of ["channel-chat-actions", "channel-chat-emoji-button"]) expect(plain).not.toContain(part)

		const full = await render({ docked: true, messages, onReact: () => {}, canQuote: true, emojiMenu: true, mentionables: PEOPLE })
		expect(full.match(/data-testid="channel-chat-actions"/g).length).toBe(2)
		expect(full).toContain('data-testid="channel-chat-quote"')
		expect(full).toContain('data-testid="channel-chat-emoji-button"')
	})
})
