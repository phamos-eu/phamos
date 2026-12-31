/**
 * The calendars of several people for one week (#2481), for the ophice and My Calendar.
 *
 * The server answers at once with what it has; the rest comes over realtime, one person at a time.
 * Without realtime the question is repeated a few times: that only looks into the server's cache, it
 * doesn't ask the mailboxes again. Nothing is fetched on its own after that.
 */
import { computed, onScopeDispose, reactive, ref, watch } from "vue"

const API = "phamos.api.people_calendars"
const EVENT = "people_calendars"
// Several clicks in a row (⌘-click on chips, paging through weeks) are one question.
const PAUSE_MS = 120
// The last time is after the server's own limit for a slow mailbox (read_many.TIMEOUT, 15 s).
const ASK_AGAIN_MS = [2500, 5000, 10000]
// Weeks and people looked at appear at once while they load again; older ones are not shown first.
const KEEP_MS = 30 * 60 * 1000

/**
 * @param {object} options
 * @param {(method: string, args: object) => Promise} options.call  frappe-ui's `call`
 * @param {object|null} options.socket  the page's realtime socket
 * @param {import("vue").Ref<string[]>} options.calendars  whose, by mailbox
 * @param {import("vue").Ref<string[]>} options.days  the week, "YYYY-MM-DD"
 */
export function usePeopleCalendars({ call, socket, calendars, days }) {
	const seen = reactive(new Map()) // "<first day> <calendar>" -> { row, at }
	const daysOff = ref([])
	const asking = ref("") // the calendar being asked for
	const failed = ref(false)
	const waiting = ref(false) // for the server's first answer
	const key = (calendar, start = days.value[0]) => `${start} ${calendar}`
	let newest = 0
	let timer = null

	const rows = computed(() =>
		calendars.value.map((calendar) => seen.get(key(calendar))?.row || { calendar, full_name: "", loading: !failed.value, entries: [] })
	)
	const loading = computed(() => waiting.value || rows.value.some((row) => row.loading))

	function put(row, start, at) {
		const known = seen.get(key(row.calendar, start))
		// realtime can be faster than the answer that says "loading"
		if (row.loading && known && known.at >= at && !known.row.loading) return
		seen.set(key(row.calendar, start), { row, at: Date.now() })
	}

	async function load({ refresh = false, again = 0 } = {}) {
		clearTimeout(timer)
		const request = ++newest
		if (!calendars.value.length) return
		const [start, end] = [days.value[0], days.value[days.value.length - 1]]
		const at = Date.now()
		waiting.value = true
		try {
			const answer = await call(`${API}.get_calendars`, {
				calendars: JSON.stringify(calendars.value),
				start,
				end,
				refresh: refresh ? 1 : 0,
			})
			for (const row of answer.people) put(row, start, at)
			if (request !== newest) return
			failed.value = false
			daysOff.value = answer.days_off
			waitForTheRest(again)
		} catch {
			if (request === newest) failed.value = true
		} finally {
			if (request === newest) waiting.value = false
		}
	}

	function waitForTheRest(again) {
		if (!rows.value.some((row) => row.loading)) return
		if (again === ASK_AGAIN_MS.length) return giveUp()
		timer = setTimeout(() => {
			if (rows.value.some((row) => row.loading)) load({ again: again + 1 })
		}, ASK_AGAIN_MS[again])
	}

	function giveUp() {
		for (const row of rows.value.filter((row) => row.loading)) {
			put({ ...row, loading: false, reason: row.available ? null : "slow" }, days.value[0], Date.now())
		}
	}

	const onRow = ({ start, person } = {}) => person && put(person, start, Date.now())
	socket?.on?.(EVENT, onRow)

	watch(
		() => `${days.value[0]} ${calendars.value.join(" ")}`,
		() => {
			for (const [name, { at }] of seen) if (Date.now() - at > KEEP_MS) seen.delete(name)
			newest++ // an answer to the question before no longer decides about "loading"
			clearTimeout(timer)
			waiting.value = Boolean(calendars.value.length)
			timer = setTimeout(load, PAUSE_MS)
		}
	)
	load()

	/** Somebody has my request, asked here or elsewhere on the page. */
	function markAsked(calendar) {
		for (const copy of seen.values()) if (copy.row.calendar === calendar) copy.row = { ...copy.row, requested: true }
	}

	/** Ask for (more) access. False: I decide about this one myself and see it now. Throws the server's error. */
	async function ask(calendar) {
		asking.value = calendar
		try {
			const answer = await call("phamos.api.calendar_access.ask", { calendar })
			if (answer.requested) markAsked(calendar)
			else await load()
			return Boolean(answer.requested)
		} finally {
			asking.value = ""
		}
	}

	onScopeDispose(() => {
		newest++
		clearTimeout(timer)
		socket?.off?.(EVENT, onRow)
	})

	return { rows, daysOff, loading, failed, asking, ask, markAsked, reload: () => load(), refresh: () => load({ refresh: true }) }
}
