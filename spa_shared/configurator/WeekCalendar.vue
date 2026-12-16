<template>
	<!-- Weeks to choose in a calendar of several months (#2379). One button per week row; the parent decides what
	     a click means (start, go-live, a module's go-live). Three months side by side from 1200 px, two from
	     768 px, one below; "Earlier" and "Later" page through 19 months from this month on.
	     Keyboard: ↑/↓ (and ←/→) one week, Page Up/Down one month, Enter chooses, Esc clears. -->
	<div class="flex flex-col gap-3">
		<div class="flex items-center justify-between gap-2">
			<Button size="sm" :disabled="page === 0" @click="page--">
				<FeatherIcon name="chevron-left" class="h-4 w-4" />
				<span>{{ __("Earlier") }}</span>
			</Button>
			<Button size="sm" :disabled="page >= lastPage" @click="page++">
				<span>{{ __("Later") }}</span>
				<FeatherIcon name="chevron-right" class="h-4 w-4" />
			</Button>
		</div>
		<div class="grid gap-4" :style="{ gridTemplateColumns: `repeat(${perPage}, minmax(0, 1fr))` }">
			<section v-for="month in visibleMonths" :key="`${month.year}-${month.month}`" class="flex flex-col gap-1">
				<h3 class="text-sm font-semibold text-ink-gray-8">{{ monthName(month) }}</h3>
				<div class="grid grid-cols-[2.5rem_repeat(7,minmax(0,1fr))] px-1 text-center text-xs text-ink-gray-5" aria-hidden="true">
					<span class="text-left">{{ __("Wk") }}</span>
					<span v-for="name in dayNames" :key="name">{{ name }}</span>
				</div>
				<button
					v-for="week in month.weeks"
					:key="week.monday"
					:ref="(el) => (buttons[`${month.year}-${month.month}:${week.monday}`] = el)"
					type="button"
					class="grid grid-cols-[2.5rem_repeat(7,minmax(0,1fr))] items-center rounded px-1 py-1 text-center text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
					:class="rowClass(week)"
					:disabled="isPastWeek(week.monday, today)"
					:tabindex="week.monday === tabStop && isFirstShown(month, week) ? 0 : -1"
					:aria-pressed="week.monday === start || week.monday === end"
					:aria-label="weekLabel(week)"
					@click="pick(week.monday)"
					@focus="focusMonday = week.monday"
					@keydown="onKey($event, week.monday)"
				>
					<span class="text-left text-xs text-ink-gray-5">{{ week.week }}</span>
					<span v-for="day in week.days" :key="day.iso" class="relative" :class="day.inMonth ? '' : 'opacity-40'">
						{{ day.day }}
						<span v-if="marked.has(day.iso)" class="absolute -bottom-0.5 left-1/2 h-1 w-1 -translate-x-1/2 rounded-full bg-surface-gray-7" />
					</span>
				</button>
			</section>
		</div>
	</div>
</template>

<script setup>
import Button from "frappe-ui/src/components/Button/Button.vue"
import FeatherIcon from "frappe-ui/src/components/FeatherIcon.vue"
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { __ } from "../utils/i18n.js"
import { addDays, calendarMonths, fromIso, isoWeek, isPastWeek, mondayOf, toIso } from "./weeks.js"

const props = defineProps({
	// Mondays as "YYYY-MM-DD"; "" when not chosen
	start: { type: String, default: "" },
	end: { type: String, default: "" },
	// [{date, label}]: dates to mark (the visitor's special dates)
	marks: { type: Array, default: () => [] },
	// a Date; only tests and the summary pass another one
	today: { type: Date, default: () => new Date() },
})
const emit = defineEmits(["pick", "clear"])

const locale = (typeof document !== "undefined" && document.documentElement.lang) || undefined
const months = computed(() => calendarMonths(props.today, 19))
const dayNames = computed(() => {
	const format = new Intl.DateTimeFormat(locale, { weekday: "narrow" })
	const monday = mondayOf(props.today)
	return Array.from({ length: 7 }, (_, d) => format.format(addDays(monday, d)))
})
const marked = computed(() => new Set(props.marks.map((m) => m.date).filter(Boolean)))

// --- paging ---------------------------------------------------------------------------------------

const perPage = ref(1)
const page = ref(0)
const lastPage = computed(() => Math.max(0, Math.ceil(months.value.length / perPage.value) - 1))
const visibleMonths = computed(() => months.value.slice(page.value * perPage.value, (page.value + 1) * perPage.value))

let wide
let medium
function measure() {
	perPage.value = wide?.matches ? 3 : medium?.matches ? 2 : 1
	page.value = Math.min(page.value, lastPage.value)
}

onMounted(() => {
	if (typeof window === "undefined" || !window.matchMedia) return
	wide = window.matchMedia("(min-width: 1200px)")
	medium = window.matchMedia("(min-width: 768px)")
	wide.addEventListener("change", measure)
	medium.addEventListener("change", measure)
	measure()
	showWeek(props.start || toIso(mondayOf(props.today)))
})
onBeforeUnmount(() => {
	wide?.removeEventListener("change", measure)
	medium?.removeEventListener("change", measure)
})

/** Turns to the page that shows the month of `monday`. */
function showWeek(monday) {
	const date = fromIso(monday)
	if (!date) return
	const index = months.value.findIndex((m) => m.year === date.getFullYear() && m.month === date.getMonth())
	if (index !== -1) page.value = Math.floor(index / perPage.value)
}

// --- display -------------------------------------------------------------------------------------

function monthName(month) {
	return new Intl.DateTimeFormat(locale, { month: "long", year: "numeric" }).format(new Date(month.year, month.month, 1))
}

function rowClass(week) {
	if (isPastWeek(week.monday, props.today)) return "cursor-not-allowed text-ink-gray-4"
	if (week.monday === props.start || week.monday === props.end) return "bg-surface-gray-7 text-ink-white"
	if (props.start && props.end && week.monday > props.start && week.monday < props.end) return "bg-surface-gray-2 text-ink-gray-9"
	return "text-ink-gray-8 hover:bg-surface-gray-2"
}

function weekLabel(week) {
	const format = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric" })
	const range = `${format.format(fromIso(week.monday))} – ${format.format(addDays(fromIso(week.monday), 6))}`
	const label = __("Week {0}, {1}", [isoWeek(fromIso(week.monday)).week, range])
	if (week.monday === props.start) return `${label} (${__("Start")})`
	if (week.monday === props.end) return `${label} (${__("Go-live")})`
	return label
}

// --- keyboard ------------------------------------------------------------------------------------

// One tab stop: the week with the focus, or the start, or this week.
const focusMonday = ref(props.start || toIso(mondayOf(props.today)))
watch(
	() => props.start,
	(value) => value && (focusMonday.value = value)
)
const buttons = {}

// The week with the focus if it is shown, otherwise the first week on this page that can be chosen.
const tabStop = computed(() => {
	const shown = visibleMonths.value.flatMap((m) => m.weeks.map((w) => w.monday))
	if (shown.includes(focusMonday.value)) return focusMonday.value
	return shown.find((monday) => !isPastWeek(monday, props.today)) || ""
})

/** A week that spans two months has a row in both; the first one shown is the one that takes the focus. */
function isFirstShown(month, week) {
	return visibleMonths.value.find((m) => m.weeks.some((w) => w.monday === week.monday)) === month
}

function focusWeek(monday) {
	const month = visibleMonths.value.find((m) => m.weeks.some((w) => w.monday === monday))
	if (month) buttons[`${month.year}-${month.month}:${monday}`]?.focus()
}

function onKey(event, monday) {
	const date = fromIso(monday)
	let target = null
	switch (event.key) {
		case "ArrowDown":
		case "ArrowRight":
			target = addDays(date, 7)
			break
		case "ArrowUp":
		case "ArrowLeft":
			target = addDays(date, -7)
			break
		case "PageDown":
			target = mondayOf(new Date(date.getFullYear(), date.getMonth() + 1, date.getDate()))
			break
		case "PageUp":
			target = mondayOf(new Date(date.getFullYear(), date.getMonth() - 1, date.getDate()))
			break
		case "Enter":
		case " ":
			event.preventDefault()
			pick(monday)
			return
		case "Escape":
			event.preventDefault()
			emit("clear")
			return
		default:
			return
	}
	// handled here: the page's own keys (← back, Enter next) must not act as well
	event.preventDefault()
	const iso = toIso(target)
	if (isPastWeek(iso, props.today) || !months.value.some((m) => m.weeks.some((w) => w.monday === iso))) return
	focusMonday.value = iso
	showWeek(iso)
	nextTick(() => focusWeek(iso))
}

function pick(monday) {
	if (isPastWeek(monday, props.today)) return
	focusMonday.value = monday
	emit("pick", monday)
}
</script>
