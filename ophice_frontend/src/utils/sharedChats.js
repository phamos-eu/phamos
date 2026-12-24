// The two sections of the shared-chats list (#2468), from get_shared_chats' answer.

/** Chats shown per section before "Older chats" (PM, 2026-12-23); unread ones always show. */
export const NEWEST_SHOWN = 4

/**
 * What the list shows while the older chats are folded: each section's newest rows, and how many
 * chats wait behind "Older chats". The server sorts unread first, then the newest message.
 */
export function newestOnly(sections) {
	const shown = sections.map((section) => {
		const unread = section.rows.filter((row) => row.unread).length
		return { ...section, rows: section.rows.slice(0, Math.max(NEWEST_SHOWN, unread)) }
	})
	return { sections: shown, older: shown.reduce((sum, s) => sum + Math.max(0, s.total - s.rows.length), 0) }
}

/** [{ key, title, rows, total }]: "Only us" first, then "Also with others"; [] before an answer. */
export function sharedSections(data, titles) {
	if (!data) return []
	return [
		{ key: "only_us", title: titles.onlyUs, rows: data.only_us || [], total: data.total_only_us || 0 },
		{ key: "with_others", title: titles.withOthers, rows: data.with_others || [], total: data.total_with_others || 0 },
	]
}
