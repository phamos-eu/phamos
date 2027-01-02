<template>
	<!-- Weeks to choose in a calendar of several months (#2379). One button per week row; the parent decides what
	     a click means (start, go-live, a module's go-live). Every chosen week has the colour of its row in the
	     list (#2615): start and go-live dark, each module its own; several in one week share its height. Four months from 1024 px (six from 1280 px if the dates reach that far), two from 768 px,
	     one below; "Earlier" and "Later" page through 19 months from this month on.
	     Keyboard: ↑/↓ (and ←/→) one week, Page Up/Down one month, Enter chooses, Esc clears. -->
	<div class="flex flex-col gap-3">
		<div class="flex items-center justify-between gap-2">
			<Button size="sm" icon-left="chevron-left" :disabled="view.first === 0" @click="turn(-1)">{{ __("Earlier") }}</Button>
			<Button size="sm" icon-right="chevron-right" :disabled="view.first + view.count >= months.length" @click="turn(1)">{{ __("Later") }}</Button>
		</div>
		<div class="grid gap-4" :style="{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }">
			<section v-for="month in visibleMonths" :key="`${month.year}-${month.month}`" class="flex flex-col gap-1">
				<h3 class="text-sm font-semibold text-ink-gray-8">{{ monthName(month) }}</h3>
				<div class="grid grid-cols-[2rem_repeat(7,minmax(0,1fr))_3.25rem] px-1 text-center text-xs text-ink-gray-5" aria-hidden="true">
					<span class="text-left">{{ __("Wk") }}</span>
					<span v-for="name in dayNames" :key="name">{{ name }}</span>
				</div>
				<button
					v-for="week in month.weeks"
					:key="week.monday"
					:ref="(el) => (buttons[`${month.year}-${month.month}:${week.monday}`] = el)"
					type="button"
					class="grid grid-cols-[2rem_repeat(7,minmax(0,1fr))_3.25rem] items-center rounded px-1 py-1 text-center text-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"
					:class="rowClass(week)"
					:style="rowStyle(week.monday)"
					:disabled="isPastWeek(week.monday, today)"
					:tabindex="week.monday === tabStop && isFirstShown(month, week) ? 0 : -1"
					:aria-pressed="chosen.has(week.monday)"
					:title="(chosen.get(week.monday) || []).map((d) => d.label).join(', ')"
					:aria-label="weekLabel(week)"
					@click="pick(week.monday)"
					@focus="focusMonday = week.monday"
					@keydown="onKey($event, week.monday)"
				>
					<span class="text-left text-xs" :class="chosen.has(week.monday) ? 'opacity-80' : 'text-ink-gray-5'">{{ week.week }}</span>
					<span v-for="day in week.days" :key="day.iso" class="relative" :class="day.inMonth ? '' : 'opacity-40'">
						{{ day.day }}
						<span v-if="marked.has(day.iso)" class="absolute -bottom-0.5 left-1/2 h-1 w-1 -translate-x-1/2 rounded-full bg-surface-gray-7" />
					</span>
					<!-- one dot per module; more than four don't fit, the rest is counted -->
					<span class="flex items-center justify-end gap-0.5 pr-0.5" aria-hidden="true">
						<DateDot v-for="entry in dots(week.monday).shown" :key="entry.key" :color="entry.color" />
						<span v-if="dots(week.monday).more" class="text-xs">+{{ dots(week.monday).more }}</span>
					</span>
				</button>
			</section>
		</div>
	</div>
</template>

<script setup>
import Button from "frappe-ui/src/components/Button/Button.vue"
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { __ } from "../utils/i18n.js"
import DateDot from "./DateDot.vue"
import { DATE_COLORS } from "./dateColors.js"
import { addDays, addMonths, calendarMonths, fromIso, isoWeek, isPastWeek, mondayOf, monthWindow, toIso } from "./weeks.js"

const props = defineProps({
	// Mondays as "YYYY-MM-DD"; "" when not chosen. The weeks in between are shaded.
	start: { type: String, default: "" },
	end: { type: String, default: "" },
	// [{key, monday, label, color}]: the chosen weeks; color is a number from 0, null for start and go-live
	dates: { type: Array, default: () => [] },
	// the key of the row being changed
	active: { type: String, default: "" },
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

// {first, count}: the months in view
const view = ref({ first: 0, count: 1 })
// [smallest number of months, largest]; six need the width of three columns, four would be too high with more rows
const limits = ref([1, 1])
const columns = computed(() => (view.value.count > 4 ? 3 : Math.min(view.value.count, 2)))
const visibleMonths = computed(() => months.value.slice(view.value.first, view.value.first + view.value.count))

/** The chosen weeks: Monday → the rows that have it. */
const chosen = computed(() => {
	const map = new Map()
	for (const entry of props.dates) {
		if (entry.monday) map.set(entry.monday, [...(map.get(entry.monday) || []), entry])
	}
	return map
})

const activeMonday = computed(() => props.dates.find((d) => d.key === props.active)?.monday || "")
const monthIndex = (monday) => months.value.findIndex((m) => m.weeks.some((w) => w.monday === monday))

/** Brings the chosen weeks into view, all at once if they fit. */
function fit() {
	const shown = [...chosen.value.keys()].map(monthIndex).filter((i) => i !== -1)
	const [min, max] = limits.value
	view.value = monthWindow(view.value, shown, monthIndex(activeMonday.value), { min, max, total: months.value.length })
}

function turn(direction) {
	const { first, count } = view.value
	view.value = { first: Math.max(0, Math.min(first + direction * count, months.value.length - count)), count }
}

const WIDTHS = [
	["(min-width: 1280px)", [4, 6]],
	["(min-width: 1024px)", [4, 4]],
	["(min-width: 768px)", [2, 2]],
]
let queries = []
function measure() {
	limits.value = queries.find((q) => q.media.matches)?.limits || [1, 1]
	fit()
}

onMounted(() => {
	if (typeof window === "undefined" || !window.matchMedia) return
	queries = WIDTHS.map(([query, size]) => ({ media: window.matchMedia(query), limits: size }))
	for (const { media } of queries) media.addEventListener("change", measure)
	measure()
})
onBeforeUnmount(() => {
	for (const { media } of queries) media.removeEventListener("change", measure)
})
watch(() => [props.active, ...chosen.value.keys()].join(), fit)

/** Turns to the month of `monday` if it is out of view. */
function showWeek(monday) {
	const index = monthIndex(monday)
	const { first, count } = view.value
	if (index === -1 || (index >= first && index < first + count)) return
	view.value = { first: index < first ? index : index - count + 1, count }
}

// --- display -------------------------------------------------------------------------------------

function monthName(month) {
	return new Intl.DateTimeFormat(locale, { month: "long", year: "numeric" }).format(new Date(month.year, month.month, 1))
}

function rowClass(week) {
	if (isPastWeek(week.monday, props.today)) return "cursor-not-allowed text-ink-gray-4"
	// the week of the row being changed stands out, so nobody has to tell the colours apart
	const active = week.monday === activeMonday.value ? "ring-2 ring-outline-gray-5 " : ""
	const entries = chosen.value.get(week.monday)
	if (entries) return active + (entries.some((d) => d.color === null) ? "bg-surface-gray-7 text-ink-white" : "font-medium text-ink-gray-9")
	if (props.start && props.end && week.monday > props.start && week.monday < props.end) return "bg-surface-gray-3 text-ink-gray-9"
	return "text-ink-gray-8 hover:bg-surface-gray-2"
}

function weekLabel(week) {
	const format = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric" })
	const range = `${format.format(fromIso(week.monday))} – ${format.format(addDays(fromIso(week.monday), 6))}`
	const label = __("Week {0}, {1}", [isoWeek(fromIso(week.monday)).week, range])
	const names = (chosen.value.get(week.monday) || []).map((d) => d.label)
	return names.length ? `${label} (${names.join(", ")})` : label
}

/** A week with modules only: their colours, lightly, one above the other, so that each runs through the whole week. */
function rowStyle(monday) {
	const entries = chosen.value.get(monday)
	if (!entries || entries.some((d) => d.color === null)) return null
	const share = 100 / entries.length
	const parts = entries.map((d, i) => `color-mix(in srgb, var(--date-${(d.color % DATE_COLORS) + 1}) 30%, transparent) ${i * share}% ${(i + 1) * share}%`)
	return { backgroundImage: `linear-gradient(to bottom, ${parts.join(", ")})` }
}

/** The modules of a week: at most four dots, or three and how many more there are. */
function dots(monday) {
	const entries = (chosen.value.get(monday) || []).filter((d) => d.color !== null)
	const shown = entries.length > 4 ? entries.slice(0, 3) : entries
	return { shown, more: entries.length - shown.length }
}

// --- keyboard ------------------------------------------------------------------------------------

// One tab stop: the week with the focus, or the start, or this week.
const focusMonday = ref(activeMonday.value || props.start || toIso(mondayOf(props.today)))
watch(
	activeMonday,
	(value) => value && (focusMonday.value = value)
)
const buttons = {}

// The week with the focus if it is shown, otherwise the first week on this page that can be chosen.
const tabStop = computed(() => {
	const shown = visibleMonths.value.flatMap((m) => m.weeks.map((w) => w.monday))
	// a disabled button can't take the focus: a saved start in a past week must not become the tab stop
	if (shown.includes(focusMonday.value) && !isPastWeek(focusMonday.value, props.today)) return focusMonday.value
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
			target = mondayOf(addMonths(date, 1))
			break
		case "PageUp":
			target = mondayOf(addMonths(date, -1))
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
