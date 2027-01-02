// The texts of reports that didn't go out yet (being sent, or failed), so a reload loses no words.
// Several can wait (#2617), each under its own id. Their screenshots are not kept here.

import { DRAFT_KEY, storage_get, storage_set } from "./util";

export function new_id() {
	return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

// Only this user's: someone else may log in in the same tab. An entry from before there were
// several is a single draft without an id.
export function parse_drafts(stored, user) {
	let value = null;
	try {
		value = JSON.parse(stored || "null");
	} catch (e) {
		return [];
	}
	const drafts = Array.isArray(value) ? value : value ? [{ id: "old", ...value }] : [];
	return drafts.filter((draft) => draft && draft.user === user);
}

export function read_drafts(user) {
	return parse_drafts(storage_get(DRAFT_KEY, "session"), user);
}

export function keep_draft(draft, user) {
	write([...read_drafts(user).filter(({ id }) => id !== draft.id), { ...draft, user }]);
}

export function drop_draft(id, user) {
	write(read_drafts(user).filter((draft) => draft.id !== id));
}

function write(drafts) {
	storage_set(DRAFT_KEY, drafts.length ? JSON.stringify(drafts) : null, "session");
}
