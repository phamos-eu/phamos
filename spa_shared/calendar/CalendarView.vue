<template>
	<!--
		The shared calendar (#2479): the week with hours, or one day, and the details of an appointment
		beside it. It shows what it is given and asks for the rest with events; the page around it
		fetches and listens to keys. First used by My Calendar in the Personal Cockpit.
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
			<div class="ml-auto flex items-center gap-1 text-xs text-ink-gray-5">
				<span>{{ loading ? __("Loading…") : updatedAt ? updatedText(local(updatedAt), now) : "" }}</span>
				<Button
					variant="ghost"
					icon="refresh-cw"
					:label="__('Refresh (R)')"
					:title="__('Refresh (R)')"
					:disabled="loading"
					@click="emit('refresh')"
				/>
				<!-- buttons of the page around it -->
				<slot name="actions" />
			</div>
		</div>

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
				:items="items"
				:selected="selected"
				:now="now"
				@select="emit('update:selected', $event === selected ? '' : $event)"
			/>
			<CalendarPanel
				v-if="selectedItem"
				class="flex-none"
				:class="stacked ? 'max-h-[45%] w-full border-t' : 'w-80 border-l'"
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
import { Button } from "frappe-ui"
import { addDays, fromIso, isoWeek } from "@spa/configurator/weeks.js"
import { getFirstDayOfWeekIndex, nowInUserTz, parseSystemDatetimeToUserDate as local } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import CalendarGrid from "./CalendarGrid.vue"
import CalendarPanel from "./CalendarPanel.vue"
import { shiftDays, weekOf } from "./layout.js"
import { daysTitle, updatedText } from "./text.js"

const props = defineProps({
	/** any day of the week shown, "YYYY-MM-DD" */
	date: { type: String, required: true },
	/** "week" or "day" */
	view: { type: String, default: "week" },
	/** as phamos.api.shared_calendar returns them; `person` is the id of one of `people` */
	entries: { type: Array, default: () => [] },
	/** whose appointments these are: [{ id, label, color }], `color` a CSS colour. Empty: mine alone. */
	people: { type: Array, default: () => [] },
	/** why Mailcow's appointments are missing: "not_connected", "slow", "down", "error", or "" */
	reason: { type: String, default: "" },
	/** time of the Mailcow copy, in the site's time zone */
	updatedAt: { type: String, default: "" },
	sogoUrl: { type: String, default: "" },
	loading: { type: Boolean, default: false },
	connecting: { type: Boolean, default: false },
	/** id of the entry whose details are open */
	selected: { type: String, default: "" },
})
// update:date with "" means today
const emit = defineEmits(["update:date", "update:selected", "refresh", "connect"])

const days = computed(() => (props.view === "day" ? [props.date] : weekOf(props.date, getFirstDayOfWeekIndex())))
// the middle of the week, so a week that starts on Sunday gets the number of its working days
const weekNumber = computed(() => isoWeek(fromIso(days.value[Math.floor(days.value.length / 2)])).week)
const back = computed(() => (props.view === "day" ? __("Day before (←)") : __("Week before (←)")))
const forward = computed(() => (props.view === "day" ? __("Day after (→)") : __("Week after (→)")))

function step(direction) {
	emit("update:date", shiftDays(props.date, direction * days.value.length))
}

const OWN_COLOR = "var(--chart-series-1)"
const items = computed(() => {
	const people = new Map(props.people.map((person) => [person.id, person]))
	return props.entries.map((entry) => {
		const person = people.get(entry.person)
		return {
			entry,
			allDay: entry.all_day,
			// a whole day is that date everywhere, whatever the time zone
			start: entry.all_day ? fromIso(entry.start_date) : local(entry.start),
			end: entry.all_day ? addDays(fromIso(entry.end_date), 1) : local(entry.end),
			color: person?.color || OWN_COLOR,
			person: person?.label || "",
		}
	})
})
const selectedItem = computed(() => items.value.find((item) => item.entry.id === props.selected))

const notice = computed(() => {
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

const now = ref(thisMoment())
let clock = null

/** Now as a local Date with the reader's wall-clock time, like the appointments. */
function thisMoment() {
	const m = nowInUserTz()
	return new Date(m.year(), m.month(), m.date(), m.hour(), m.minute(), m.second())
}

onMounted(() => {
	clock = setInterval(() => (now.value = thisMoment()), 20000)
	observer = new ResizeObserver(([entry]) => (stacked.value = entry.contentRect.width < STACK_BELOW))
	observer.observe(root.value)
})
onBeforeUnmount(() => {
	clearInterval(clock)
	observer?.disconnect()
})
</script>
