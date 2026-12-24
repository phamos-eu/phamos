/**
 * My own appointments of the week around `day`, and creating and changing them (#2479, #2483). Used by
 * My Calendar in the Personal Cockpit and, with "Show mine", by the calendar card of the ophice.
 */
import { computed, nextTick, onScopeDispose, ref, watch } from "vue"
import { getFirstDayOfWeekIndex } from "../utils/datetime.js"
import { __ } from "../utils/i18n.js"
import { notify } from "../utils/notify.js"
import { DRAFT_ID } from "./edit.js"
import { weekOf } from "./layout.js"
import { useEditing } from "./useEditing.js"

const API = "phamos.api.shared_calendar"
const EMPTY = { entries: [], updatedAt: "", sogoUrl: "" }

/**
 * @param {object} options
 * @param {(method: string, args?: object) => Promise} options.call  frappe-ui's `call`
 * @param {import("vue").Ref<string>} options.day  a day on screen, "YYYY-MM-DD"
 * @param {import("vue").Ref<boolean>} options.single  one day is shown, not the week
 * @param {(day: string) => void} options.goTo  show another day, "" is today
 * @param {import("vue").Ref<boolean>} [options.active]  false: mine is not shown, nothing is read
 * @param {() => Array<{id, label}>} [options.attendees]  invited to each new appointment
 * @param {(answer: object) => void} [options.onAnswer]  each answer of get_my_calendar
 * @param {() => void} [options.beforeSelect]  the details of an entry are about to open
 */
export function useMyCalendar({ call, day, single, goTo, active = ref(true), attendees, onAnswer = () => {}, beforeSelect = () => {} }) {
	const week = computed(() => weekOf(day.value, getFirstDayOfWeekIndex()))
	const page = ref(EMPTY)
	const reason = ref("")
	const loading = ref(false)
	const connecting = ref(false)
	const selected = ref("")

	// Weeks already seen appear at once while they load again; gone when the page is left.
	const seen = new Map()
	let newest = 0
	let loadedAt = 0

	/** Returns whether the appointments on screen are the ones the server has now. */
	async function load({ refresh = false } = {}) {
		if (!active.value) return false
		const [start, end] = [week.value[0], week.value[6]]
		const request = ++newest
		loading.value = true
		loadedAt = Date.now()
		try {
			const answer = await call(`${API}.get_my_calendar`, { start, end, refresh: refresh ? 1 : 0 })
			if (request !== newest) return false // another week was opened meanwhile
			reason.value = answer.reason || ""
			onAnswer(answer)
			// When Mailcow doesn't answer, its last copy stays on screen instead of vanishing.
			const keep = ["slow", "down"].includes(answer.reason) && seen.get(start)?.updatedAt
			if (!keep) {
				page.value = { entries: answer.entries, updatedAt: answer.updated_at || "", sogoUrl: answer.sogo_url || "" }
				seen.set(start, page.value)
			}
			return !answer.reason
		} catch {
			if (request === newest) reason.value = "error"
			return false
		} finally {
			if (request === newest) loading.value = false
		}
	}

	let pause = null
	let keepOpen = false // the open appointment goes along to the other week
	watch(
		() => week.value[0],
		(start) => {
			page.value = seen.get(start) || { ...EMPTY, sogoUrl: page.value.sogoUrl }
			if (!keepOpen && selected.value !== DRAFT_ID) selected.value = ""
			keepOpen = false
			newest++ // an answer for the week just left no longer counts
			clearTimeout(pause)
			loading.value = active.value
			// paging quickly through weeks asks only for the one it stops at
			if (active.value) pause = setTimeout(load, 150)
		}
	)
	watch(active, (now) => (now ? load() : (loading.value = false)), { immediate: true })

	async function connect() {
		connecting.value = true
		try {
			await call(`${API}.connect_my_calendar`)
			await load({ refresh: true })
			return true
		} catch (e) {
			notify.error(__("Could not connect your calendar"), e?.messages?.[0] || "")
			return false
		} finally {
			connecting.value = false
		}
	}

	// --- details, creating and changing ---

	let opener = null
	async function select(id) {
		if (id) {
			opener = document.activeElement
			beforeSelect()
		}
		selected.value = id
		if (id) return
		await nextTick()
		opener?.focus?.({ preventScroll: true })
		opener = null
	}

	const editing = useEditing({
		entries: computed({
			get: () => page.value.entries,
			set: (entries) => {
				page.value = { ...page.value, entries }
				seen.set(week.value[0], page.value)
			},
		}),
		selected,
		select,
		days: computed(() => (single.value ? [day.value] : week.value)),
		goTo(date) {
			keepOpen = weekOf(date, getFirstDayOfWeekIndex())[0] !== week.value[0]
			goTo(date)
		},
		reload() {
			// the other weeks may have lost or got an appointment
			for (const start of seen.keys()) if (start !== week.value[0]) seen.delete(start)
			return load()
		},
		send: (method, args) => call(method, args),
		attendees,
	})
	const selectedEntry = () => editing.shown.value.find((entry) => entry.id === selected.value)

	function removeSelected() {
		const entry = selectedEntry()
		if (entry?.read_only === null) editing.remove(entry)
	}

	/** Returns whether there was something to close. */
	function closeSelected() {
		if (!selected.value) return false
		const entry = selectedEntry()
		if (selected.value === DRAFT_ID) editing.close({ id: DRAFT_ID })
		else if (entry) editing.close(entry)
		else select("")
		return true
	}

	onScopeDispose(() => {
		clearTimeout(pause)
		newest++
	})

	return {
		week,
		page,
		reason,
		loading,
		connecting,
		selected,
		select,
		editing,
		load,
		connect,
		removeSelected,
		closeSelected,
		/** ms since the last question */
		age: () => Date.now() - loadedAt,
	}
}
