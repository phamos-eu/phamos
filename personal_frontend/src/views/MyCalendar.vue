<template>
	<CalendarView
		ref="calendar"
		:date="day"
		:view="narrow ? 'day' : 'week'"
		:editing="editing"
		:reason="reason"
		:updated-at="page.updatedAt"
		:sogo-url="page.sogoUrl"
		:loading="loading"
		:connecting="connecting"
		:selected="selected"
		@update:date="goTo"
		@update:selected="select"
		@refresh="refresh"
		@connect="connect"
	>
		<template v-if="sharing" #actions>
			<Button
				:variant="sharingOpen ? 'subtle' : 'ghost'"
				:aria-pressed="sharingOpen"
				:title="__('Sharing (S)')"
				@click="toggleSharing(!sharingOpen)"
			>
				<template #prefix><FeatherIcon name="users" class="h-4 w-4" /></template>
				{{ __("Sharing") }}
				<template v-if="sharing.requests" #suffix>
					<span
						class="min-w-4 rounded-full bg-surface-gray-7 px-1 text-center text-xs font-medium leading-4 text-ink-white"
						:title="__('Open requests')"
						>{{ sharing.requests }}</span
					>
				</template>
			</Button>
		</template>
		<template v-if="sharingOpen" #panel="{ stacked }">
			<SharingPanel
				class="flex-none"
				:class="stacked ? 'h-[55%] w-full border-t' : 'w-96 border-l'"
				:access="access"
				:failed="accessFailed"
				:busy="acting"
				:stacked="stacked"
				@close="toggleSharing(false)"
				@decide="decide"
				@withdraw="withdraw"
				@busy-times="shareBusyTimes"
				@ask="ask"
			/>
		</template>
	</CalendarView>
</template>

<script setup>
// My Calendar in the Personal Cockpit (#2479): my Mailcow appointments and my ERPNext Events of one
// week. The calendar itself is spa_shared/calendar; this page fetches and has the keys: ← and → for
// the week, T for today, R to refresh, S for sharing, N for a new appointment, Del deletes the open
// one (#2483), Esc closes the details.
// "?sharing=1" opens the Sharing panel (#2480); ToDos and notifications about requests link there.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button, call, FeatherIcon } from "frappe-ui"
import CalendarView from "@spa/calendar/CalendarView.vue"
import SharingPanel from "@spa/calendar/SharingPanel.vue"
import { DRAFT_ID } from "@spa/calendar/edit.js"
import { isIsoDate, shiftDays, weekOf } from "@spa/calendar/layout.js"
import { asRequested, withShare, withoutRequest } from "@spa/calendar/sharing.js"
import { useEditing } from "@spa/calendar/useEditing.js"
import { getFirstDayOfWeekIndex, todayIsoInUserTz } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { dialogOpen, insideOverlay, isPlainKey, isTypingTarget } from "@spa/utils/shortcuts.js"

const API = "phamos.api.shared_calendar"
const ACCESS_API = "phamos.api.calendar_access"
// Below this width one day is shown instead of the week.
const NARROW = "(max-width: 799px)"
// A change made in SOGo shows on its own within five minutes: ask again a little earlier.
const REFRESH_AFTER_MS = 4.5 * 60 * 1000
const CHECK_EVERY_MS = 15 * 1000

const props = defineProps({ date: { type: String, default: "" } })
const route = useRoute()
const router = useRouter()

const narrow = ref(false)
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

/** Returns whether the appointments on screen are the ones the server has now. */
async function load({ refresh = false } = {}) {
	const [start, end] = [week.value[0], week.value[6]]
	const request = ++newest
	loading.value = true
	loadedAt = Date.now()
	try {
		const answer = await call(`${API}.get_my_calendar`, { start, end, refresh: refresh ? 1 : 0 })
		if (request !== newest) return false // another week was opened meanwhile
		reason.value = answer.reason || ""
		sharing.value = answer.sharing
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
	router.replace({ name: "MyCalendar", params: { date: date && date !== today.value ? date : "" }, query: route.query })
}

async function connect() {
	connecting.value = true
	try {
		await call(`${API}.connect_my_calendar`)
		await load({ refresh: true })
		// the moment to decide who may see it
		if (sharingOpen.value) loadAccess()
		else if (sharing.value) toggleSharing(true)
	} catch (e) {
		notify.error(__("Could not connect your calendar"), e?.messages?.[0] || "")
	} finally {
		connecting.value = false
	}
}

// --- details --------------------------------------------------------------------------------------

let opener = null
async function select(id) {
	if (id) {
		opener = document.activeElement
		// one panel at a time
		if (sharingOpen.value) toggleSharing(false)
	}
	selected.value = id
	if (id) return
	await nextTick()
	opener?.focus?.({ preventScroll: true })
	opener = null
}

// --- creating and changing (#2483) ----------------------------------------------------------------

const calendar = ref(null)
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
	days: computed(() => (narrow.value ? [day.value] : week.value)),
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
})

function removeSelected() {
	const entry = editing.shown.value.find((other) => other.id === selected.value)
	if (entry?.read_only === null) editing.remove(entry)
}

function closeSelected() {
	const entry = editing.shown.value.find((other) => other.id === selected.value)
	if (selected.value === DRAFT_ID) editing.close({ id: DRAFT_ID })
	else if (entry) editing.close(entry)
	else select("")
}

// --- sharing (#2480) ------------------------------------------------------------------------------

// null while the site doesn't show colleagues' calendars, else { requests: how many wait for me }
const sharing = ref(null)
const sharingOpen = computed(() => Boolean(sharing.value) && route.query.sharing === "1")
const access = ref(null)
const accessFailed = ref(false)
const acting = ref("")
let changes = 0 // counts them, so a list asked for before a change doesn't undo it on screen

function toggleSharing(open) {
	if (open) selected.value = ""
	router.replace({ name: "MyCalendar", params: route.params, query: open ? { sharing: 1 } : {} })
}

async function loadAccess({ refresh = false } = {}) {
	accessFailed.value = false
	const before = changes
	try {
		const answer = await call(`${ACCESS_API}.my_access`, { refresh: refresh ? 1 : 0 })
		if (before !== changes) return
		access.value = answer
		sharing.value = { requests: access.value.requests.length }
	} catch {
		accessFailed.value = !access.value
	}
}
watch(sharingOpen, (open) => open && loadAccess())

/** One change at a time: `method` of the API, then `apply` its answer to what is on screen. */
async function change(name, method, args, apply) {
	acting.value = name
	changes++
	try {
		apply(await call(`${ACCESS_API}.${method}`, args))
		return true
	} catch (e) {
		notify.error(__("That did not work"), e?.messages?.[0] || "")
		return false
	} finally {
		changes++ // also at the end: a list may have been asked for in between
		acting.value = ""
	}
}

function decide(request, decision) {
	return change(`${decision}:${request.name}`, "decide", { request: request.name, decision }, ({ share }) => {
		const rest = withoutRequest(access.value, request.name)
		access.value = share ? withShare(rest, request.person, share) : rest
		sharing.value = { requests: rest.requests.length }
	})
}

function withdraw({ person }) {
	return change(`withdraw:${person}`, "withdraw", { person }, ({ share }) => {
		access.value = withShare(access.value, person, share)
	})
}

function shareBusyTimes(on) {
	return change("busy-times", "share_busy_times", { on: on ? 1 : 0 }, (answer) => {
		access.value = { ...access.value, ...answer }
	})
}

async function ask({ calendar }, { reason: why, showMine }, done) {
	const args = { calendar, reason: why, show_mine: showMine ? 1 : 0 }
	const asked = await change(`ask:${calendar}`, "ask", args, ({ share }) => {
		const rest = asRequested(access.value, calendar)
		access.value = share ? withShare(rest, calendar, share) : rest
	})
	if (asked) done()
}

function refresh() {
	load({ refresh: true })
	if (sharingOpen.value && !acting.value) loadAccess({ refresh: true })
}

// --- keys, width, and staying up to date ----------------------------------------------------------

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
		r: refresh,
		s: () => sharing.value && toggleSharing(!sharingOpen.value),
		n: () => calendar.value.begin(),
		Delete: removeSelected,
		Backspace: removeSelected,
		Escape: () => (selected.value ? closeSelected() : sharingOpen.value && toggleSharing(false)),
	}
	const action = actions[event.key.length === 1 ? event.key.toLowerCase() : event.key]
	if (!action) return
	event.preventDefault()
	action()
}

function keepFresh() {
	if (document.visibilityState !== "visible") return
	today.value = todayIsoInUserTz()
	if (!loading.value && Date.now() - loadedAt >= REFRESH_AFTER_MS) refresh()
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
