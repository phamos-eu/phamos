// What the shared chat can do besides writing (#2476): mentions, reactions, quoting replies and the
// emoji menu. Pure helpers, so ChannelChat stays about layout; tested in chatExtras.test.js.

/** One click on a message gives one of these (system emoji, as everywhere in phamos). */
export const QUICK_REACTIONS = ["👍", "❤️", "😂", "🎉", "👀", "✅"]

/** The emoji menu in the input: a few rows each, no search (fewer clicks, one layer). */
export const EMOJI_GROUPS = [
	{ label: "Smileys", emoji: ["😀", "😄", "😁", "😅", "😂", "🙂", "😉", "😊", "😍", "🤩", "😎", "🤔", "😐", "🙄", "😴", "😬", "😢", "😭", "😡", "🤯", "🥳", "😇", "🤗", "🤝"] },
	{ label: "Gestures", emoji: ["👍", "👎", "👌", "✌️", "🤞", "👏", "🙌", "🙏", "💪", "👋", "👉", "☝️"] },
	{ label: "Things", emoji: ["❤️", "🔥", "⭐", "✨", "🎉", "🎯", "🚀", "💡", "📌", "📅", "☕", "🍕", "✅", "❌", "⚠️", "❓", "👀", "💯", "⏰", "🐛"] },
]

/**
 * The mention being typed at the cursor: "@" at the start or after a space, then letters without a
 * line break. { start, query } (start: where the "@" is), or null.
 */
export function mentionAt(text, caret) {
	const before = (text || "").slice(0, caret)
	const match = /(^|\s)@([^\s@]*(?: [^\s@]+)?)$/u.exec(before)
	if (!match) return null
	return { start: before.length - match[2].length - 1, query: match[2] }
}

/** The people whose name or user starts a word with the query; me never; at most `limit`. */
export function mentionChoices(people, query, me, limit = 6) {
	const q = (query || "").toLowerCase()
	return (people || [])
		.filter((p) => p.user !== me)
		.filter((p) => {
			if (!q) return true
			const name = (p.full_name || p.user).toLowerCase()
			return name.startsWith(q) || name.split(/\s+/).some((word) => word.startsWith(q)) || p.user.toLowerCase().startsWith(q)
		})
		.slice(0, limit)
}

/** The text once a person is picked: "@Full Name " in place of what was typed after the "@". */
export function insertMention(text, mention, caret, person) {
	const label = `@${person.full_name || person.user} `
	const next = text.slice(0, mention.start) + label + text.slice(caret)
	return { text: next, caret: mention.start + label.length }
}

/** The users picked whose "@Full Name" is still in the text when it is sent. */
export function mentionsIn(text, picked) {
	return [...picked.values()].filter((p) => text.includes(`@${p.full_name || p.user}`)).map((p) => p.user)
}

/** The text with `emoji` put in at the cursor; and where the cursor goes. */
export function insertAt(text, caret, emoji) {
	const at = Number.isFinite(caret) ? caret : text.length
	return { text: text.slice(0, at) + emoji + text.slice(at), caret: at + emoji.length }
}

/** A message's reactions once I give or take back `emoji` (as the server will have them). */
export function toggledReactions(reactions, emoji, me) {
	const list = (reactions || []).map((r) => ({ ...r, users: [...(r.users || [])] }))
	const found = list.find((r) => r.emoji === emoji)
	if (!found) return [...list, { emoji, count: 1, users: [me] }]
	found.users = found.users.includes(me) ? found.users.filter((u) => u !== me) : [...found.users, me]
	found.count = found.users.length
	return list.filter((r) => r.count > 0)
}

/** The server's arguments for ChannelChat's `extra` (a quote and the people tagged), or none. */
export function extraArgs(extra) {
	const args = {}
	if (extra?.reply_to) args.reply_to = extra.reply_to
	if (extra?.mentions?.length) args.mentions = JSON.stringify(extra.mentions)
	return args
}

/** The quote a bubble shows while it is on its way, from ChannelChat's `extra.quote`. */
export function pendingQuote(extra) {
	return extra?.quote ? { ...extra.quote, text: (extra.quote.text || "").slice(0, 140) } : null
}

/** `messages` with `fn` applied to the reactions of the message called `name`. */
export function withReactions(messages, name, fn) {
	return (messages || []).map((m) => (m.name === name ? { ...m, reactions: fn(m.reactions) } : m))
}
