<template>
	<CalendarView
		ref="calendar"
		:date="day"
		:view="view"
		:editing="editing"
		:entries="entries"
		:people="shown"
		:days-off="others.daysOff.value"
		:asking="others.asking.value"
		removable
		:reason="reason"
		:updated-at="oldestUpdate([page.updatedAt, ...others.rows.value.map((row) => row.updated_at)])"
		:sogo-url="page.sogoUrl"
		:loading="loading || others.loading.value"
		:connecting="connecting"
		:selected="selected"
		@update:date="goTo"
		@update:selected="select"
		@refresh="refresh"
		@connect="connect"
		@ask="askFor"
		@remove="(person) => (chosen = chosen.filter((id) => id !== person.id))"
	>
		<template v-if="sharing" #people>
			<AddPeople ref="adder" :chosen="chosen" :fetch="() => call(`${PEOPLE_API}.get_colleagues`)" @add="(id) => (chosen = [...chosen, id])" />
		</template>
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
// week, with those of the colleagues I add beside them (#2481). The calendar itself is
// spa_shared/calendar; this page has the address, the Sharing panel and the keys: those of keys.js,
// S for sharing and P to add people.
// "?sharing=1" opens the Sharing panel (#2480); ToDos and notifications about requests link there.
import { computed, getCurrentInstance, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { Button, call, FeatherIcon } from "frappe-ui"
import AddPeople from "@spa/calendar/AddPeople.vue"
import CalendarView from "@spa/calendar/CalendarView.vue"
import SharingPanel from "@spa/calendar/SharingPanel.vue"
import { onCalendarKey } from "@spa/calendar/keys.js"
import { isIsoDate } from "@spa/calendar/layout.js"
import { oldestUpdate, parsePeople, shownPeople, viewFor } from "@spa/calendar/people.js"
import { asRequested, withShare, withoutRequest } from "@spa/calendar/sharing.js"
import { useMyCalendar } from "@spa/calendar/useMyCalendar.js"
import { usePeopleCalendars } from "@spa/calendar/usePeopleCalendars.js"
import { session } from "@spa/session.js"
import { todayIsoInUserTz } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { dialogOpen, insideOverlay } from "@spa/utils/shortcuts.js"

const PEOPLE_API = "phamos.api.people_calendars"
const ACCESS_API = "phamos.api.calendar_access"
// Below this width one day is shown instead of the week.
const NARROW = "(max-width: 799px)"
// A change made in SOGo shows on its own within five minutes: ask again a little earlier.
const REFRESH_AFTER_MS = 4.5 * 60 * 1000
const CHECK_EVERY_MS = 15 * 1000
// SOGo may make a change it did not answer a little later; the server has settled it by then
// (SETTLE_AFTER in calendar_access.py).
const SECOND_LOOK_MS = 15 * 1000

const props = defineProps({ date: { type: String, default: "" } })
const route = useRoute()
const router = useRouter()

const narrow = ref(false)
const today = ref(todayIsoInUserTz())
// { requests: how many wait for me }, null when the site doesn't show colleagues' calendars, and
// undefined until the server has said so
const sharing = ref()
const day = computed(() => (isIsoDate(props.date) ? props.date : today.value))

const { page, week, reason, loading, connecting, selected, select, editing, load, age, ...mine } = useMyCalendar({
	call,
	day,
	single: computed(() => view.value !== "week"),
	goTo,
	attendees: () => shown.value.filter((person) => person.row?.colleague).map(({ id, label }) => ({ id, label })),
	onAnswer: (answer) => (sharing.value = answer.sharing),
	// one panel at a time
	beforeSelect: () => sharingOpen.value && toggleSharing(false),
})

function goTo(date) {
	today.value = todayIsoInUserTz()
	// replace: Back leaves the calendar instead of walking through every week looked at
	router.replace({ name: "MyCalendar", params: { date: date && date !== today.value ? date : "" }, query: route.query })
}

async function connect() {
	if (!(await mine.connect())) return
	others.refresh()
	// the moment to decide who may see it
	if (sharingOpen.value) loadAccess()
	else if (sharing.value) toggleSharing(true)
}

// --- colleagues beside me (#2481) -----------------------------------------------------------------

// Kept in this browser, for each user of it.
const CHOSEN_KEY = `phamos_calendar_people:${session.user}`
const chosen = ref(readChosen())
function readChosen() {
	try {
		return parsePeople(localStorage.getItem(CHOSEN_KEY))
	} catch {
		return []
	}
}
watch(chosen, (people) => {
	try {
		localStorage.setItem(CHOSEN_KEY, JSON.stringify(people))
	} catch {
		// private window: only until the page is left
	}
})

const adder = ref(null)
const others = usePeopleCalendars({
	call,
	socket: getCurrentInstance()?.appContext.config.globalProperties.$socket,
	// not after my own have loaded: Mailcow may be slow
	calendars: computed(() => (sharing.value === null ? [] : chosen.value)),
	days: week,
})
const shown = computed(() => {
	const rows = others.rows.value
	if (!rows.length) return []
	const available = !reason.value && Boolean(page.value.updatedAt)
	return shownPeople(rows, { id: "me", label: __("Me"), image: "", available, loading: loading.value && !available })
})
const view = computed(() => {
	if (viewFor(shown.value.length) === "people") return "people"
	return narrow.value ? "day" : "week"
})
const entries = computed(() => others.rows.value.flatMap((row) => row.entries))

async function askFor(person) {
	try {
		await others.ask(person.id)
	} catch (e) {
		notify.error(__("That did not work"), e?.messages?.[0] || "")
	}
}

const calendar = ref(null)

// --- sharing (#2480) ------------------------------------------------------------------------------

const sharingOpen = computed(() => Boolean(sharing.value) && route.query.sharing === "1")
const access = ref(null)
const accessFailed = ref(false)
const acting = ref("")
let secondLook = null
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
	let failed = null
	try {
		apply(await call(`${ACCESS_API}.${method}`, args))
	} catch (e) {
		failed = e
	} finally {
		changes++ // also at the end: a list may have been asked for in between
		acting.value = ""
	}
	if (!failed) return true
	const unclear = failed.exc_type === "SharingUnclear"
	notify.error(unclear ? __("Unclear whether that worked") : __("That did not work"), failed.messages?.[0] || "")
	loadAccess({ refresh: true }) // what SOGo really has now
	if (unclear) {
		clearTimeout(secondLook)
		secondLook = setTimeout(() => sharingOpen.value && !acting.value && loadAccess({ refresh: true }), SECOND_LOOK_MS)
	}
	return false
}

function decide(request, decision) {
	return change(`${decision}:${request.name}`, "decide", { request: request.name, decision }, ({ share }) => {
		const rest = withoutRequest(access.value, request.name)
		access.value = share ? withShare(rest, request.person, share, request.calendar_name && request.calendar) : rest
		sharing.value = { requests: rest.requests.length }
	})
}

/** `calendar`: a team's or department's I decide about, "" for my own. */
async function withdraw({ person }, calendar = "") {
	const name = ["withdraw", calendar, person].filter(Boolean).join(":")
	const done = await change(name, "withdraw", { person, calendar }, ({ share }) => {
		access.value = withShare(access.value, person, share, calendar)
	})
	if (done && calendar) loadAccess() // it may have been my own access
}

function shareBusyTimes(on) {
	return change("busy-times", "share_busy_times", { on: on ? 1 : 0 }, (answer) => {
		access.value = { ...access.value, ...answer }
	})
}

async function ask({ calendar }, { reason: why, showMine }, done) {
	const args = { calendar, reason: why, show_mine: showMine ? 1 : 0 }
	let waiting = true
	const asked = await change(`ask:${calendar}`, "ask", args, ({ requested, share }) => {
		waiting = requested
		if (!waiting) return
		const rest = asRequested(access.value, calendar)
		access.value = share ? withShare(rest, calendar, share) : rest
	})
	// I decide about this one myself, so I see it now
	if (asked && !waiting) loadAccess()
	if (asked) done()
}

function refresh() {
	load({ refresh: true })
	others.refresh()
	if (sharingOpen.value && !acting.value) loadAccess({ refresh: true })
}

// --- keys, width, and staying up to date ----------------------------------------------------------

let width = null
let ticker = null
const measure = () => (narrow.value = width.matches)

function onKeydown(event) {
	if (insideOverlay(event.target) || dialogOpen()) return
	onCalendarKey(
		event,
		{
			day: day.value,
			step: view.value === "week" ? 7 : 1,
			goTo,
			refresh,
			begin: () => calendar.value.begin(),
			removeSelected: mine.removeSelected,
			closeSelected: () => mine.closeSelected() || (sharingOpen.value && toggleSharing(false)),
		},
		{
			s: () => sharing.value && toggleSharing(!sharingOpen.value),
			p: () => adder.value?.focus(),
		}
	)
}

function keepFresh() {
	if (document.visibilityState !== "visible") return
	today.value = todayIsoInUserTz()
	if (!loading.value && age() >= REFRESH_AFTER_MS) load({ refresh: true })
}

onMounted(() => {
	width = window.matchMedia(NARROW)
	width.addEventListener("change", measure)
	measure()
	window.addEventListener("keydown", onKeydown)
	document.addEventListener("visibilitychange", keepFresh)
	ticker = setInterval(keepFresh, CHECK_EVERY_MS)
})
onBeforeUnmount(() => {
	width?.removeEventListener("change", measure)
	window.removeEventListener("keydown", onKeydown)
	document.removeEventListener("visibilitychange", keepFresh)
	clearInterval(ticker)
	clearTimeout(secondLook)
})
</script>
