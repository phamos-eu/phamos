import { beforeEach, describe, expect, it, vi } from "vitest"

const call = vi.fn()
vi.mock("frappe-ui", () => ({ call: (...args) => call(...args), toast: vi.fn() }))

const { useChannelSpaces } = await import("./useChannelSpaces.js")

const ROOT = { name: "m1", owner: "a@x", text: "Lunch?", replies: 0 }

function setup() {
	const handlers = {}
	const socket = { on: (event, fn) => (handlers[event] = fn), off: vi.fn() }
	const chats = useChannelSpaces(socket)
	call.mockImplementation(async (method = "") => {
		if (method.endsWith("get_channel_spaces")) return [{ area: "kitchen", title: "Kitchen", messages: [ROOT] }]
		if (method.endsWith("get_thread")) return { root: ROOT, messages: [] }
		if (method.endsWith("send_thread_reply")) return { name: "r1", owner: "b@x", text: "Yes" }
	})
	return { chats, live: (data) => handlers.ophice_channel_message(data) }
}

describe("channel spaces: threads", () => {
	beforeEach(() => call.mockReset())

	it("a reply sent here and then seen live counts once on its message", async () => {
		const { chats, live } = setup()
		chats.start()
		await vi.waitFor(() => expect(chats.spaces.value.kitchen).toBeTruthy())
		await chats.openThread("kitchen", ROOT)
		expect(await chats.reply("Yes")).toBe(true)
		live({ area: "kitchen", thread: "m1", message: { name: "r1", owner: "b@x", text: "Yes" } })
		expect(chats.thread.value.messages.map((m) => m.name)).toEqual(["r1"])
		expect(chats.spaces.value.kitchen.messages[0].replies).toBe(1)
		chats.stop()
	})

	it("a live reply in a closed thread only counts on its message", async () => {
		const { chats, live } = setup()
		chats.start()
		await vi.waitFor(() => expect(chats.spaces.value.kitchen).toBeTruthy())
		live({ area: "kitchen", thread: "m1", message: { name: "r2", owner: "c@x", text: "Me too" } })
		expect(chats.thread.value).toBe(null)
		expect(chats.spaces.value.kitchen.messages.map((m) => [m.name, m.replies])).toEqual([["m1", 1]])
		chats.stop()
	})

	it("a live channel message joins the list, not a thread", async () => {
		const { chats, live } = setup()
		chats.start()
		await vi.waitFor(() => expect(chats.spaces.value.kitchen).toBeTruthy())
		live({ area: "kitchen", thread: null, message: { name: "m2", owner: "c@x", text: "Hi" } })
		expect(chats.spaces.value.kitchen.messages.map((m) => m.name)).toEqual(["m1", "m2"])
		chats.stop()
	})
})

describe("channel spaces: polling", () => {
	it("a poll keeps live messages after the server's newest, and drops older ones it left out", async () => {
		const at = (name, time) => ({ name, owner: "a@x", text: name, creation: `2026-12-20 10:00:${time}` })
		let list = [at("m1", "01"), at("m2", "02")]
		call.mockReset()
		call.mockImplementation(async () => [{ area: "kitchen", title: "Kitchen", messages: list }])
		const handlers = {}
		const chats = useChannelSpaces({ on: (e, fn) => (handlers[e] = fn), off: vi.fn() })
		chats.start()
		await vi.waitFor(() => expect(chats.spaces.value.kitchen).toBeTruthy())
		handlers.ophice_channel_message({ area: "kitchen", message: at("m3", "03") })
		// The server now shows its newest two: m1 fell out, m3 is in; m4 came live meanwhile.
		handlers.ophice_channel_message({ area: "kitchen", message: at("m4", "04") })
		list = [at("m2", "02"), at("m3", "03")]
		await chats.reload()
		expect(chats.spaces.value.kitchen.messages.map((m) => m.name)).toEqual(["m2", "m3", "m4"])
		chats.stop()
	})
})

describe("channel spaces: another channel", () => {
	it("nothing of the old channel stays when the space gets another one", async () => {
		const at = (name, time) => ({ name, owner: "a@x", text: name, creation: `2026-12-20 10:00:${time}` })
		let answer = { area: "kitchen", channel: "A", title: "Kitchen", messages: [at("a1", "09")] }
		call.mockReset()
		call.mockImplementation(async () => [answer])
		const chats = useChannelSpaces({ on: vi.fn(), off: vi.fn() })
		chats.start()
		await vi.waitFor(() => expect(chats.spaces.value.kitchen).toBeTruthy())
		answer = { area: "kitchen", channel: "B", title: "Kitchen", messages: [at("b1", "01")] }
		await chats.reload()
		expect(chats.spaces.value.kitchen.messages.map((m) => m.name)).toEqual(["b1"])
		chats.stop()
	})
})
