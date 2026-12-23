// Messages on their way (speed, PM 2026-12-22): a chat shows what one writes at once, as a pending
// bubble, and swaps it for the server's row when that comes. Shared by the cockpit chats and the
// chats on the Ophice map.

let pendingId = 0
const pad = (n) => String(n).padStart(2, "0")

/** A bubble for a message the server does not know yet, shaped like the server's rows. */
export function pendingMessage(me, text) {
	const now = new Date()
	const day = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
	const time = `${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}`
	return {
		name: `pending-${++pendingId}`,
		owner: me.user,
		full_name: me.full_name || me.user,
		text,
		creation: `${day} ${time}`,
		replies: 0,
		pending: true,
	}
}

/**
 * The list once a pending bubble is answered: the server's row in its place, or nothing if it
 * failed (`message` null). A row that is already there (it came live first) is not shown twice.
 */
export function settle(list, pendingName, message) {
	if (!message || list.some((m) => m.name === message.name)) return list.filter((m) => m.name !== pendingName)
	if (!list.some((m) => m.name === pendingName)) return [...list, message]
	return list.map((m) => (m.name === pendingName ? message : m))
}

/**
 * Sends one message after the other, so they arrive in the order written, however fast one types.
 *
 * @param {() => {user: string, full_name?: string}} me
 * @param {() => void} [onIdle] nothing is on its way any more
 */
export function createOutbox(me, onIdle) {
	const entries = []
	let queue = Promise.resolve()
	let stamp = 0

	return {
		/** Goes up with every message written: what was asked of the server before is out of date. */
		get stamp() {
			return stamp
		},
		get busy() {
			return entries.length > 0
		},
		/** A new message for `where` (a chat or a thread); its bubble is `entry.message`. */
		hold(where, text) {
			stamp++
			const entry = { where, message: pendingMessage(me(), text), arrived: "" }
			entries.push(entry)
			return entry
		},
		/** Send it when the ones before it are through (a failed one does not stop the next). */
		deliver(entry, request) {
			const sent = queue.then(request)
			queue = sent.catch(() => {})
			return sent.finally(() => {
				entries.splice(entries.indexOf(entry), 1)
				// After the caller has shown the answer.
				if (!entries.length) setTimeout(() => !entries.length && onIdle?.())
			})
		},
		/** The bubble a live message of mine belongs to (it can come before the answer), or null. */
		arrive(where, message) {
			if (message.owner !== me().user) return null
			const text = (message.text || "").trim()
			const entry = entries.find((e) => !e.arrived && e.where === where && e.message.text === text)
			if (entry) entry.arrived = message.name
			return entry || null
		},
	}
}
