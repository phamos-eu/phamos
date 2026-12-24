<template>
	<!-- Days side by side with their hours (#2479). Only this box scrolls; day names and whole-day
	     entries stay at its top. 07:00 to 19:00 fill its height, the rest is one scroll away.
	     When `editable`, clicking or dragging on free time asks for a new appointment, and my own ones
	     can be dragged (#2483). -->
	<div class="relative isolate" :class="drag?.moving ? 'select-none' : ''" @pointerdown="press">
		<!-- fit() keeps the place itself; the browser's own scroll anchoring would shift it when the
		     whole-day row appears -->
		<div ref="box" class="h-full overflow-y-auto [overflow-anchor:none]" :style="{ scrollPaddingTop: `${headHeight}px` }" @scroll.passive="onScroll">
			<div ref="head" class="sticky top-0 z-20 border-b border-outline-gray-2 bg-surface-white">
				<div class="grid" :style="columns">
					<span />
					<!-- a click is a shortcut for the mouse; by keyboard it is N and "All day" -->
					<div
						v-for="day in days"
						:key="day"
						:title="editable ? __('New appointment for the whole day') : undefined"
						class="truncate border-l border-outline-gray-1 px-1 py-1 text-center text-xs"
						:class="[day === today ? 'font-semibold text-ink-gray-9' : 'text-ink-gray-6', editable ? 'cursor-pointer hover:bg-surface-gray-2' : '']"
						:aria-current="day === today ? 'date' : undefined"
						@click="editable && emit('pick', wholeDay(day))"
					>
						{{ weekdayName(day, "short") }}
						<span
							class="inline-block min-w-5 rounded-full px-1 py-0.5 tabular-nums"
							:class="day === today ? 'bg-surface-gray-7 text-ink-white' : ''"
						>
							{{ Number(day.slice(8)) }}
						</span>
					</div>
				</div>
				<div v-if="bars.length" class="grid max-h-32 gap-y-0.5 overflow-y-auto pb-1" :style="columns">
					<span class="self-center truncate pr-1 text-right text-2xs text-ink-gray-5" style="grid-area: 1 / 1">
						{{ __("all day") }}
					</span>
					<CalendarEntry
						v-for="bar in bars"
						:key="bar.item.entry.id"
						class="mx-0.5 h-5"
						:class="[bar.before ? 'rounded-l-none' : '', bar.after ? 'rounded-r-none' : '']"
						:style="{ gridColumn: `${bar.from + 2} / span ${bar.span}`, gridRow: bar.lane + 1 }"
						:item="bar.item"
						:selected="bar.item.entry.id === selected"
						:movable="movable(bar.item)"
						one-line
						@click="emit('select', bar.item.entry.id)"
					/>
				</div>
			</div>

			<div ref="hours" class="grid" :style="{ ...columns, height: `${24 * hourHeight}px` }">
				<div class="relative" aria-hidden="true">
					<span
						v-for="hour in 23"
						:key="hour"
						class="absolute right-1 -translate-y-1/2 text-2xs tabular-nums text-ink-gray-5"
						:style="{ top: `${hour * hourHeight}px` }"
					>
						{{ String(hour).padStart(2, "0") }}:00
					</span>
				</div>
				<div
					v-for="day in days"
					:key="day"
					class="relative border-l border-outline-gray-1"
					:class="isWeekend(day) ? 'bg-surface-gray-1' : ''"
					:style="hourLines"
					role="group"
					:aria-label="daysTitle([day])"
					@click.self="pickAt($event)"
				>
					<CalendarEntry
						v-for="place in boxes[day]"
						:key="place.item.entry.id"
						class="absolute"
						:style="{
							top: `${toPixels(place.top)}px`,
							height: `${toPixels(place.bottom - place.top) - 1}px`,
							left: `calc(${place.left * 100}% + 1px)`,
							width: `calc(${place.width * 100}% - 3px)`,
						}"
						:item="place.item"
						:selected="place.item.entry.id === selected"
						:movable="movable(place.item)"
						:one-line="toPixels(place.bottom - place.top) < 34"
						@click="emit('select', place.item.entry.id)"
					/>
					<div
						v-if="day === today"
						class="pointer-events-none absolute inset-x-0 z-10 h-0.5 bg-surface-red-5"
						:style="{ top: `${toPixels(minuteOfDay(now)) - 1}px` }"
						aria-hidden="true"
					>
						<span class="absolute -left-1 -top-[3px] h-2 w-2 rounded-full bg-surface-red-5" />
					</div>
				</div>
			</div>
		</div>
		<!-- An appointment outside the hours in view must not go unnoticed. The buttons sit beside the
		     days, so they never cover one. -->
		<button
			v-if="hidden.above !== null"
			type="button"
			:class="HINT"
			:style="{ top: `${headHeight + 6}px` }"
			:title="__('Earlier appointments')"
			:aria-label="__('Earlier appointments')"
			@click="scrollTo(hidden.above)"
		>
			<FeatherIcon name="chevron-up" class="h-4 w-4" />
		</button>
		<button
			v-if="hidden.below !== null"
			type="button"
			class="bottom-1.5"
			:class="HINT"
			:title="__('Later appointments')"
			:aria-label="__('Later appointments')"
			@click="scrollTo(hidden.below)"
		>
			<FeatherIcon name="chevron-down" class="h-4 w-4" />
		</button>
	</div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { FeatherIcon } from "frappe-ui"
import { fromIso, toIso } from "@spa/configurator/weeks.js"
import { weekdayName } from "@spa/utils/datetime.js"
import { __ } from "@spa/utils/i18n.js"
import { minuteOfDay } from "@spa/utils/timelineLayout.js"
import CalendarEntry from "./CalendarEntry.vue"
import { clickRange, dragRange, moved, resized, THRESHOLD, wholeDay } from "./drag.js"
import { DRAFT_ID } from "./edit.js"
import { isBar, layoutBars, layoutDay } from "./layout.js"
import { daysTitle } from "./text.js"

const props = defineProps({
	days: { type: Array, required: true },
	/** [{ entry, start, end, allDay, color, person }], see layout.js */
	items: { type: Array, default: () => [] },
	selected: { type: String, default: "" },
	/** this moment in the reader's time zone */
	now: { type: Date, required: true },
	editable: { type: Boolean, default: false },
})
// pick: { start, end, allDay } for a new appointment; move: an item and its new { start, end }
const emit = defineEmits(["select", "pick", "move"])

const FIRST_HOUR = 7
const HOURS_IN_VIEW = 12
const MIN_HOUR_HEIGHT = 36
// Half the height of an hour's label: the first one must not disappear under the day names.
const HALF_LABEL = 8
const HINT =
	"absolute left-3.5 z-20 inline-flex h-7 w-7 items-center justify-center rounded-full bg-surface-gray-7 text-ink-white shadow-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4"

// While something is dragged, it is drawn where it would land.
const drag = ref(null)
const shown = computed(() => {
	const { item, span, moving } = drag.value || {}
	if (!moving) return props.items
	const rest = props.items.filter((other) => other.entry.id !== item.entry.id)
	return [...rest, { ...item, ...span }]
})

const today = computed(() => toIso(props.now))
const bars = computed(() => layoutBars(shown.value, props.days))
const boxes = computed(() => Object.fromEntries(props.days.map((day) => [day, layoutDay(shown.value, day)])))
const columns = computed(() => ({ gridTemplateColumns: `3.5rem repeat(${props.days.length}, minmax(0, 1fr))` }))
const isWeekend = (day) => [0, 6].includes(fromIso(day).getDay())

// --- height of an hour, and the part of the day in view -------------------------------------------

const box = ref(null)
const head = ref(null)
const hours = ref(null)
const headHeight = ref(0)
const hourHeight = ref(48)
const view = ref({ from: 0, to: 24 * 60 }) // minutes of the day
let topHour = null
let placedAt = null // where fit() put it, to tell its own scrolling from the reader's
let observer = null

const toPixels = (minutes) => (minutes / 60) * hourHeight.value
const hourLines = computed(() => ({
	backgroundImage: "linear-gradient(to bottom, var(--outline-gray-1) 1px, transparent 1px)",
	backgroundSize: `100% ${hourHeight.value}px`,
}))

// A resize or another number of whole-day entries keeps the hour at the top in its place.
async function fit() {
	if (!box.value) return
	headHeight.value = head.value.offsetHeight
	hourHeight.value = Math.max(MIN_HOUR_HEIGHT, (box.value.clientHeight - headHeight.value - HALF_LABEL) / HOURS_IN_VIEW)
	const keep = topHour ?? FIRST_HOUR - HALF_LABEL / hourHeight.value
	await nextTick()
	if (!box.value) return
	topHour = keep
	box.value.scrollTop = keep * hourHeight.value
	placedAt = box.value.scrollTop
	measureView()
}

function measureView() {
	const height = box.value.clientHeight - headHeight.value
	const from = (box.value.scrollTop / hourHeight.value) * 60
	view.value = { from, to: from + (height / hourHeight.value) * 60 }
}

function onScroll() {
	if (Math.abs(box.value.scrollTop - placedAt) > 1) topHour = box.value.scrollTop / hourHeight.value
	measureView()
}

/** The nearest appointment fully above and below the hours in view, as the minute to scroll to. */
const hidden = computed(() => {
	const all = Object.values(boxes.value).flat()
	const above = all.filter((place) => place.bottom <= view.value.from + 1).map((place) => place.top)
	const below = all.filter((place) => place.top >= view.value.to - 1).map((place) => place.bottom)
	return { above: above.length ? Math.max(...above) : null, below: below.length ? Math.min(...below) : null }
})

function scrollTo(minute) {
	const height = view.value.to - view.value.from
	const from = minute < view.value.from ? minute - 15 : minute + 15 - height
	box.value.scrollTo({ top: toPixels(from), behavior: "smooth" })
}

// --- pointing at times (#2483) ---------------------------------------------------------------------

const AUTO_SCROLL_EDGE = 24 // pixels at the upper and lower end of the hours
const AUTO_SCROLL_STEP = 6
let last = null // the latest pointer event of a drag
let frame = 0

const movable = (item) => props.editable && item.entry.read_only === null && item.entry.state !== "asking"

function pointAt({ clientX, clientY }) {
	const area = hours.value.getBoundingClientRect()
	const left = hours.value.firstElementChild.offsetWidth
	const index = Math.floor(((clientX - area.left - left) / (area.width - left)) * props.days.length)
	return {
		index: Math.min(props.days.length - 1, Math.max(0, index)),
		minute: ((clientY - area.top) / hourHeight.value) * 60,
	}
}

function pickAt(event) {
	if (!props.editable) return
	const { index, minute } = pointAt(event)
	emit("pick", clickRange(props.days[index], minute))
}

/** The mouse went down: on one of my appointments, on its lower edge, or on free time. Fingers scroll. */
function press(event) {
	if (!props.editable || event.button !== 0 || event.pointerType === "touch") return
	const entry = event.target.closest("[data-entry]")
	const item = entry && props.items.find((other) => other.entry.id === entry.dataset.entry)
	const onFreeTime = event.target.parentElement === hours.value && event.target !== hours.value.firstElementChild
	if (entry ? !item || !movable(item) : !onFreeTime) return
	drag.value = {
		kind: !item ? "new" : event.target.closest("[data-resize]") ? "resize" : "move",
		item: item || { entry: { id: "", title: "", state: "draft" }, allDay: false, color: "var(--chart-series-1)", person: "" },
		from: { ...pointAt(event), x: event.clientX, y: event.clientY },
		moving: false,
		span: null,
	}
	window.addEventListener("pointermove", onMove)
	window.addEventListener("pointerup", drop)
	window.addEventListener("pointercancel", giveUp)
	window.addEventListener("keydown", onKeydown, true)
}

function onMove(event) {
	const { from, moving } = drag.value
	last = event
	if (!moving && Math.hypot(event.clientX - from.x, event.clientY - from.y) < THRESHOLD) return
	drag.value.moving = true
	place()
	if (!frame) frame = requestAnimationFrame(autoScroll)
}

function place() {
	const { kind, item, from } = drag.value
	const to = pointAt(last)
	const day = props.days[kind === "new" ? from.index : to.index]
	drag.value.span = {
		new: () => dragRange(day, from.minute, to.minute),
		resize: () => resized(item, day, to.minute),
		// bars above the hours only change their day
		move: () => moved(item, to.index - from.index, isBar(item) ? 0 : to.minute - from.minute),
	}[kind]()
}

function autoScroll() {
	frame = 0
	if (!drag.value?.moving || isBar(drag.value.item)) return
	const area = box.value.getBoundingClientRect()
	const up = last.clientY < area.top + headHeight.value + AUTO_SCROLL_EDGE
	const down = last.clientY > area.bottom - AUTO_SCROLL_EDGE
	if (up || down) {
		box.value.scrollTop += up ? -AUTO_SCROLL_STEP : AUTO_SCROLL_STEP
		place()
	}
	frame = requestAnimationFrame(autoScroll)
}

function drop() {
	const { kind, item, span, moving } = drag.value
	giveUp()
	if (!moving) return
	// the click that follows would open what was dropped
	const swallow = (event) => event.stopPropagation()
	window.addEventListener("click", swallow, { capture: true, once: true })
	setTimeout(() => window.removeEventListener("click", swallow, { capture: true }))
	if (+span.start === +item.start && +span.end === +item.end) return
	if (kind === "new" || item.entry.id === DRAFT_ID) emit("pick", { ...span, allDay: item.allDay })
	else emit("move", item, span)
}

function giveUp() {
	drag.value = null
	last = null
	cancelAnimationFrame(frame)
	frame = 0
	window.removeEventListener("pointermove", onMove)
	window.removeEventListener("pointerup", drop)
	window.removeEventListener("pointercancel", giveUp)
	window.removeEventListener("keydown", onKeydown, true)
}

function onKeydown(event) {
	if (event.key !== "Escape" || !drag.value.moving) return
	event.preventDefault()
	event.stopPropagation()
	giveUp()
}

// Opening the details can make the box smaller: keep the chosen appointment in sight.
watch(
	() => props.selected,
	async (id) => {
		if (!id) return
		await nextTick()
		await fit()
		hours.value?.querySelector('[aria-expanded="true"]')?.scrollIntoView({ block: "nearest" })
	}
)

onMounted(() => {
	observer = new ResizeObserver(fit)
	observer.observe(box.value)
	observer.observe(head.value)
	fit()
})
onBeforeUnmount(() => {
	observer?.disconnect()
	giveUp()
})
</script>
