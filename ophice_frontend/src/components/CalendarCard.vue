<template>
	<!--
		The calendars of the people selected (#2481), over the map: their week, or one day with a column
		each from four people on. Dragged by its top, resized at its edges, and it keeps its place. While
		it is open a click on a chip shows that person's calendar here, ⌘/Ctrl-click adds one.
		With the calendar of a team or department (#2482), "Show members" adds its people.
	-->
	<section
		ref="box"
		class="flex flex-col rounded-xl border border-outline-gray-2 bg-surface-white text-ink-gray-9 shadow-2xl outline-none"
		:class="{ 'opacity-90': dragging }"
		:style="style"
		:aria-label="__('Calendar')"
		tabindex="-1"
		data-no-pan
		data-testid="calendar-card"
		@keydown="onKeydown"
	>
		<div
			class="flex flex-none cursor-grab touch-none select-none items-center gap-2 px-4 pt-2"
			:class="{ 'cursor-grabbing': dragging }"
			:title="__('Drag to move, double-click to put it back')"
			data-testid="calendar-card-handle"
			@pointerdown="onHandle"
			@dblclick="$event.target.closest('button, label') || reset()"
		>
			<!-- whose, with their colour; in columns the names are above these -->
			<ul v-if="view !== 'people'" class="flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-1" :aria-label="__('Calendars shown')">
				<li v-for="person in shown" :key="person.id" class="min-w-0 max-w-full">
					<PersonLabel
						:person="person"
						:asking="others.asking.value"
						:removable="everyone.length > 1"
						@ask="askFor(person)"
						@remove="remove(person)"
					/>
				</li>
			</ul>
			<span v-else class="min-w-0 flex-1 truncate text-sm font-medium" :title="everyone.map((p) => p.full_name).join(', ')">
				{{ group ? __("{0} calendars", [everyone.length]) : __("{0} people", [everyone.length]) }}
				<span v-if="more || members.more.value" class="font-normal text-ink-gray-6">· {{ __("{0} people at most", [MAX_PEOPLE]) }}</span>
			</span>
			<span v-if="members.hidden.value" class="truncate text-xs text-ink-gray-6" :title="__('Only people you have met')" data-testid="members-met">
				{{ __("Only people you have met") }}
			</span>
			<label v-if="group" class="flex flex-none cursor-pointer items-center gap-1.5 text-sm">
				<input
					type="checkbox"
					class="rounded-sm border-outline-gray-4 bg-surface-white"
					:checked="members.on.value"
					data-testid="show-members"
					@change="members.toggle($event.target.checked)"
				/>
				{{ __("Show members") }}
			</label>
			<label class="flex flex-none cursor-pointer items-center gap-1.5 text-sm">
				<input v-model="showMine" type="checkbox" class="rounded-sm border-outline-gray-4 bg-surface-white" data-testid="show-mine" />
				{{ __("Show mine") }}
			</label>
			<button
				type="button"
				class="flex-none rounded p-0.5 text-ink-gray-5 hover:bg-surface-gray-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
				:title="__('Close (Esc)')"
				:aria-label="__('Close (Esc)')"
				data-testid="calendar-card-close"
				@click="emit('close')"
			>
				<FeatherIcon name="x" class="h-4 w-4" />
			</button>
		</div>
		<div class="min-h-0 flex-1 overflow-hidden rounded-b-xl">
			<CalendarView
				ref="calendar"
				:date="day"
				:view="view"
				:editing="mine.editing"
				:entries="entries"
				:people="shown"
				:legend="false"
				:days-off="others.daysOff.value"
				:asking="others.asking.value"
				:removable="everyone.length > 1"
				:reason="reason"
				:updated-at="oldestUpdate([showMine ? mine.page.value.updatedAt : '', ...others.rows.value.map((row) => row.updated_at)])"
				:sogo-url="mine.page.value.sogoUrl"
				:loading="others.loading.value || mine.loading.value"
				:connecting="mine.connecting.value"
				:selected="mine.selected.value"
				@update:date="goTo"
				@update:selected="mine.select"
				@refresh="refresh"
				@connect="connect"
				@ask="askFor"
				@remove="remove"
			/>
		</div>
		<WindowEdges @start="startResize" />
	</section>
</template>

<script setup>
import { computed, getCurrentInstance, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { call, FeatherIcon } from "frappe-ui"
import WindowEdges from "@spa/components/WindowEdges.vue"
import CalendarView from "@spa/calendar/CalendarView.vue"
import PersonLabel from "@spa/calendar/PersonLabel.vue"
import { onCalendarKey } from "@spa/calendar/keys.js"
import { MAX_PEOPLE, oldestUpdate, shownPeople, viewFor } from "@spa/calendar/people.js"
import { useMyCalendar } from "@spa/calendar/useMyCalendar.js"
import { usePeopleCalendars } from "@spa/calendar/usePeopleCalendars.js"
import { toIso } from "@spa/configurator/weeks.js"
import { todayIsoInUserTz } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { notify } from "@spa/utils/notify.js"
import { useGroupMembers } from "../composables/useGroupMembers.js"
import { useMovable } from "../composables/useMovable.js"
import { placeBeside } from "../utils/windowPlace.js"

const props = defineProps({
	/** [{ user, full_name, user_image }], one or more, without guests; a team or department has `group` */
	people: { type: Array, required: true },
	/** more are selected than fit */
	more: { type: Boolean, default: false },
	/** Where on the screen the name was that opened it (a DOMRect): it opens without covering that. */
	beside: { type: Object, default: null },
})
const emit = defineEmits(["close", "remove"])

const box = ref(null)
const SIZE = { width: 880, height: 600, min: { width: 420, height: 320 } }
// Left, below the search: chips to add stay in reach at its right.
const HOME = { x: "left", dx: 12, y: "top", dy: 56 }
// Only when it opens: a name clicked later was in reach, so the card does not cover it.
const home = placeBeside(HOME, props.beside, SIZE, { width: window.innerWidth, height: window.innerHeight }, SIZE.min.height)
const { style, dragging, start, startResize, reset } = useMovable("phamos_ophice_calendar_card", box, { fixed: true, resizable: SIZE, home })
// Narrower, a week has no room for its titles.
const WEEK_FROM = 640
const wide = ref(true)

function onHandle(event) {
	if (!event.target.closest("label")) start(event)
}

const day = ref(todayIsoInUserTz())
const goTo = (date) => (day.value = date || todayIsoInUserTz())

const SHOW_MINE_KEY = "phamos_ophice_calendar_show_mine"
const showMine = ref(readShowMine())
function readShowMine() {
	try {
		return localStorage.getItem(SHOW_MINE_KEY) === "1"
	} catch {
		return false
	}
}
watch(showMine, (on) => {
	try {
		localStorage.setItem(SHOW_MINE_KEY, on ? "1" : "0")
	} catch {
		// private window: only until the page is left
	}
})

const members = useGroupMembers({ call, people: () => props.people, onError: failed })
const { group, everyone } = members
/** Somebody can be both: clicked on the map and a member. */
function remove(person) {
	members.remove(person.id)
	if (props.people.some((other) => other.user === person.id)) emit("remove", person.id)
}

const mine = useMyCalendar({
	call,
	day,
	single: computed(() => view.value !== "week"),
	goTo,
	active: showMine,
	attendees: () => shown.value.filter((person) => person.row?.colleague).map(({ id, label }) => ({ id, label })),
})
const others = usePeopleCalendars({
	call,
	socket: getCurrentInstance()?.appContext.config.globalProperties.$socket,
	calendars: computed(() => everyone.value.map((person) => person.user)),
	days: mine.week,
})
const shown = computed(() => {
	const known = new Map(everyone.value.map((person) => [person.user, person]))
	const rows = others.rows.value.map((row) => ({
		...row,
		full_name: row.full_name || known.get(row.calendar)?.full_name || "",
		image: row.image || known.get(row.calendar)?.user_image || "",
	}))
	const available = !mine.reason.value && Boolean(mine.page.value.updatedAt)
	return shownPeople(
		rows,
		showMine.value ? { id: "me", label: __("Me"), image: "", available, loading: mine.loading.value && !available } : null
	)
})
const view = computed(() => {
	if (viewFor(shown.value.length) === "people") return "people"
	return wide.value ? "week" : "day"
})
const entries = computed(() => others.rows.value.flatMap((row) => row.entries))
const reason = computed(() => {
	if (showMine.value) return mine.reason.value
	return others.rows.value.some((row) => row.reason === "not_connected") ? "not_connected" : ""
})

// A new appointment is mine: my calendar shows, and with a column for each person the day it is on.
watch(
	() => mine.editing.state.draft,
	(draft, before) => {
		if (!draft || before) return
		showMine.value = true
		goTo(toIso(draft.values.start))
	}
)

function refresh() {
	mine.load({ refresh: true })
	others.refresh()
}

async function connect() {
	if (await mine.connect()) others.refresh()
}

async function askFor(person) {
	try {
		await others.ask(person.id)
	} catch (e) {
		failed(e)
	}
}
function failed(e) {
	notify.error(__("That did not work"), e?.messages?.[0] || "")
}

const calendar = ref(null)
function onKeydown(event) {
	// ⌘/Ctrl+F and the like stay the page's; everything else must not walk my chip
	if (event.metaKey || event.ctrlKey) return
	event.stopPropagation()
	onCalendarKey(event, {
		day: day.value,
		step: view.value === "week" ? 7 : 1,
		goTo,
		refresh,
		begin: () => calendar.value.begin(),
		removeSelected: mine.removeSelected,
		closeSelected: () => mine.closeSelected() || emit("close"),
	})
}

let observer = null
onMounted(() => {
	box.value?.focus({ preventScroll: true })
	const measure = () => (wide.value = box.value.clientWidth >= WEEK_FROM)
	measure() // now, or a week flashes up in a narrow card
	observer = new ResizeObserver(measure)
	observer.observe(box.value)
})
onBeforeUnmount(() => observer?.disconnect())
</script>
