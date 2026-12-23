// Shared by the channel chats of Ophice and the cockpits (ChannelChat.vue).
import { __ } from "@spa/utils/i18n.js"

// Every person's own ring colour in Ophice (#2053), the same on every screen. Blues are left
// out: blue is my own ring.
export function ringHue(user = "") {
	let hash = 0
	for (const char of user) hash = (hash * 31 + char.charCodeAt(0)) >>> 0
	const hue = hash % 300
	return hue >= 190 ? hue + 60 : hue
}

/** Raven stores the server's local time ("2026-12-19 09:12:03.123"), read here as the browser's. */
export function messageTime(message) {
	return new Date((message.creation || "").replace(" ", "T")).getTime()
}

/** One line for a person's status, as the Ophice people list says it (PersonChip). */
export function statusLine(person) {
	const status = person.status
	if (status?.kind === "away") {
		const back = status.until ? new Date(status.until).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : ""
		return [__("Away"), back && __("back {0}", [back]), status.note].filter(Boolean).join(" · ")
	}
	if (status?.kind === "brb") return [__("Be right back"), status.note].filter(Boolean).join(" · ")
	return person.online ? __("Online") : __("Offline")
}

/**
 * The server's latest messages plus those known here that came after them (live, or on their way).
 * Older ones the server left out are just past its few, and would land at the bottom: they go.
 */
export function mergeNewer(messages, known) {
	const names = new Set(messages.map((m) => m.name))
	const last = messages.length ? messageTime(messages[messages.length - 1]) : -Infinity
	return [...messages, ...known.filter((m) => !names.has(m.name) && (m.pending || messageTime(m) > last))]
}
