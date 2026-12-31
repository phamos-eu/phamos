// One chat as ChannelChat shows it (the cockpit chat, a chat with someone): its messages, the
// unfolded thread, and sending that shows the message at once (speed, PM 2026-12-22) as a pending
// bubble, swapped for the server's row when it answers and taken out again if it fails.
import { computed, onBeforeUnmount, ref } from "vue"
import { toast } from "frappe-ui"
import { useDocRealtime } from "@spa/composables/useDocRealtime.js"
import { pendingMessage, settle } from "@spa/utils/outbox.js"
import { toggledReactions } from "@spa/utils/chatExtras.js"

// Realtime may be down (it is on the local bench): poll as well, so the chat still catches up.
const POLL_MS = 10000

function failed(e) {
	toast({ title: e?.messages?.[0] || e?.message || String(e), icon: "alert-circle" })
}

/**
 * @param {object} api
 * @param {() => Promise<{channel, messages}>} api.load the latest messages
 * @param {(text) => Promise<{channel?, message}|object>} api.send a message's row (or { channel, message })
 * @param {(name) => Promise<{root, messages}>} api.loadThread
 * @param {(root, text, extra?) => Promise<object>} api.reply a reply's row
 * @param {(message, emoji) => Promise<Array>} [api.react] give or take back my reaction (#2476)
 * @param {string} me
 */
export function useConversation(api, me) {
	const channel = ref(null)
	const messages = ref([])
	/** The unfolded thread: { root, messages, loading } or null */
	const thread = ref(null)

	const names = computed(() => {
		const map = {}
		for (const m of [...messages.value, ...(thread.value?.messages || [])]) if (m.full_name) map[m.owner] = m.full_name
		return map
	})
	const nameOf = (user) => names.value[user] || user

	/** Take what the server says, keeping bubbles still on their way. */
	function show(data) {
		if (data?.channel !== undefined) channel.value = data.channel
		messages.value = [...(data?.messages || []), ...messages.value.filter((m) => m.pending)]
	}

	function clear() {
		channel.value = null
		messages.value = []
		thread.value = null
	}

	let generation = 0
	async function refresh() {
		const asked = generation
		try {
			const data = await api.load()
			if (asked !== generation) return
			show(data)
			const open = thread.value
			if (open && !open.loading) {
				const t = await api.loadThread(open.root.name)
				if (asked === generation && thread.value?.root.name === open.root.name) {
					thread.value = { ...t, messages: [...t.messages, ...thread.value.messages.filter((m) => m.pending)], loading: false }
				}
			}
		} catch {
			// The next round tries again.
		}
	}

	/** Start over (another chat): drop what is shown and load it. */
	async function reload() {
		generation++
		clear()
		const asked = generation
		const data = await api.load()
		if (asked === generation) show(data)
		return data
	}

	/** `extra` (#2476): { mentions, reply_to, quote } from ChannelChat; the quote shows at once. */
	async function send(text, extra = null) {
		text = (text || "").trim()
		if (!text) return false
		const asked = generation
		const pending = pendingMessage({ user: me, full_name: nameOf(me) }, text)
		if (extra?.quote) pending.reply_to = { ...extra.quote, text: (extra.quote.text || "").slice(0, 140) }
		messages.value = [...messages.value, pending]
		try {
			const answer = await (extra ? api.send(text, extra) : api.send(text))
			const message = answer?.message || answer
			if (asked !== generation) return true
			if (answer?.channel) channel.value = answer.channel
			messages.value = settle(messages.value, pending.name, message)
			return true
		} catch (e) {
			messages.value = settle(messages.value, pending.name, null)
			failed(e)
			return false
		}
	}

	async function openThread(message) {
		if (message.pending) return
		thread.value = { root: message, messages: [], loading: true }
		try {
			const data = await api.loadThread(message.name)
			if (thread.value?.root.name === message.name) thread.value = { ...data, loading: false }
		} catch (e) {
			if (thread.value?.root.name === message.name) thread.value = null
			failed(e)
		}
	}

	function closeThread() {
		thread.value = null
	}

	function countReply(root, by) {
		messages.value = messages.value.map((m) => (m.name === root ? { ...m, replies: Math.max(0, (m.replies || 0) + by) } : m))
	}

	async function reply(text, extra = null) {
		const open = thread.value
		text = (text || "").trim()
		if (!open || !text) return false
		const root = open.root.name
		const pending = pendingMessage({ user: me, full_name: nameOf(me) }, text)
		const inThread = (fn) => {
			if (thread.value?.root.name === root) thread.value = { ...thread.value, messages: fn(thread.value.messages) }
		}
		inThread((list) => [...list, pending])
		countReply(root, 1)
		try {
			const message = await (extra ? api.reply(root, text, extra) : api.reply(root, text))
			inThread((list) => settle(list, pending.name, message))
			return true
		} catch (e) {
			inThread((list) => settle(list, pending.name, null))
			countReply(root, -1)
			failed(e)
			return false
		}
	}

	/** My reaction given or taken back, shown at once; the server's answer, or the old ones if it fails. */
	async function react(message, emoji) {
		if (!api.react || message.pending) return
		const swap = (name, fn) => {
			messages.value = messages.value.map((m) => (m.name === name ? { ...m, reactions: fn(m.reactions) } : m))
			if (thread.value) {
				const t = thread.value
				thread.value = {
					...t,
					root: t.root.name === name ? { ...t.root, reactions: fn(t.root.reactions) } : t.root,
					messages: t.messages.map((m) => (m.name === name ? { ...m, reactions: fn(m.reactions) } : m)),
				}
			}
		}
		const before = message.reactions || []
		swap(message.name, (list) => toggledReactions(list, emoji, me))
		try {
			const reactions = await api.react(message.name, emoji)
			if (Array.isArray(reactions)) swap(message.name, () => reactions)
		} catch (e) {
			swap(message.name, () => before)
			failed(e)
		}
	}

	// Raven announces new messages in the channel's room, and replies in the thread's own room.
	let soonTimer = null
	function soon() {
		clearTimeout(soonTimer)
		soonTimer = setTimeout(refresh, 300)
	}
	const room = useDocRealtime({ doctype: "Raven Channel", name: channel })
	room.on("message_created", soon)
	room.on("message_reacted", soon) // a reaction given in Raven or by someone else (#2476)
	useDocRealtime({ doctype: "Raven Channel", name: computed(() => thread.value?.root.name || null) }).on("message_created", soon)

	let timer = null
	function startPolling() {
		clearInterval(timer)
		timer = setInterval(() => channel.value && refresh(), POLL_MS)
	}
	onBeforeUnmount(() => {
		clearInterval(timer)
		clearTimeout(soonTimer)
	})

	return { channel, messages, thread, nameOf, show, clear, refresh, reload, send, openThread, closeThread, reply, react, startPolling, failed }
}
