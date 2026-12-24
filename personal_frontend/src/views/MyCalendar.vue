<template>
	<CalendarView
		:date="day"
		:view="narrow ? 'day' : 'week'"
		:entries="page.entries"
		:reason="reason"
		:updated-at="page.updatedAt"
		:sogo-url="page.sogoUrl"
		:loading="loading"
		:connecting="connecting"
		:selected="selected"
		@update:date="goTo"
		@update:selected="select"
		@refresh="load({ refresh: true })"
		@connect="connect"
	/>
</template>

<script setup>
// My Calendar in the Personal Cockpit (#2479), read-only: my Mailcow appointments and my ERPNext
// Events of one week. The calendar itself is spa_shared/calendar; this page fetches and has the keys:
// ← and → for the week, T for today, R to refresh, Esc closes the details.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { useRouter } from "vue-router"
import { call } from "frappe-ui"
import CalendarView from "@spa/calendar/CalendarView.vue"
import { isIsoDate, shiftDays, weekOf } from "@spa/calendar/layout.js"
import { getFirstDayOfWeekIndex, todayIsoInUserTz } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { dialogOpen, insideOverlay, isPlainKey, isTypingTarget } from "@spa/utils/shortcuts.js"

const API = "phamos.api.shared_calendar"
// Below this width one day is shown instead of the week.
const NARROW = "(max-width: 799px)"
// A change made in SOGo shows on its own within five minutes: ask again a little earlier.
const REFRESH_AFTER_MS = 4.5 * 60 * 1000
const CHECK_EVERY_MS = 15 * 1000

const props = defineProps({ date: { type: String, default: "" } })
const router = useRouter()

const today = ref(todayIsoInUserTz())
const day = computed(() => (isIsoDate(props.date) ? props.date : today.value))
const week = computed(() => weekOf(day.value, getFirstDayOfWeekIndex()))

const EMPTY = { entries: [], updatedAt: "", sogoUrl: "" }
const page = ref(EMPTY)
const reason = ref("")
const loading = ref(false)
const connecting = ref(false)
const selected = ref("")

// Weeks already seen appear at once while they load again; gone when the page is left.
const seen = new Map()
let newest = 0
let loadedAt = 0

async function load({ refresh = false } = {}) {
	const [start, end] = [week.value[0], week.value[6]]
	const request = ++newest
	loading.value = true
	loadedAt = Date.now()
	try {
		const answer = await call(`${API}.get_my_calendar`, { start, end, refresh: refresh ? 1 : 0 })
		if (request !== newest) return // another week was opened meanwhile
		reason.value = answer.reason || ""
		// When Mailcow doesn't answer, its last copy stays on screen instead of vanishing.
		const keep = ["slow", "down"].includes(answer.reason) && seen.get(start)?.updatedAt
		if (!keep) {
			page.value = { entries: answer.entries, updatedAt: answer.updated_at || "", sogoUrl: answer.sogo_url || "" }
			seen.set(start, page.value)
		}
	} catch {
		if (request === newest) reason.value = "error"
	} finally {
		if (request === newest) loading.value = false
	}
}

let pause = null
watch(
	() => week.value[0],
	(start) => {
		page.value = seen.get(start) || { ...EMPTY, sogoUrl: page.value.sogoUrl }
		selected.value = ""
		loading.value = true
		newest++ // an answer for the week just left no longer counts
		// paging quickly through weeks asks only for the one it stops at
		clearTimeout(pause)
		pause = setTimeout(load, 150)
	}
)

function goTo(date) {
	today.value = todayIsoInUserTz()
	// replace: Back leaves the calendar instead of walking through every week looked at
	router.replace({ name: "MyCalendar", params: { date: date && date !== today.value ? date : "" } })
}

async function connect() {
	connecting.value = true
	try {
		await call(`${API}.connect_my_calendar`)
		await load({ refresh: true })
	} catch (e) {
		notify.error(__("Could not connect your calendar"), e?.messages?.[0] || "")
	} finally {
		connecting.value = false
	}
}

// --- details --------------------------------------------------------------------------------------

let opener = null
async function select(id) {
	if (id) opener = document.activeElement
	selected.value = id
	if (id) return
	await nextTick()
	opener?.focus?.({ preventScroll: true })
	opener = null
}

// --- keys, width, and staying up to date ----------------------------------------------------------

const narrow = ref(false)
let width = null
let ticker = null
const measure = () => (narrow.value = width.matches)

function onKeydown(event) {
	if (event.defaultPrevented || !isPlainKey(event) || event.shiftKey) return
	if (insideOverlay(event.target) || dialogOpen() || isTypingTarget(event.target)) return
	const step = narrow.value ? 1 : 7
	const actions = {
		ArrowLeft: () => goTo(shiftDays(day.value, -step)),
		ArrowRight: () => goTo(shiftDays(day.value, step)),
		t: () => goTo(""),
		r: () => load({ refresh: true }),
		Escape: () => selected.value && select(""),
	}
	const action = actions[event.key.length === 1 ? event.key.toLowerCase() : event.key]
	if (!action) return
	event.preventDefault()
	action()
}

function keepFresh() {
	if (document.visibilityState !== "visible") return
	today.value = todayIsoInUserTz()
	if (!loading.value && Date.now() - loadedAt >= REFRESH_AFTER_MS) load({ refresh: true })
}

onMounted(() => {
	width = window.matchMedia(NARROW)
	width.addEventListener("change", measure)
	measure()
	window.addEventListener("keydown", onKeydown)
	document.addEventListener("visibilitychange", keepFresh)
	ticker = setInterval(keepFresh, CHECK_EVERY_MS)
	load()
})
onBeforeUnmount(() => {
	width?.removeEventListener("change", measure)
	window.removeEventListener("keydown", onKeydown)
	document.removeEventListener("visibilitychange", keepFresh)
	clearInterval(ticker)
	clearTimeout(pause)
	newest++
})
</script>
