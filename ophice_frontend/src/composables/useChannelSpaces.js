// Channel spaces on the map: spaces with a Raven channel, read and written here, threads included.
import { ref } from "vue"
import { call, toast } from "frappe-ui"
import { mergeNewer } from "@spa/utils/channelChat.js"
import { createOutbox, settle } from "@spa/utils/outbox.js"
import { extraArgs, pendingQuote, toggledReactions, withReactions } from "@spa/utils/chatExtras.js"

const API = "phamos.api.ophice_channel"
const EVENT = "ophice_channel_message"
const REACTED = "ophice_message_reacted"
// Realtime may be down: poll as a fallback, so the chats still catch up. Often while it is down and
// one is reading a chat, else now and then.
const POLL_MS = 30000
const FAST_POLL_MS = 4000
const KEPT = 60

/**
 * @param {object} socket the page's realtime socket, or null
 * @param {object} options
 * @param {() => {user: string, full_name?: string}} options.me
 * @param {() => boolean} [options.watching] a space's chat is on the screen
 */
export function useChannelSpaces(socket, { me, watching = () => false }) {
	/** area name -> { area, title, channel, channel_name, url, messages } */
	const spaces = ref({})
	/** The open thread: { area, root, messages, loading } or null. */
	const thread = ref(null)
	// Replies already counted on their message, so a reply seen twice (sent, then live) counts once.
	const counted = new Set()
	let timer = null
	let lastLoad = 0
	let loads = 0
	// A load was put off while messages were on their way.
	let again = false
	const outbox = createOutbox(me, () => {
		if (!again) return
		again = false
		load()
	})
	const whereOf = (area, root) => `${area}\n${root || ""}`

	function add(area, message) {
		const space = spaces.value[area]
		if (!space || space.messages.some((m) => m.name === message.name)) return
		space.messages = [...space.messages, message].slice(-KEPT)
	}

	function inThread(area, root, change) {
		const open = thread.value
		if (open?.area !== area || open.root.name !== root) return
		open.messages = change(open.messages)
		open.root = { ...open.root, replies: open.messages.length }
	}

	function countReply(area, root, by) {
		const space = spaces.value[area]
		if (!space) return
		space.messages = space.messages.map((m) => (m.name === root ? { ...m, replies: Math.max(0, (m.replies || 0) + by) } : m))
	}

	/** Remember a reply as counted; true if it was already. */
	function wasCounted(name) {
		if (counted.has(name)) return true
		if (counted.size > 2000) counted.clear()
		counted.add(name)
		return false
	}

	function addReply(area, root, message) {
		inThread(area, root, (list) => (list.some((m) => m.name === message.name) ? list : [...list, message]))
		if (!wasCounted(message.name)) countReply(area, root, 1)
	}

	async function load() {
		// What the server says while a message of mine is on its way may not have it yet: ask later.
		if (outbox.busy) return void (again = true)
		const asked = ++loads
		const stamp = outbox.stamp
		lastLoad = Date.now()
		const late = () => {
			if (asked !== loads) return true
			if (stamp === outbox.stamp) return false
			if (outbox.busy) again = true
			else load()
			return true
		}
		try {
			const list = await call(`${API}.get_channel_spaces`)
			if (late()) return
			const next = {}
			for (const s of list) {
				// Another channel now: nothing of the old one stays.
				const before = spaces.value[s.area]
				const known = before && before.channel === s.channel ? before.messages : []
				next[s.area] = { ...s, messages: mergeNewer(s.messages, known).slice(-KEPT) }
			}
			spaces.value = next
			const open = thread.value
			if (!open || open.loading) return
			const data = await call(`${API}.get_thread`, { message: open.root.name })
			if (thread.value?.root.name !== open.root.name || late()) return
			showThread(open.area, data)
		} catch {
			// The map works without it.
		}
	}

	function showThread(area, data) {
		for (const m of data.messages) wasCounted(m.name)
		// Replies that came live while it loaded stay.
		thread.value = { area, root: data.root, messages: mergeNewer(data.messages, thread.value.messages), loading: false }
	}

	function failed(e) {
		toast({ title: e.messages?.[0] || e.message || String(e), icon: "alert-circle" })
	}

	/** Shown at once; swapped for the server's row when it answers, taken out again if it fails.
	 * `extra` (#2476): ChannelChat's quote and the people tagged. */
	async function send(area, text, extra = null) {
		text = (text || "").trim()
		if (!text || !spaces.value[area]) return false
		const entry = outbox.hold(whereOf(area), text)
		const quote = pendingQuote(extra)
		if (quote) entry.message.reply_to = quote
		add(area, entry.message)
		const show = (message) => {
			const space = spaces.value[area]
			if (space) space.messages = settle(space.messages, entry.message.name, message)
		}
		try {
			show(await outbox.deliver(entry, () => call(`${API}.send_channel_message`, { area, text, ...extraArgs(extra) })))
			return true
		} catch (e) {
			show(null)
			failed(e)
			return false
		}
	}

	async function openThread(area, message) {
		// Not known to the server yet: no thread to open.
		if (message.pending) return
		thread.value = { area, root: message, messages: [], loading: true }
		try {
			const data = await call(`${API}.get_thread`, { message: message.name })
			// Still the thread asked for (not closed or switched meanwhile).
			if (thread.value?.root.name === message.name) showThread(area, data)
		} catch (e) {
			if (thread.value?.root.name === message.name) thread.value = null
			failed(e)
		}
	}

	function closeThread() {
		thread.value = null
	}

	async function reply(text, extra = null) {
		const open = thread.value
		text = (text || "").trim()
		if (!open || !text) return false
		const area = open.area
		const root = open.root.name
		const entry = outbox.hold(whereOf(area, root), text)
		inThread(area, root, (list) => [...list, entry.message])
		countReply(area, root, 1)
		const show = (message) => inThread(area, root, (list) => settle(list, entry.message.name, message))
		try {
			const message = await outbox.deliver(entry, () => call(`${API}.send_thread_reply`, { message: root, text, ...extraArgs(extra) }))
			show(message)
			// Counted already by a live message that was not taken for this one.
			if (wasCounted(message.name) && entry.arrived !== message.name) countReply(area, root, -1)
			return true
		} catch (e) {
			show(null)
			countReply(area, root, -1)
			failed(e)
			return false
		}
	}

	/** My reaction on a message of a space's chat or its open thread (#2476): shown at once, then the
	 * server's; the old ones again if it fails. Others' reactions come live (onReacted). */
	/** `fn` applied to the reactions of the message called `name`, wherever it is shown. */
	function setReactions(name, fn) {
		for (const space of Object.values(spaces.value)) {
			if (space.messages.some((m) => m.name === name)) space.messages = withReactions(space.messages, name, fn)
		}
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
			const reactions = await call(`${API}.react_channel_message`, { message: message.name, emoji })
			if (Array.isArray(reactions)) swap(() => reactions)
		} catch (e) {
			swap(() => before)
			failed(e)
		}
	}

	// A reaction given or taken back by anyone, on the map or in Raven (#2476).
	const onReacted = (data) => {
		if (data?.message && Array.isArray(data.reactions)) setReactions(data.message, () => data.reactions)
	}

	const onEvent = (data) => {
		if (!data?.message || !data.area) return
		const { area, message } = data
		const root = data.thread || null
		// My own message, live before the answer to it: it takes the place of its bubble.
		const entry = outbox.arrive(whereOf(area, root), message)
		if (entry && root) {
			wasCounted(message.name)
			inThread(area, root, (list) => settle(list, entry.message.name, message))
		} else if (entry) {
			const space = spaces.value[area]
			if (space) space.messages = settle(space.messages, entry.message.name, message)
		} else if (root) addReply(area, root, message)
		else add(area, message)
	}

	function tick() {
		if ((!socket?.connected && watching()) || Date.now() - lastLoad >= POLL_MS) load()
	}

	function start() {
		load()
		socket?.on?.(EVENT, onEvent)
		socket?.on?.(REACTED, onReacted)
		timer = setInterval(tick, FAST_POLL_MS)
	}

	function stop() {
		socket?.off?.(EVENT, onEvent)
		socket?.off?.(REACTED, onReacted)
		clearInterval(timer)
	}

	return { spaces, thread, send, openThread, closeThread, reply, react, start, stop, reload: load }
}
