import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const call = vi.fn()
const toast = vi.fn()
vi.mock("frappe-ui", () => ({ call: (...args) => call(...args), toast: (...args) => toast(...args) }))

const { useChannelSpaces } = await import("./useChannelSpaces.js")

const ME = { user: "b@x", full_name: "Ben" }
const ROOT = { name: "m1", owner: "a@x", text: "Lunch?", replies: 0, creation: "2026-12-23 10:00:01" }

function setup() {
	const handlers = {}
	const socket = { on: (event, fn) => (handlers[event] = fn), off: vi.fn() }
	const chats = useChannelSpaces(socket, { me: () => ME })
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
		const chats = useChannelSpaces({ on: (e, fn) => (handlers[e] = fn), off: vi.fn() }, { me: () => ME })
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
		const chats = useChannelSpaces({ on: vi.fn(), off: vi.fn() }, { me: () => ME })
		chats.start()
		await vi.waitFor(() => expect(chats.spaces.value.kitchen).toBeTruthy())
		answer = { area: "kitchen", channel: "B", title: "Kitchen", messages: [at("b1", "01")] }
		await chats.reload()
		expect(chats.spaces.value.kitchen.messages.map((m) => m.name)).toEqual(["b1"])
		chats.stop()
	})
})

describe("channel spaces: a message shows at once", () => {
	const row = (name, text, owner = ME.user) => ({ name, owner, text, creation: "2026-12-23 10:00:05" })
	const texts = (chats) => chats.spaces.value.kitchen.messages.map((m) => [m.text, Boolean(m.pending)])
	let handlers, chats, answers, socket

	/** Every send waits until its answer is given: answers[0].resolve(row) / .reject(error). */
	beforeEach(async () => {
		call.mockReset()
		toast.mockReset()
		handlers = {}
		answers = []
		call.mockImplementation((method, args) => {
			if (method.endsWith("get_channel_spaces")) return Promise.resolve([{ area: "kitchen", channel: "A", title: "Kitchen", messages: [ROOT] }])
			if (method.endsWith("get_thread")) return Promise.resolve({ root: ROOT, messages: [] })
			return new Promise((resolve, reject) => answers.push({ resolve, reject, args }))
		})
		socket = { connected: true, on: (event, fn) => (handlers[event] = fn), off: vi.fn() }
		chats = useChannelSpaces(socket, { me: () => ME, watching: () => true })
		chats.start()
		await vi.waitFor(() => expect(chats.spaces.value.kitchen).toBeTruthy())
	})
	afterEach(() => {
		chats.stop()
		vi.useRealTimers()
	})

	it("before the server answers, then as the server has it", async () => {
		const sent = chats.send("kitchen", " Hello ")
		expect(texts(chats)).toEqual([["Lunch?", false], ["Hello", true]])
		await vi.waitFor(() => expect(answers.length).toBe(1))
		answers[0].resolve(row("m2", "Hello"))
		expect(await sent).toBe(true)
		expect(chats.spaces.value.kitchen.messages.map((m) => m.name)).toEqual(["m1", "m2"])
	})

	it("a second one right after the first is taken too, and they arrive in order", async () => {
		const sent = [chats.send("kitchen", "One"), chats.send("kitchen", "Two")]
		expect(texts(chats).slice(1)).toEqual([["One", true], ["Two", true]])
		await vi.waitFor(() => expect(answers.length).toBe(1))
		expect(answers[0].args.text).toBe("One")
		answers[0].resolve(row("m2", "One"))
		await vi.waitFor(() => expect(answers.length).toBe(2))
		answers[1].resolve(row("m3", "Two"))
		expect(await Promise.all(sent)).toEqual([true, true])
		expect(texts(chats).slice(1)).toEqual([["One", false], ["Two", false]])
	})

	it("goes away again if it cannot be sent, and the next one still goes", async () => {
		const sent = [chats.send("kitchen", "One"), chats.send("kitchen", "Two")]
		await vi.waitFor(() => expect(answers.length).toBe(1))
		answers[0].reject({ messages: ["This space has no chat."] })
		expect(await sent[0]).toBe(false)
		expect(toast).toHaveBeenCalledWith(expect.objectContaining({ title: "This space has no chat." }))
		await vi.waitFor(() => expect(answers.length).toBe(2))
		answers[1].resolve(row("m3", "Two"))
		expect(await sent[1]).toBe(true)
		expect(texts(chats).slice(1)).toEqual([["Two", false]])
	})

	it("is not shown twice when it comes live before the answer", async () => {
		const sent = chats.send("kitchen", "Hello")
		await vi.waitFor(() => expect(answers.length).toBe(1))
		handlers.ophice_channel_message({ area: "kitchen", thread: null, message: row("m2", "Hello") })
		expect(texts(chats).slice(1)).toEqual([["Hello", false]])
		answers[0].resolve(row("m2", "Hello"))
		await sent
		expect(texts(chats).slice(1)).toEqual([["Hello", false]])
	})

	it("a reply shows and counts at once, once", async () => {
		await chats.openThread("kitchen", ROOT)
		const sent = chats.reply("Yes")
		expect(chats.thread.value.messages.map((m) => m.text)).toEqual(["Yes"])
		expect(chats.spaces.value.kitchen.messages[0].replies).toBe(1)
		await vi.waitFor(() => expect(answers.length).toBe(1))
		handlers.ophice_channel_message({ area: "kitchen", thread: "m1", message: row("r1", "Yes") })
		answers[0].resolve(row("r1", "Yes"))
		await sent
		expect(chats.thread.value.messages.map((m) => m.name)).toEqual(["r1"])
		expect(chats.spaces.value.kitchen.messages[0].replies).toBe(1)
	})

	it("a reply that fails is not counted", async () => {
		await chats.openThread("kitchen", ROOT)
		const sent = chats.reply("Yes")
		await vi.waitFor(() => expect(answers.length).toBe(1))
		answers[0].reject(new Error("offline"))
		expect(await sent).toBe(false)
		expect(chats.thread.value.messages).toEqual([])
		expect(chats.spaces.value.kitchen.messages[0].replies).toBe(0)
	})

	it("a poll does not take a message away that is on its way", async () => {
		const sent = chats.send("kitchen", "Hello")
		await vi.waitFor(() => expect(answers.length).toBe(1))
		const polls = () => call.mock.calls.filter(([m]) => m.endsWith("get_channel_spaces")).length
		const before = polls()
		await chats.reload()
		expect(polls()).toBe(before)
		expect(texts(chats).slice(1)).toEqual([["Hello", true]])
		answers[0].resolve(row("m2", "Hello"))
		await sent
		// Put off, not dropped.
		await vi.waitFor(() => expect(polls()).toBe(before + 1))
		expect(texts(chats).slice(1)).toEqual([["Hello", false]])
	})

	it("polls every few seconds only while realtime is down, the open thread too", async () => {
		chats.stop()
		vi.useFakeTimers()
		chats.start()
		await vi.advanceTimersByTimeAsync(0)
		await chats.openThread("kitchen", ROOT)
		const asked = (name) => call.mock.calls.filter(([m]) => m.endsWith(name)).length
		let [spaces, threads] = [asked("get_channel_spaces"), asked("get_thread")]
		await vi.advanceTimersByTimeAsync(12000)
		expect([asked("get_channel_spaces") - spaces, asked("get_thread") - threads]).toEqual([0, 0])
		socket.connected = false
		await vi.advanceTimersByTimeAsync(12000)
		expect([asked("get_channel_spaces") - spaces, asked("get_thread") - threads]).toEqual([3, 3])
	})
})
