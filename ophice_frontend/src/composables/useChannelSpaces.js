// Channel spaces on the map: spaces with a Raven channel, read and written here, threads included.
import { ref } from "vue"
import { call, toast } from "frappe-ui"

const API = "phamos.api.ophice_channel"
const EVENT = "ophice_channel_message"
// Realtime may be down: poll as a fallback, so the chats still catch up.
const POLL_MS = 30000
const KEPT = 60

export function useChannelSpaces(socket) {
	/** area name -> { area, title, channel, channel_name, messages } */
	const spaces = ref({})
	/** The open thread: { area, root, messages, loading } or null. */
	const thread = ref(null)
	const sending = ref(false)
	// Replies already counted on their message, so a reply seen twice (sent, then live) counts once.
	const counted = new Set()
	let timer = null

	function add(area, message) {
		const space = spaces.value[area]
		if (!space || space.messages.some((m) => m.name === message.name)) return
		space.messages = [...space.messages, message].slice(-KEPT)
	}

	function addReply(area, root, message) {
		const open = thread.value
		if (open && open.area === area && open.root.name === root && !open.messages.some((m) => m.name === message.name)) {
			open.messages = [...open.messages, message]
			open.root = { ...open.root, replies: open.messages.length }
		}
		if (counted.has(message.name)) return
		if (counted.size > 2000) counted.clear()
		counted.add(message.name)
		const space = spaces.value[area]
		const at = space?.messages.findIndex((m) => m.name === root) ?? -1
		if (at < 0) return
		const messages = [...space.messages]
		messages[at] = { ...messages[at], replies: (messages[at].replies || 0) + 1 }
		space.messages = messages
	}

	async function load() {
		try {
			const list = await call(`${API}.get_channel_spaces`)
			const next = {}
			for (const s of list) {
				// Another channel now: nothing of the old one stays.
				const before = spaces.value[s.area]
				const known = before && before.channel === s.channel ? before.messages : []
				const names = new Set(s.messages.map((m) => m.name))
				// Keep only what arrived live after the server's newest; older ones it left out are
				// just past its few, and would land at the bottom.
				const last = s.messages.length ? messageTime(s.messages[s.messages.length - 1]) : -Infinity
				const newer = known.filter((m) => !names.has(m.name) && messageTime(m) > last)
				next[s.area] = { ...s, messages: [...s.messages, ...newer].slice(-KEPT) }
			}
			spaces.value = next
		} catch {
			// The map works without it.
		}
	}

	function failed(e) {
		toast({ title: e.messages?.[0] || e.message || String(e), icon: "alert-circle" })
	}

	async function send(area, text) {
		text = (text || "").trim()
		if (!text || sending.value) return false
		sending.value = true
		try {
			add(area, await call(`${API}.send_channel_message`, { area, text }))
			return true
		} catch (e) {
			failed(e)
			return false
		} finally {
			sending.value = false
		}
	}

	async function openThread(area, message) {
		thread.value = { area, root: message, messages: [], loading: true }
		try {
			const data = await call(`${API}.get_thread`, { message: message.name })
			// Still the thread asked for (not closed or switched meanwhile).
			if (thread.value?.root.name !== message.name) return
			for (const m of data.messages) counted.add(m.name)
			// Replies that came live while it loaded stay.
			const names = new Set(data.messages.map((m) => m.name))
			const live = thread.value.messages.filter((m) => !names.has(m.name))
			thread.value = { area, root: data.root, messages: [...data.messages, ...live], loading: false }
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
			addReply(open.area, open.root.name, await call(`${API}.send_thread_reply`, { message: open.root.name, text }))
			return true
		} catch (e) {
			failed(e)
			return false
		} finally {
			sending.value = false
		}
	}

	const onEvent = (data) => {
		if (!data?.message || !data.area) return
		if (data.thread) addReply(data.area, data.thread, data.message)
		else add(data.area, data.message)
	}

	function start() {
		load()
		socket?.on?.(EVENT, onEvent)
		timer = setInterval(load, POLL_MS)
	}

	function stop() {
		socket?.off?.(EVENT, onEvent)
		clearInterval(timer)
	}

	return { spaces, thread, sending, send, openThread, closeThread, reply, start, stop, reload: load }
}

/** Raven stores the server's local time ("2026-12-19 09:12:03.123"), read here as the browser's. */
export function messageTime(message) {
	return new Date((message.creation || "").replace(" ", "T")).getTime()
}
