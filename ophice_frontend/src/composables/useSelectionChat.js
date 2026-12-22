// The chat with the people selected (#2467): one chat box over the map, any Raven channel I may
// read (our DM, a channel of exactly us, or one from the chat menu), threads included.
import { ref } from "vue"
import { call, toast } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { messageTime } from "./useChannelSpaces.js"

const API = "phamos.api.ophice_chat"
const EVENT = "ophice_chat_message"
// DMs and Private channels come live; open channels (and a missing realtime) catch up by polling.
const POLL_MS = 15000
const KEPT = 60

// Server messages may carry HTML (<strong>…</strong>); the notice shows text.
function errorOf(e) {
	const first = e?.messages?.[0] || e?.message || String(e)
	return typeof DOMParser === "undefined" ? first.replace(/<[^>]*>/g, "") : new DOMParser().parseFromString(first, "text/html").body.textContent
}

export function useSelectionChat(socket) {
	/** The open chat: { channel, label, people, url, messages }, or null. */
	const chat = ref(null)
	/** Its open thread: { root, messages, loading }, or null. */
	const thread = ref(null)
	const sending = ref(false)
	const opening = ref(false)
	// Goes up whenever a chat opens, so the box puts the cursor in its field.
	const focusToken = ref(0)
	const counted = new Set()
	let timer = null
	// Only the last chat asked for opens: a slower answer to an earlier click is dropped.
	let asked = 0

	function failed(e) {
		toast({ title: errorOf(e), icon: "alert-circle" })
	}

	function add(message) {
		const open = chat.value
		if (!open || open.messages.some((m) => m.name === message.name)) return
		open.messages = [...open.messages, message].slice(-KEPT)
	}

	function addReply(root, message) {
		const open = thread.value
		if (open && open.root.name === root && !open.messages.some((m) => m.name === message.name)) {
			open.messages = [...open.messages, message]
			open.root = { ...open.root, replies: open.messages.length }
		}
		if (counted.has(message.name)) return
		if (counted.size > 2000) counted.clear()
		counted.add(message.name)
		const messages = chat.value?.messages
		const at = messages?.findIndex((m) => m.name === root) ?? -1
		if (at < 0) return
		const next = [...messages]
		next[at] = { ...next[at], replies: (next[at].replies || 0) + 1 }
		chat.value.messages = next
	}

	async function show(loading) {
		const ticket = ++asked
		opening.value = true
		try {
			const opened = await loading
			if (ticket !== asked) return false
			if (opened.skipped?.length) {
				toast({ title: __("{0} can't chat: no Raven access.", [opened.skipped.join(", ")]), icon: "info" })
			}
			const data = opened.messages ? opened : await call(`${API}.get_chat`, { channel: opened.channel })
			if (ticket !== asked) return false
			thread.value = null
			chat.value = { ...data, messages: data.messages || [] }
			focusToken.value++
			startPolling()
			return true
		} catch (e) {
			if (ticket === asked) failed(e)
			return false
		} finally {
			if (ticket === asked) opening.value = false
		}
	}

	/** The chat with exactly these people: our DM for one, else the channel of exactly us. */
	const open = (users) => show(call(`${API}.open_chat`, { users }))
	/** Another chat with the same people, for a separate topic. */
	const openNew = (users) => show(call(`${API}.new_chat`, { users }))
	/** A channel I may read (from the chat menu). */
	const openChannel = (channel) => show(call(`${API}.get_chat`, { channel }))

	async function reload() {
		const open = chat.value
		if (!open) return
		try {
			const data = await call(`${API}.get_chat`, { channel: open.channel })
			if (chat.value?.channel !== open.channel) return
			const names = new Set(data.messages.map((m) => m.name))
			const last = data.messages.length ? messageTime(data.messages[data.messages.length - 1]) : -Infinity
			const newer = chat.value.messages.filter((m) => !names.has(m.name) && messageTime(m) > last)
			chat.value = { ...data, messages: [...data.messages, ...newer].slice(-KEPT) }
		} catch {
			// Shown again on the next try; the box stays as it was.
		}
	}

	async function send(text) {
		const open = chat.value
		text = (text || "").trim()
		if (!open || !text || sending.value) return false
		sending.value = true
		try {
			const message = await call(`${API}.send_chat_message`, { channel: open.channel, text })
			if (chat.value?.channel === open.channel) add(message)
			return true
		} catch (e) {
			failed(e)
			return false
		} finally {
			sending.value = false
		}
	}

	async function openThread(message) {
		thread.value = { root: message, messages: [], loading: true }
		try {
			const data = await call(`${API}.get_chat_thread`, { message: message.name })
			if (thread.value?.root.name !== message.name) return
			for (const m of data.messages) counted.add(m.name)
			const names = new Set(data.messages.map((m) => m.name))
			const live = thread.value.messages.filter((m) => !names.has(m.name))
			thread.value = { root: data.root, messages: [...data.messages, ...live], loading: false }
		} catch (e) {
			if (thread.value?.root.name === message.name) thread.value = null
			failed(e)
		}
	}

	function closeThread() {
		thread.value = null
	}

	async function reply(text) {
		const open = thread.value
		text = (text || "").trim()
		if (!open || !text || sending.value) return false
		sending.value = true
		try {
			addReply(open.root.name, await call(`${API}.send_chat_thread_reply`, { message: open.root.name, text }))
			return true
		} catch (e) {
			failed(e)
			return false
		} finally {
			sending.value = false
		}
	}

	function close() {
		chat.value = null
		thread.value = null
		clearInterval(timer)
		timer = null
	}

	function startPolling() {
		clearInterval(timer)
		timer = setInterval(reload, POLL_MS)
	}

	const onEvent = (data) => {
		if (!data?.message || !chat.value || data.channel !== chat.value.channel) return
		if (data.thread) addReply(data.thread, data.message)
		else add(data.message)
	}

	function start() {
		socket?.on?.(EVENT, onEvent)
	}

	function stop() {
		socket?.off?.(EVENT, onEvent)
		close()
	}

	return {
		chat,
		thread,
		sending,
		opening,
		focusToken,
		open,
		openNew,
		openChannel,
		send,
		openThread,
		closeThread,
		reply,
		close,
		start,
		stop,
	}
}
