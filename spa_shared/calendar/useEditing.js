/**
 * What a page needs to let people create and change their own appointments in <CalendarView> (#2483).
 * It holds the new appointment being typed and what is on its way to Mailcow, and decides what the
 * panel beside the week shows. The rules themselves are in edit.js.
 */
import { computed, reactive, watch } from "vue"
import { getFirstDayOfWeekIndex, parseSystemDatetimeToUserDate as local } from "../utils/datetime.js"
import { __ } from "../utils/i18n.js"
import { notify } from "../utils/notify.js"
import { isTypingTarget } from "../utils/shortcuts.js"
import { toIso } from "../configurator/weeks.js"
import { createEditor, DRAFT_ID, draftAt, isEmptyDraft, isMine, newDraft, timeChanges, withPending } from "./edit.js"
import { weekOf } from "./layout.js"
import { entryTitle } from "./text.js"

// A second Enter after "Save" must not answer a question that has just appeared.
const TOO_FAST_MS = 500

/**
 * @param entries ref with the entries as the server returned them; it is written to when a change
 *   went through but the calendar could not be read again
 * @param selected ref with the id of the entry whose details are open; read only
 * @param select (id) => open the details of an entry, "" closes them
 * @param days ref with the days on screen
 * @param goTo (day) => show another day; must keep `selected`
 * @param reload () => Promise of whether the entries were read again
 * @param send (method, args) => answer, for example frappe-ui's `call`
 * @param attendees () => [{ id: user, label }], invited to each new appointment until removed (#2481)
 * @returns the `editing` prop of <CalendarView>
 */
export function useEditing({ entries, selected, select, days, goTo, reload, send, attendees = () => [] }) {
	const state = reactive({ draft: null, pending: [] })
	let openedToAsk = "" // the panel opened by itself for a question and closes with the answer
	let askedAt = 0

	const editor = createEditor(state, {
		send,
		reload,
		find: (uid) => entries.value.find((entry) => entry.uid === uid && isMine(entry)),
		show,
		follow,
		keep(entry, uid) {
			const rest = entries.value.filter((other) => other.uid !== uid || !isMine(other))
			entries.value = entry ? [...rest, entry] : rest
		},
		changedElsewhere: () => notify.error(__("This appointment was changed elsewhere"), __("You see the new version now.")),
		lost: (entry) => notify.error(__("The last change was not saved"), entryTitle(entry)),
	})

	function bringIntoView(entry) {
		const day = entry.all_day ? entry.start_date : toIso(local(entry.start))
		// by the week, because one with a single day on screen still has the others loaded
		const week = weekOf(days.value[0], getFirstDayOfWeekIndex())
		if (!(days.value.length > 1 ? days.value : week).includes(day)) goTo(day)
	}

	function show(entry) {
		const row = rowOf(entry)
		const asking = row?.status === "asking"
		// deleting asks right away, everything else after a moment
		if (asking && row.kind !== "delete") askedAt = Date.now()
		// never pull the panel away from someone who types; the entry itself carries a mark too
		const elsewhere = selected.value && selected.value !== entry.id
		if (elsewhere && isTypingTarget(document.activeElement)) {
			return notify.error(asking ? __("Waiting for your answer") : __("Not saved"), entryTitle(entry))
		}
		if (!selected.value) openedToAsk = entry.uid
		bringIntoView(entry)
		if (selected.value !== entry.id) select(entry.id)
	}

	function follow(from, entry) {
		const open = selected.value === from
		if (!entry) return open && select("")
		if (entry.id !== DRAFT_ID) bringIntoView(entry)
		if (open && entry.id !== from) select(entry.id)
	}

	const rowOf = (entry) => state.pending.find((row) => row.uid === entry.uid) || null

	function closeAfter(entry) {
		if (openedToAsk === entry.uid) select("")
	}

	// An untouched new appointment is gone when something else is opened, a started one waits in the grid.
	watch(selected, (now, before) => {
		if (!now || now === DRAFT_ID) openedToAsk = ""
		if (before === DRAFT_ID && now !== DRAFT_ID && state.draft && isEmptyDraft(state.draft)) state.draft = null
	})

	return {
		state,
		shown: computed(() => withPending(entries.value, state.pending)),
		rowOf,
		/** a new appointment at { start, end, allDay }, or the one being typed moved there */
		begin(span) {
			state.draft = state.draft ? draftAt(state.draft, span) : newDraft(span, attendees())
			if (selected.value !== DRAFT_ID) select(DRAFT_ID)
		},
		type(values) {
			if (state.draft) state.draft = { ...state.draft, values }
		},
		uninvite(id) {
			state.draft = { ...state.draft, attendees: state.draft.attendees.filter((person) => person.id !== id) }
		},
		/** `values` of the new appointment. The panel closes, or waits for the question. */
		create(values) {
			const draft = { ...state.draft, values }
			editor.create(draft)
			if (draft.attendees.length) openedToAsk = draft.key
			else select("")
		},
		/** `done`: with Enter or "Save", so the panel closes too */
		change(entry, changes, done = false) {
			editor.change(entry, changes)
			if (!done) return
			if (entry.attendees?.length && Object.keys(changes).length) openedToAsk = entry.uid
			else select("")
		},
		move(item, span) {
			editor.change(item.entry, timeChanges(item, span))
		},
		remove: editor.remove,
		retry: editor.retry,
		agree(entry) {
			if (Date.now() - askedAt < TOO_FAST_MS) return
			const deleting = rowOf(entry)?.kind === "delete"
			editor.agree(entry)
			if (deleting) select("")
			else closeAfter(entry)
		},
		discard(entry) {
			editor.discard(entry)
			// a new appointment is back in the form
			if (state.draft?.key !== entry.uid) closeAfter(entry)
		},
		/** Esc or the X: a new appointment is given up, a question is answered with no. */
		close(entry) {
			if (entry.id === DRAFT_ID) state.draft = null
			else if (rowOf(entry)?.status === "asking") return this.discard(entry)
			select("")
		},
	}
}
