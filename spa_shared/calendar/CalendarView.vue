<template>
	<!--
		The shared calendar (#2479): the week with hours, or one day, and the details of an appointment
		beside it. It shows what it is given and asks for the rest with events; the page around it
		fetches and listens to keys. With `editing` people can also create appointments and change their
		own ones (#2483). With `people` it shows the calendars of several (#2481): in the days of a
		week, or with the view "people" in one column each. Used by My Calendar in the Personal Cockpit
		and by the calendar card of the ophice.
	-->
	<div ref="root" class="flex h-full min-h-0 flex-col bg-surface-white text-ink-gray-9">
		<div class="flex flex-none flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2">
			<div class="flex items-center gap-1">
				<Button :title="__('Today (T)')" @click="emit('update:date', '')">{{ __("Today") }}</Button>
				<Button variant="ghost" icon="chevron-left" :label="back" :title="back" @click="step(-1)" />
				<Button variant="ghost" icon="chevron-right" :label="forward" :title="forward" @click="step(1)" />
			</div>
			<h1 class="min-w-0 truncate text-base font-semibold" aria-live="polite">{{ daysTitle(days) }}</h1>
			<span class="text-sm text-ink-gray-5">{{ __("Week {0}", [weekNumber]) }}</span>
			<div class="ml-auto flex flex-wrap items-center gap-1 text-xs text-ink-gray-5">
				<span>{{ loading ? __("Loading…") : updatedAt ? updatedText(local(updatedAt), now) : "" }}</span>
				<Button
					variant="ghost"
					icon="refresh-cw"
					:label="__('Refresh (R)')"
					:title="__('Refresh (R)')"
					:disabled="loading"
					@click="emit('refresh')"
				/>
				<Button v-if="editing" :title="__('New appointment (N)')" @click="begin">
					<template #prefix><FeatherIcon name="plus" class="h-4 w-4" /></template>
					{{ __("New") }}
				</Button>
				<slot name="people" />
				<!-- buttons of the page around it -->
				<slot name="actions" />
			</div>
		</div>

		<ul v-if="showBar" class="flex max-h-24 flex-none flex-wrap items-center gap-x-4 gap-y-1 overflow-y-auto px-4 pb-2" :aria-label="__('Calendars shown')">
			<li v-for="person in legend && view !== 'people' ? people : []" :key="person.id" class="min-w-0 max-w-full">
				<PersonLabel :person="person" :asking="asking" :removable="removable" @ask="emit('ask', person)" @remove="emit('remove', person)" />
			</li>
			<li v-if="missing" class="text-xs text-ink-gray-6" role="status">{{ missing }}</li>
		</ul>

		<div
			v-if="notice"
			class="flex flex-none flex-wrap items-center gap-x-3 gap-y-1 border-t border-outline-gray-2 bg-surface-amber-1 px-4 py-1.5 text-sm"
			role="status"
		>
			<span class="font-medium">{{ notice.title }}</span>
			<span class="text-ink-gray-7">{{ notice.text }}</span>
			<Button v-if="reason === 'not_connected'" class="ml-auto" variant="solid" :loading="connecting" @click="emit('connect')">
				{{ __("Connect my calendar") }}
			</Button>
			<Button v-else class="ml-auto" :loading="loading" @click="emit('refresh')">{{ __("Try again") }}</Button>
		</div>

		<div class="flex min-h-0 flex-1 border-t border-outline-gray-2" :class="stacked ? 'flex-col' : ''">
			<CalendarGrid
				class="min-h-0 min-w-0 flex-1"
				:days="days"
				:people="view === 'people' ? people : []"
				:free="free"
				:items="items"
				:selected="selected"
				:now="now"
				:editable="Boolean(editing)"
				@pick="editing.begin($event)"
				@move="(item, span) => editing.move(item, span)"
				@select="emit('update:selected', $event === selected ? '' : $event)"
			>
				<template #person="{ person }">
					<PersonLabel column :person="person" :asking="asking" :removable="removable" @ask="emit('ask', person)" @remove="emit('remove', person)" />
				</template>
				<template #unavailable="{ person }">
					<span class="break-words">{{ person.status }}</span>
					<AskButton :person="person" :asking="asking" @ask="emit('ask', person)" />
				</template>
			</CalendarGrid>
			<AppointmentForm
				v-if="selectedItem && canChange(selectedItem.entry)"
				:key="selectedItem.entry.uid"
				class="flex-none"
				:class="stacked ? 'max-h-[45%] w-full border-t' : 'w-80 border-l'"
				:item="selectedItem"
				:editing="editing"
				:sogo-url="sogoUrl"
				:stacked="stacked"
			/>
			<CalendarPanel
				v-else-if="selectedItem"
				class="flex-none"
				:class="stacked ? 'max-h-[45%] w-full border-t' : 'w-80 border-l'"
				:explain="Boolean(editing)"
				:item="selectedItem"
				:sogo-url="sogoUrl"
				@close="emit('update:selected', '')"
			/>
			<!-- the page's own panel, in the place of the details -->
			<slot v-else name="panel" :stacked="stacked" />
		</div>
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue"
import { Button, FeatherIcon } from "frappe-ui"
import { fromIso, isoWeek, toIso } from "@spa/configurator/weeks.js"
import { getFirstDayOfWeekIndex, nowAsUserDate, parseSystemDatetimeToUserDate as local } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { minuteOfDay } from "@spa/utils/timelineLayout.js"
import AppointmentForm from "./AppointmentForm.vue"
import AskButton from "./AskButton.vue"
import CalendarGrid from "./CalendarGrid.vue"
import CalendarPanel from "./CalendarPanel.vue"
import PersonLabel from "./PersonLabel.vue"
import { nextFreeStart } from "./drag.js"
import { draftItem, spanOf } from "./edit.js"
import { commonFreeTimes, unreadable } from "./freeTimes.js"
import { shiftDays, weekOf } from "./layout.js"
import { namesText } from "./people.js"
import { daysTitle, updatedText } from "./text.js"

const props = defineProps({
	/** any day of the week shown, "YYYY-MM-DD" */
	date: { type: String, required: true },
	/** "week", "day", or "people": one day with a column for each of `people` */
	view: { type: String, default: "week" },
	/** as the server returns them; `person` is the id of one of `people`. With `editing` those of the
	    others, mine come from there. */
	entries: { type: Array, default: () => [] },
	/** whose appointments these are, from `shownPeople` in people.js. Empty: mine alone. */
	people: { type: Array, default: () => [] },
	/** public holidays, "YYYY-MM-DD": no common free times then */
	daysOff: { type: Array, default: () => [] },
	/** id of the person whose access is being asked for */
	asking: { type: String, default: "" },
	/** names and colours of `people` above the week; false when the page around it has them */
	legend: { type: Boolean, default: true },
	/** people can be taken out of the view here */
	removable: { type: Boolean, default: false },
	/** why Mailcow's appointments are missing: "not_connected", "slow", "down", "error", or "" */
	reason: { type: String, default: "" },
	/** time of the Mailcow copy, in the site's time zone */
	updatedAt: { type: String, default: "" },
	sogoUrl: { type: String, default: "" },
	loading: { type: Boolean, default: false },
	connecting: { type: Boolean, default: false },
	/** id of the entry whose details are open */
	selected: { type: String, default: "" },
	/** from useEditing.js; without it everything is read-only */
	editing: { type: Object, default: null },
})
// update:date with "" means today
const emit = defineEmits(["update:date", "update:selected", "refresh", "connect", "ask", "remove"])

const days = computed(() => (props.view !== "week" ? [props.date] : weekOf(props.date, getFirstDayOfWeekIndex())))
// the middle of the week, so a week that starts on Sunday gets the number of its working days
const weekNumber = computed(() => isoWeek(fromIso(days.value[Math.floor(days.value.length / 2)])).week)
const back = computed(() => (props.view !== "week" ? __("Day before (←)") : __("Week before (←)")))
const forward = computed(() => (props.view !== "week" ? __("Day after (→)") : __("Week after (→)")))

function step(direction) {
	emit("update:date", shiftDays(props.date, direction * days.value.length))
}

const OWN_COLOR = "var(--chart-series-1)"
const items = computed(() => {
	const people = new Map(props.people.map((person) => [person.id, person]))
	const mine = props.people.find((person) => person.mine)
	// mine is there to be changed, but not shown, while only the others are
	const own = props.editing && (mine || !props.people.length) ? props.editing.shown.value : []
	const entries = [...own, ...props.entries]
	const shown = entries.map((entry) => {
		const person = people.get(entry.person) || mine
		return {
			entry,
			...spanOf(entry),
			color: person?.color || OWN_COLOR,
			person: person?.label || "",
			personId: person?.id || "",
		}
	})
	const draft = props.editing?.state.draft
	return draft ? [...shown, { ...draftItem(draft), color: OWN_COLOR, person: "", personId: mine?.id || "" }] : shown
})
const selectedItem = computed(() => items.value.find((item) => item.entry.id === props.selected))

// --- several people (#2481) -------------------------------------------------------------------------

const several = computed(() => props.people.length > 1)
const unknown = computed(() => (several.value ? unreadable(props.people) : []))
const free = computed(() =>
	several.value && !unknown.value.length ? commonFreeTimes(items.value, days.value, { now: now.value, daysOff: props.daysOff }) : {}
)
// not while something is on its way: it would only flash
const missing = computed(() =>
	unknown.value.length && !props.people.some((person) => person.loading)
		? __("Common free times are not shown: not everything is visible for {0}", [namesText(unknown.value.map((person) => person.label))])
		: ""
)
const showBar = computed(() => Boolean(missing.value) || (props.legend && props.people.length > 0 && props.view !== "people"))

// Also when it can't be changed again before it has arrived: the form says where it is.
const canChange = (entry) => Boolean(props.editing) && (entry.read_only === null || Boolean(entry.state))

/** A new appointment without pointing at a time. */
function begin() {
	props.editing.begin(nextFreeStart(days.value, toIso(now.value), minuteOfDay(now.value)))
}
defineExpose({ begin })

const notice = computed(() => {
	const withMine = !props.people.length || props.people.some((person) => person.mine)
	if (!withMine) {
		const text = __("With it you can see the calendars colleagues share with you.")
		return props.reason === "not_connected" ? { title: __("Your calendar is not connected"), text } : null
	}
	const only = __("You only see appointments from ERPNext.")
	// with an earlier copy on screen, the time beside the refresh button says how old it is
	const older = props.updatedAt ? __("You see the last copy.") : only
	return {
		not_connected: { title: __("Calendar not connected"), text: only },
		slow: { title: __("Mailcow is slow to answer"), text: older },
		down: { title: __("Mailcow is not answering"), text: older },
		error: { title: __("The calendar could not be loaded"), text: "" },
	}[props.reason]
})

// The details go below the hours where they would squeeze the week.
const STACK_BELOW = 900
const root = ref(null)
const stacked = ref(false)
let observer = null

const now = ref(nowAsUserDate())
let clock = null

onMounted(() => {
	clock = setInterval(() => (now.value = nowAsUserDate()), 20000)
	observer = new ResizeObserver(([entry]) => (stacked.value = entry.contentRect.width < STACK_BELOW))
	observer.observe(root.value)
})
onBeforeUnmount(() => {
	clearInterval(clock)
	observer?.disconnect()
})
</script>
