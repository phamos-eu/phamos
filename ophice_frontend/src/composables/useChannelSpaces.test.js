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
