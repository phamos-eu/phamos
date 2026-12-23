// The two sections of the shared-chats list (#2468), from get_shared_chats' answer.

/** [{ key, title, rows, total }]: "Only us" first, then "Also with others"; [] before an answer. */
export function sharedSections(data, titles) {
	if (!data) return []
	return [
		{ key: "only_us", title: titles.onlyUs, rows: data.only_us || [], total: data.total_only_us || 0 },
		{ key: "with_others", title: titles.withOthers, rows: data.with_others || [], total: data.total_with_others || 0 },
	]
}
