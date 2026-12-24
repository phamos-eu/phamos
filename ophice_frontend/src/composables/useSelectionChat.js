// The chat with the people selected (#2467): one chat box over the map, any Raven channel I may
// read (our DM, a channel of exactly us, or one from the chat menu), threads included.
import { ref } from "vue"
import { call, toast } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { mergeNewer } from "@spa/utils/channelChat.js"
import { createOutbox, settle } from "@spa/utils/outbox.js"
import { extraArgs, pendingQuote, toggledReactions, withReactions } from "@spa/utils/chatExtras.js"

const API = "phamos.api.ophice_chat"
const EVENT = "ophice_chat_message"
const REACTED = "ophice_message_reacted"
// DMs and Private channels come live; open channels (and a missing realtime) catch up by polling.
const POLL_MS = 15000
const FAST_POLL_MS = 4000
const KEPT = 60

// Server messages may carry HTML (<strong>…</strong>); the notice shows text.
function errorOf(e) {
	const first = e?.messages?.[0] || e?.message || String(e)
	return typeof DOMParser === "undefined" ? first.replace(/<[^>]*>/g, "") : new DOMParser().parseFromString(first, "text/html").body.textContent
}

/**
 * @param {object} socket the page's realtime socket, or null
 * @param {object} options
 * @param {() => {user: string, full_name?: string}} options.me
 */
export function useSelectionChat(socket, { me }) {
	/** The open chat: { channel, label, people, url, messages }, or null. */
	const chat = ref(null)
	/** Its open thread: { root, messages, loading }, or null. */
	const thread = ref(null)
	const opening = ref(false)
	// Goes up whenever a chat opens, so the box puts the cursor in its field.
	const focusToken = ref(0)
	const counted = new Set()
	let timer = null
	let lastLoad = 0
	// A reload was put off while messages were on their way.
	let again = false
	const outbox = createOutbox(me, () => {
		if (!again) return
		again = false
		reload()
	})
	const whereOf = (channel, root) => `${channel}\n${root || ""}`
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

	function inThread(root, change) {
		const open = thread.value
		if (open?.root.name !== root) return
		open.messages = change(open.messages)
		open.root = { ...open.root, replies: open.messages.length }
	}

	function countReply(channel, root, by) {
		const open = chat.value
		if (open?.channel !== channel) return
		open.messages = open.messages.map((m) => (m.name === root ? { ...m, replies: Math.max(0, (m.replies || 0) + by) } : m))
	}

	/** Remember a reply as counted; true if it was already. */
	function wasCounted(name) {
		if (counted.has(name)) return true
		if (counted.size > 2000) counted.clear()
		counted.add(name)
		return false
	}

	function addReply(channel, root, message) {
		inThread(root, (list) => (list.some((m) => m.name === message.name) ? list : [...list, message]))
		if (!wasCounted(message.name)) countReply(channel, root, 1)
	}

	function showThread(data) {
		for (const m of data.messages) wasCounted(m.name)
		thread.value = { root: data.root, messages: mergeNewer(data.messages, thread.value.messages), loading: false }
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
		// What the server says while a message of mine is on its way may not have it yet: ask later.
		if (outbox.busy) return void (again = true)
		const stamp = outbox.stamp
		lastLoad = Date.now()
		const late = () => {
			if (chat.value?.channel !== open.channel) return true
			if (stamp === outbox.stamp) return false
			if (outbox.busy) again = true
			else reload()
			return true
		}
		try {
			const data = await call(`${API}.get_chat`, { channel: open.channel })
			if (late()) return
			chat.value = { ...data, messages: mergeNewer(data.messages, chat.value.messages).slice(-KEPT) }
			const root = thread.value?.loading ? null : thread.value?.root.name
			if (!root) return
			const replies = await call(`${API}.get_chat_thread`, { message: root })
			if (thread.value?.root.name === root && !late()) showThread(replies)
		} catch {
			// Shown again on the next try; the box stays as it was.
		}
	}

	/** Shown at once; swapped for the server's row when it answers, taken out again if it fails.
	 * `extra` (#2476): ChannelChat's quote and the people tagged. */
	async function send(text, extra = null) {
		const channel = chat.value?.channel
		text = (text || "").trim()
		if (!channel || !text) return false
		const entry = outbox.hold(whereOf(channel), text)
		const quote = pendingQuote(extra)
		if (quote) entry.message.reply_to = quote
		add(entry.message)
		const show = (message) => {
			const open = chat.value
			if (open?.channel === channel) open.messages = settle(open.messages, entry.message.name, message)
		}
		try {
			show(await outbox.deliver(entry, () => call(`${API}.send_chat_message`, { channel, text, ...extraArgs(extra) })))
			return true
		} catch (e) {
			show(null)
			failed(e)
			return false
		}
	}

	async function openThread(message) {
		// Not known to the server yet: no thread to open.
		if (message.pending) return
		thread.value = { root: message, messages: [], loading: true }
		try {
			const data = await call(`${API}.get_chat_thread`, { message: message.name })
			if (thread.value?.root.name === message.name) showThread(data)
		} catch (e) {
			if (thread.value?.root.name === message.name) thread.value = null
			failed(e)
		}
	}

	function closeThread() {
		thread.value = null
	}

	async function reply(text, extra = null) {
		const channel = chat.value?.channel
		const root = thread.value?.root.name
		text = (text || "").trim()
		if (!channel || !root || !text) return false
		const entry = outbox.hold(whereOf(channel, root), text)
		inThread(root, (list) => [...list, entry.message])
		countReply(channel, root, 1)
		const show = (message) => inThread(root, (list) => settle(list, entry.message.name, message))
		try {
			const message = await outbox.deliver(entry, () => call(`${API}.send_chat_thread_reply`, { message: root, text, ...extraArgs(extra) }))
			show(message)
			// Counted already by a live message that was not taken for this one.
			if (wasCounted(message.name) && entry.arrived !== message.name) countReply(channel, root, -1)
			return true
		} catch (e) {
			show(null)
			countReply(channel, root, -1)
			failed(e)
			return false
		}
	}

	/** My reaction on a message of the chat or its open thread (#2476): shown at once, then the
	 * server's; the old ones again if it fails. Others' reactions come live (onReacted). */
	/** `fn` applied to the reactions of the message called `name`, in the chat or its thread. */
	function setReactions(name, fn) {
		if (chat.value) chat.value.messages = withReactions(chat.value.messages, name, fn)
		const open = thread.value
		if (open) {
			open.messages = withReactions(open.messages, name, fn)
			if (open.root.name === name) open.root = { ...open.root, reactions: fn(open.root.reactions) }
		}
	}

	async function react(message, emoji) {
		if (message.pending) return
		const user = me()?.user
		const swap = (fn) => setReactions(message.name, fn)
		const before = message.reactions || []
		swap((list) => toggledReactions(list, emoji, user))
		try {
			const reactions = await call(`${API}.react_chat_message`, { message: message.name, emoji })
			if (Array.isArray(reactions)) swap(() => reactions)
		} catch (e) {
			swap(() => before)
			failed(e)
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
		lastLoad = Date.now()
		timer = setInterval(() => {
			// Loading a chat marks it read, so not while nobody looks at the page.
			if (globalThis.document?.hidden) return
			// Often while realtime is down, else now and then.
			if (!socket?.connected || Date.now() - lastLoad >= POLL_MS) reload()
		}, FAST_POLL_MS)
	}

	// A reaction given or taken back by anyone, on the map or in Raven (#2476).
	const onReacted = (data) => {
		if (data?.message && Array.isArray(data.reactions)) setReactions(data.message, () => data.reactions)
	}

	const onEvent = (data) => {
		if (!data?.message || !chat.value || data.channel !== chat.value.channel) return
		const { channel, message } = data
		const root = data.thread || null
		// My own message, live before the answer to it: it takes the place of its bubble.
		const entry = outbox.arrive(whereOf(channel, root), message)
		if (entry && root) {
			wasCounted(message.name)
			inThread(root, (list) => settle(list, entry.message.name, message))
		} else if (entry) chat.value.messages = settle(chat.value.messages, entry.message.name, message)
		else if (root) addReply(channel, root, message)
		else add(message)
	}

	function start() {
		socket?.on?.(EVENT, onEvent)
		socket?.on?.(REACTED, onReacted)
	}

	function stop() {
		socket?.off?.(EVENT, onEvent)
		socket?.off?.(REACTED, onReacted)
		close()
	}

	return {
		chat,
		thread,
		opening,
		focusToken,
		open,
		openNew,
		openChannel,
		send,
		openThread,
		closeThread,
		reply,
		react,
		close,
		start,
		stop,
	}
}
