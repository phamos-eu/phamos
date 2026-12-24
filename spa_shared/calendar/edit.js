/**
 * Creating, changing and deleting my own appointments (#2483): what is on its way to Mailcow, and what
 * the calendar shows meanwhile. The page passes `call`-like functions in, so this has no Vue and no
 * requests of its own and can be unit-tested. Endpoints: phamos/api/shared_calendar.py.
 *
 * Values of the form: { title, allDay, start, end, location, description, private } with local Dates;
 * for whole days `end` is the last day itself. "Changes" are the same as the endpoints want them.
 */
import { addDays, fromIso, toIso } from "../configurator/weeks.js"
import { formatForApi, parseSystemDatetimeToUserDate as local } from "../utils/datetime.js"
import { __ } from "../utils/i18n.js"

const API = "phamos.api.shared_calendar"
export const DRAFT_ID = "draft"

// --- values and changes ---------------------------------------------------------------------------

/** When an entry takes place, as the grid wants it: local Dates, whole days until the midnight after. */
export function spanOf(entry) {
	if (!entry.all_day) return { allDay: false, start: local(entry.start), end: local(entry.end) }
	// a whole day is that date everywhere, whatever the time zone
	return { allDay: true, start: fromIso(entry.start_date), end: addDays(fromIso(entry.end_date), 1) }
}

/** What the form shows for an item of the grid ({ entry, start, end, allDay }). */
export function valuesOf(item) {
	const { entry } = item
	return {
		title: entry.title || "",
		allDay: item.allDay,
		start: item.start,
		end: item.allDay ? addDays(item.end, -1) : item.end,
		location: entry.location || "",
		description: entry.description || "",
		private: Boolean(entry.private),
	}
}

function timesForApi({ allDay, start, end }) {
	return allDay
		? { start: toIso(start), end: toIso(end), all_day: 1 }
		: { start: formatForApi(start), end: formatForApi(end), all_day: 0 }
}

/** From what a drag gives ({ start, end } as in the grid) to changes. */
export function timeChanges(item, { start, end }) {
	return timesForApi({ allDay: item.allDay, start, end: item.allDay ? addDays(end, -1) : end })
}

/** The changes from one set of form values to another; {} when they are the same. */
export function changesBetween(before, now) {
	const changes = {}
	if (now.title.trim() !== before.title.trim()) changes.title = now.title.trim()
	if (now.location.trim() !== before.location.trim()) changes.location = now.location.trim()
	if (now.description.trim() !== before.description.trim()) changes.description = now.description.trim()
	if (now.private !== before.private) changes.private = now.private ? 1 : 0
	const [a, b] = [timesForApi(before), timesForApi(now)]
	if (["start", "end", "all_day"].some((key) => a[key] !== b[key])) Object.assign(changes, b)
	return changes
}

/** Everything of a new appointment. */
export function valuesForApi(values) {
	return {
		title: values.title.trim(),
		location: values.location.trim(),
		description: values.description.trim(),
		private: values.private ? 1 : 0,
		...timesForApi(values),
	}
}

/** Why values can't be saved, "" when they can. Times as they were `before` are never a reason. */
export function problemOf({ title, allDay, start, end }, before = null) {
	if (!title.trim()) return __("Please enter a title.")
	const valid = [start, end].every((date) => date instanceof Date && !Number.isNaN(date.getTime()))
	if (!valid) return __("Please enter a date and a time.")
	if (before && before.allDay === allDay && +before.start === +start && +before.end === +end) return ""
	return end < start || (!allDay && end <= start) ? __("The end must be after the start.") : ""
}

/** An entry as it will be once the changes have arrived. Its id follows the start, like the server's. */
export function withChanges(entry, changes) {
	const next = { ...entry }
	for (const key of ["title", "location", "description"]) if (key in changes) next[key] = changes[key]
	if ("private" in changes) next.private = Boolean(changes.private)
	if ("start" in changes) {
		const allDay = Boolean(changes.all_day)
		next.all_day = allDay
		next.start = allDay ? `${changes.start} 00:00:00` : changes.start
		next.end = allDay ? `${toIso(addDays(fromIso(changes.end), 1))} 00:00:00` : changes.end
		next.start_date = allDay ? changes.start : null
		next.end_date = allDay ? changes.end : null
		next.id = `${next.uid}:${next.start}`
	}
	return next
}

/** In a calendar of several people, one meeting has the same uid for each of them; only mine can change. */
export const isMine = (entry) => entry.read_only !== "other"

/** What the server has, with everything that is on its way already in place. */
export function withPending(entries, pending) {
	if (!pending.length) return entries
	const rows = new Map(pending.map((row) => [row.uid, row]))
	const shown = entries.filter((entry) => !(isMine(entry) && rows.has(entry.uid)))
	for (const row of rows.values()) {
		if (row.kind === "delete" && row.status === "sending") continue
		shown.push({ ...row.entry, state: row.status })
	}
	return shown
}

/** A UUID that also works where the page has no secure context (crypto.randomUUID needs one). */
export function newKey() {
	const bytes = crypto.getRandomValues(new Uint8Array(16))
	bytes[6] = (bytes[6] & 0x0f) | 0x40
	bytes[8] = (bytes[8] & 0x3f) | 0x80
	const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("")
	return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-")
}

/** The times of a grid span in form values. */
const spanValues = ({ start, end, allDay = false }) => ({ allDay, start, end: allDay ? addDays(end, -1) : end })

/** A new appointment that isn't saved yet. `attendees`: [{ id, label }]. */
export function newDraft(span, attendees = []) {
	return {
		key: newKey(),
		values: { title: "", location: "", description: "", private: false, ...spanValues(span) },
		attendees: [...attendees],
	}
}

/** The same draft at another time, everything typed stays. */
export function draftAt(draft, span) {
	return { ...draft, values: { ...draft.values, ...spanValues(span) } }
}

/** Nothing typed yet, so nothing is lost with it. */
export function isEmptyDraft({ values }) {
	return !["title", "location", "description"].some((key) => values[key].trim())
}

/** The draft as an item of the grid. */
export function draftItem({ key, values, attendees }) {
	const { title, location, description, allDay, start, end } = values
	const entry = { id: DRAFT_ID, uid: key, title, location, description, private: values.private, attendees, read_only: null, state: "draft" }
	return { entry, allDay, start, end: allDay ? addDays(end, 1) : end }
}

/** The question before Mailcow writes to people, and before something is deleted. */
export function questionText(kind, people) {
	if (kind === "delete") {
		if (!people) return __("Delete this appointment?")
		return people === 1
			? __("Delete it and send a cancellation to 1 person?")
			: __("Delete it and send a cancellation to {0} people?", [people])
	}
	if (kind === "change") {
		return people === 1 ? __("Send update to 1 person?") : __("Send update to {0} people?", [people])
	}
	return people === 1 ? __("Send invitation to 1 person?") : __("Send invitation to {0} people?", [people])
}

// --- on its way -----------------------------------------------------------------------------------

/**
 * @param state reactive { draft: null | newDraft(), pending: [] }. A row of `pending` has `uid`,
 *   `kind` ("create", "change", "delete", "send"), `status` ("sending", "asking", "failed"), `entry`
 *   as it will be, `people` to ask about, and `error`. One row per appointment.
 * @param send (method, args) => answer; throws like frappe-ui's `call`
 * @param reload () => whether the entries could be read again
 * @param find (uid) => the entry as the server has it
 * @param show (entry) => bring it on screen with its details, for a question or a failure
 * @param follow (from id, entry) => it has another id or day now
 * @param keep (entry | null, uid) => put this in place of the server's entry until it can be read
 * @param changedElsewhere (entry) => tell it; the new version is loaded already
 * @param lost (entry) => tell that its last change could not be sent
 */
export function createEditor(state, { send, reload, find, show, follow, keep, changedElsewhere, lost }) {
	const rowOf = (uid) => state.pending.find((row) => row.uid === uid)
	const deleted = new Set() // a form that closes because its appointment is gone must not save it
	const drop = (row) => (state.pending = state.pending.filter((other) => other.uid !== row.uid))

	function add(row) {
		state.pending = [...state.pending, { status: "sending", people: 0, notify: 0, error: "", next: null, ...row }]
		return rowOf(row.uid) // the reactive one
	}

	/** More changes for a row that isn't being sent: a new appointment takes them as its own. */
	function merge(row, changes) {
		const into = row.kind === "create" ? "values" : "changes"
		row.args = { ...row.args, [into]: { ...row.args[into], ...changes } }
		row.notify = 0 // ask again
	}

	async function run(row) {
		row.status = "sending"
		row.error = ""
		let answer
		try {
			answer = await send(`${API}.${row.method}`, { ...row.args, notify: row.notify })
		} catch (error) {
			return failed(row, error)
		}
		if (answer.ask !== undefined) {
			takeNext(row)
			row.people = answer.ask
			row.status = "asking"
			return show(row.entry)
		}
		if (row.kind === "delete") deleted.add(row.uid)
		const read = await reload()
		// what is on screen now can't be changed before its version is known
		if (!read) keep(row.kind === "delete" ? null : { ...row.entry, etag: "", read_only: "unavailable" }, row.uid)
		const next = row.next
		drop(row)
		if (answer.error) show(find(row.uid) || row.entry)
		if (!next || deleted.has(row.uid)) return
		const entry = find(row.uid)
		if (entry && entry.read_only === null) return change(entry, next)
		lost(row.entry)
	}

	function takeNext(row) {
		if (row.next && ["create", "change"].includes(row.kind)) merge(row, row.next)
		row.next = null
	}

	async function failed(row, error) {
		if (error?.exc_type === "AppointmentChanged") {
			await reload()
			drop(row)
			return changedElsewhere(row.entry)
		}
		takeNext(row)
		row.error = error?.messages?.[0] || __("That did not work")
		row.status = "failed"
		show(row.entry)
	}

	function create(draft) {
		const values = valuesForApi(draft.values)
		const invited = draft.attendees.map(({ id, label }) => ({ email: id, name: label }))
		const entry = withChanges({ uid: draft.key, read_only: null, etag: "", attendees: invited }, values)
		const args = { key: draft.key, values, attendees: draft.attendees.map((person) => person.id) }
		state.draft = null
		const row = add({ uid: draft.key, kind: "create", method: "create_appointment", entry, draft, args })
		follow(DRAFT_ID, entry)
		return run(row)
	}

	function change(entry, changes) {
		if (!Object.keys(changes).length || deleted.has(entry.uid)) return
		let before = rowOf(entry.uid)
		if (before?.status === "asking" || (before?.kind === "delete" && before.status === "sending")) return
		if (before?.status === "failed" && !["create", "change"].includes(before.kind)) {
			entry = before.original
			drop(before)
			before = undefined
		}
		const changed = withChanges(before?.entry || entry, changes)
		if (before) {
			before.entry = changed
			follow(entry.id, changed)
			if (before.status === "failed") {
				merge(before, changes)
				return run(before)
			}
			// one after the other: the next change needs the version this one makes
			before.next = { ...before.next, ...changes }
			return
		}
		const { uid, start, etag } = entry
		const row = add({ uid, kind: "change", method: "change_appointment", entry: changed, original: entry, args: { uid, start, etag, changes } })
		follow(entry.id, changed)
		return run(row)
	}

	/** Always asks first: a deleted appointment doesn't come back. */
	function remove(entry) {
		const before = rowOf(entry.uid)
		if (before && before.status !== "failed") return
		if (before?.kind === "create") return discard(entry) // it never got anywhere
		const source = before?.original || entry
		if (before) drop(before)
		const { uid, start, etag } = source
		const people = etag ? (source.attendees || []).length : 0
		add({ uid, kind: "delete", method: "delete_appointment", status: "asking", people, entry: source, original: source, args: { uid, start, etag } })
		show(source)
	}

	/** After a failure: my Event to Mailcow once more, or the row that failed. */
	function retry(entry) {
		const row = rowOf(entry.uid)
		if (row) return row.status === "failed" ? run(row) : undefined
		return run(add({ uid: entry.uid, kind: "send", method: "send_again", entry, original: entry, args: { event: entry.event } }))
	}

	/** The answer to the question of `questionText`. */
	function agree(entry) {
		const row = rowOf(entry.uid)
		if (row?.status !== "asking") return
		row.notify = row.people
		return run(row)
	}

	/** Not sent: a new appointment goes back into the form, any other is as it was. */
	function discard(entry) {
		const row = rowOf(entry.uid)
		if (!row || row.status === "sending") return
		drop(row)
		if (row.kind !== "create") return follow(row.entry.id, row.original)
		if (row.status === "failed") return follow(row.entry.id, null)
		state.draft = { ...row.draft, values: valuesOf({ entry: row.entry, ...spanOf(row.entry) }) }
		follow(row.entry.id, { ...row.entry, id: DRAFT_ID })
	}

	return { create, change, remove, retry, agree, discard }
}
