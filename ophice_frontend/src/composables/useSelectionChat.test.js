import { beforeEach, describe, expect, it, vi } from "vitest"

const call = vi.fn()
const toast = vi.fn()
vi.mock("frappe-ui", () => ({ call: (...args) => call(...args), toast: (...args) => toast(...args) }))
vi.mock("@spa/utils/i18n.js", () => ({ __: (text, args = []) => text.replace(/\{(\d)\}/g, (_m, i) => args[i]) }))

const { useSelectionChat } = await import("./useSelectionChat.js")

const ROOT = { name: "m1", owner: "a@x", text: "Lunch?", replies: 0, creation: "2026-12-22 10:00:01" }
const CHAT = { channel: "ws-anna-ben-wolf", label: "Anna, Ben, Wolf", people: [], url: "/raven/ws/x", skipped: [] }

function setup() {
	const handlers = {}
	const socket = { on: (event, fn) => (handlers[event] = fn), off: vi.fn() }
	const chat = useSelectionChat(socket, { me: () => ({ user: "w@x", full_name: "Wolf" }) })
	call.mockImplementation(async (method = "", args = {}) => {
		if (method.endsWith("open_chat")) return { ...CHAT, skipped: args.users.includes("nora@x") ? ["Nora"] : [] }
		if (method.endsWith("new_chat")) return { ...CHAT, channel: "ws-anna-ben-wolf-2" }
		if (method.endsWith("get_chat")) return { ...CHAT, channel: args.channel, messages: [ROOT] }
		if (method.endsWith("send_chat_message")) return { name: "m2", owner: "w@x", text: args.text, creation: "2026-12-22 10:00:02" }
		if (method.endsWith("get_chat_thread")) return { root: ROOT, messages: [] }
		if (method.endsWith("send_chat_thread_reply")) return { name: "r1", owner: "w@x", text: args.text }
	})
	chat.start()
	return { chat, live: (data) => handlers.ophice_chat_message(data), reacted: (data) => handlers.ophice_message_reacted(data) }
}

describe("chat with the people selected", () => {
	beforeEach(() => {
		call.mockReset()
		toast.mockReset()
	})

	it("Chat opens the chat of exactly these people with its messages", async () => {
		const { chat } = setup()
		expect(await chat.open(["anna@x", "ben@x"])).toBe(true)
		expect(call).toHaveBeenCalledWith("phamos.api.ophice_chat.open_chat", { users: ["anna@x", "ben@x"] })
		expect(chat.chat.value.channel).toBe(CHAT.channel)
		expect(chat.chat.value.messages.map((m) => m.name)).toEqual(["m1"])
		expect(chat.focusToken.value).toBe(1)
		chat.stop()
	})

	it("New chat opens another channel", async () => {
		const { chat } = setup()
		await chat.openNew(["anna@x", "ben@x"])
		expect(chat.chat.value.channel).toBe("ws-anna-ben-wolf-2")
		chat.stop()
	})

	it("people left out are named in a notice", async () => {
		const { chat } = setup()
		await chat.open(["anna@x", "nora@x"])
		expect(toast).toHaveBeenCalledWith(expect.objectContaining({ title: "Nora can't chat: no Raven access." }))
		chat.stop()
	})

	it("an error leaves no box open", async () => {
		const { chat } = setup()
		call.mockRejectedValueOnce({ messages: ["None of them can chat in Raven."] })
		expect(await chat.open(["nora@x"])).toBe(false)
		expect(chat.chat.value).toBe(null)
		expect(toast).toHaveBeenCalledWith(expect.objectContaining({ title: "None of them can chat in Raven." }))
		chat.stop()
	})

	it("sending adds the message once, also when it comes live afterwards", async () => {
		const { chat, live } = setup()
		await chat.open(["anna@x", "ben@x"])
		expect(await chat.send("Yes")).toBe(true)
		live({ channel: CHAT.channel, thread: null, message: { name: "m2", owner: "w@x", text: "Yes" } })
		expect(chat.chat.value.messages.map((m) => m.name)).toEqual(["m1", "m2"])
		chat.stop()
	})

	it("live messages of another channel are ignored", async () => {
		const { chat, live } = setup()
		await chat.open(["anna@x", "ben@x"])
		live({ channel: "elsewhere", thread: null, message: { name: "x1", owner: "c@x", text: "Hi" } })
		expect(chat.chat.value.messages.map((m) => m.name)).toEqual(["m1"])
		chat.stop()
	})

	it("a reply in a thread counts once on its message", async () => {
		const { chat, live } = setup()
		await chat.open(["anna@x", "ben@x"])
		await chat.openThread(ROOT)
		expect(await chat.reply("Me too")).toBe(true)
		live({ channel: CHAT.channel, thread: "m1", message: { name: "r1", owner: "w@x", text: "Me too" } })
		expect(chat.thread.value.messages.map((m) => m.name)).toEqual(["r1"])
		expect(chat.chat.value.messages[0].replies).toBe(1)
		chat.stop()
	})

	it("a slower answer to an earlier click does not replace the later chat", async () => {
		const { chat } = setup()
		let release
		const slow = new Promise((resolve) => (release = resolve))
		call.mockImplementationOnce(() => slow)
		const first = chat.open(["anna@x"])
		await chat.openChannel("ws-team")
		release({ ...CHAT, channel: "dm-anna", messages: [] })
		expect(await first).toBe(false)
		expect(chat.chat.value.channel).toBe("ws-team")
		chat.stop()
	})

	it("a chat is not loaded, and so not marked read, while the page is hidden", async () => {
		vi.useFakeTimers()
		vi.stubGlobal("document", { hidden: true })
		try {
			const { chat } = setup()
			await chat.openChannel("ws-x")
			call.mockClear()
			await vi.advanceTimersByTimeAsync(60000)
			expect(call).not.toHaveBeenCalled()
			globalThis.document.hidden = false
			await vi.advanceTimersByTimeAsync(4000)
			expect(call).toHaveBeenCalledWith("phamos.api.ophice_chat.get_chat", { channel: "ws-x" })
			chat.stop()
		} finally {
			vi.unstubAllGlobals()
			vi.useRealTimers()
		}
	})

	it("closing empties the box and its thread", async () => {
		const { chat } = setup()
		await chat.openChannel("ws-team")
		expect(chat.chat.value.channel).toBe("ws-team")
		await chat.openThread(ROOT)
		chat.close()
		expect([chat.chat.value, chat.thread.value]).toEqual([null, null])
		chat.stop()
	})

	it("a message shows before the server answers, a second one is taken meanwhile", async () => {
		const { chat } = setup()
		await chat.open(["anna@x"])
		const answers = []
		call.mockImplementation((method, args) => new Promise((resolve) => answers.push({ resolve, args })))
		const sent = [chat.send("One"), chat.send("Two")]
		expect(chat.chat.value.messages.map((m) => m.text)).toEqual(["Lunch?", "One", "Two"])
		for (const [i, name] of ["m2", "m3"].entries()) {
			await vi.waitFor(() => expect(answers.length).toBe(i + 1))
			answers[i].resolve({ name, owner: "w@x", text: answers[i].args.text })
		}
		expect(await Promise.all(sent)).toEqual([true, true])
		expect(chat.chat.value.messages.map((m) => m.name)).toEqual(["m1", "m2", "m3"])
		chat.stop()
	})

	it("a message for a chat closed meanwhile does not land in the next one", async () => {
		const { chat } = setup()
		await chat.open(["anna@x"])
		const sent = chat.send("For Anna")
		await chat.openChannel("ws-team")
		await sent
		expect(chat.chat.value.messages.map((m) => m.text)).toEqual(["Lunch?"])
		chat.stop()
	})

	it("shows a reaction given by someone else at once (#2476)", async () => {
		const { chat, reacted } = setup()
		await chat.open(["anna@x", "ben@x"])
		reacted({ message: "m1", reactions: [{ emoji: "👍", count: 1, users: ["a@x"] }] })
		expect(chat.chat.value.messages[0].reactions).toEqual([{ emoji: "👍", count: 1, users: ["a@x"] }])
		reacted({ message: "m1", reactions: [] })
		expect(chat.chat.value.messages[0].reactions).toEqual([])
	})
})
