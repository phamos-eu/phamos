<template>
	<!-- All issues of a chapter and the closed ones over time (#2554). Pointer or arrow keys read a
	     single day; the same figures are in the table below the chart. -->
	<figure class="min-w-0">
		<figcaption class="mb-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-gray-6">
			<span v-for="s in series" :key="s.key" class="inline-flex items-center gap-1.5">
				<i class="inline-block h-0.5 w-4 rounded" :style="{ background: s.color }" />{{ s.label }}
			</span>
		</figcaption>
		<div ref="host" class="relative" @pointermove="onMove" @pointerleave="day = null">
			<svg
				:width="width"
				:height="HEIGHT"
				class="block rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-outline-gray-4"
				tabindex="0"
				role="img"
				:aria-label="summary"
				@keydown.left.prevent="step(-1)"
				@keydown.right.prevent="step(1)"
				@blur="day = null"
			>
				<g v-for="tick in chart.yTicks" :key="tick.count">
					<line :x1="BOX.left" :x2="width - BOX.right" :y1="tick.y" :y2="tick.y" :stroke="tick.count ? 'var(--outline-gray-1)' : 'var(--outline-gray-3)'" />
					<text :x="BOX.left - 6" :y="tick.y + 3.5" text-anchor="end" class="axis">{{ tick.count }}</text>
				</g>
				<text v-for="(tick, i) in chart.xTicks" :key="tick.date" :x="tick.x" :y="HEIGHT - 4" :text-anchor="i === 0 ? 'start' : i === chart.xTicks.length - 1 ? 'end' : 'middle'" class="axis">
					{{ formatDay(tick.date) }}
				</text>
				<g v-if="data.since">
					<line :x1="chart.x(data.since.date)" :x2="chart.x(data.since.date)" :y1="BOX.top - 4" :y2="HEIGHT - BOX.bottom" stroke="var(--ink-gray-5)" stroke-width="1.5" stroke-dasharray="6 4" />
					<text :x="chart.x(data.since.date) + (markerLeft ? -5 : 5)" :y="BOX.top - 8" :text-anchor="markerLeft ? 'end' : 'start'" class="axis">{{ markerLabel }}</text>
				</g>
				<path v-for="s in series" :key="s.key" :d="chart[s.key]" fill="none" :stroke="s.color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
				<line v-if="day" :x1="chart.x(day)" :x2="chart.x(day)" :y1="BOX.top" :y2="HEIGHT - BOX.bottom" stroke="var(--outline-gray-4)" />
				<circle v-for="s in series" :key="s.key" :cx="chart.x(shownDay)" :cy="chart.y(shown[s.key])" r="4" :fill="s.color" stroke="var(--surface-white)" stroke-width="2" />
				<template v-if="!day">
					<text v-for="s in endLabels" :key="s.key" :x="width - BOX.right + 8" :y="s.y + 4" class="end">{{ shown[s.key] }}</text>
				</template>
			</svg>
			<div
				v-if="day"
				class="pointer-events-none absolute top-6 z-10 whitespace-nowrap rounded border border-outline-gray-2 bg-surface-white px-2 py-1.5 text-xs shadow-md"
				:style="chart.x(day) > width / 2 ? { right: `${width - chart.x(day) + 10}px` } : { left: `${chart.x(day) + 10}px` }"
				role="status"
			>
				<p class="mb-0.5 text-ink-gray-6">{{ formatDate(day) }}</p>
				<p v-for="s in series" :key="s.key" class="flex items-center gap-1.5 text-ink-gray-6">
					<i class="inline-block h-0.5 w-3 rounded" :style="{ background: s.color }" />
					<strong class="font-semibold tabular-nums text-ink-gray-9">{{ shown[s.key] }}</strong>{{ s.label }}
				</p>
			</div>
		</div>
		<details class="mt-1 text-xs text-ink-gray-6">
			<summary class="w-fit cursor-pointer rounded hover:text-ink-gray-9">{{ __("Show as table") }}</summary>
			<div class="mt-1 max-h-48 w-fit overflow-y-auto">
				<table class="tabular-nums">
					<thead class="sticky top-0 bg-surface-white">
						<tr>
							<th scope="col" class="py-0.5 pr-6 text-left font-normal">{{ __("Date") }}</th>
							<th v-for="s in series" :key="s.key" scope="col" class="py-0.5 pl-4 text-right font-normal">{{ s.label }}</th>
						</tr>
					</thead>
					<tbody class="text-ink-gray-8">
						<tr v-for="p in newestFirst" :key="p.date">
							<td class="py-0.5 pr-6">{{ formatDate(p.date) }}</td>
							<td v-for="s in series" :key="s.key" class="py-0.5 pl-4 text-right">{{ p[s.key] }}</td>
						</tr>
					</tbody>
				</table>
			</div>
		</details>
	</figure>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue"
import dayjs from "dayjs"
import { __ } from "@spa/utils/i18n.js"
import { burnUpChart, stateOn, stepDate } from "../utils/burnUp.js"

const props = defineProps({
	/** the answer of get_chapter_burn_up */
	data: { type: Object, required: true },
})

const HEIGHT = 200

// Room for the numbers of the count axis and at the line ends
const digits = computed(() => String(Math.max(0, ...props.data.points.map((p) => p.total)) * 2).length)
const BOX = computed(() => ({ left: 12 + 8 * digits.value, right: 16 + 8 * digits.value, top: 20, bottom: 22 }))

const series = [
	{ key: "total", label: __("All issues"), color: "var(--chart-series-1)" },
	{ key: "closed", label: __("Closed issues"), color: "var(--chart-series-2)" },
]

const host = ref(null)
const width = ref(480)
let observer
onMounted(() => {
	observer = new ResizeObserver(([entry]) => (width.value = Math.max(200, Math.floor(entry.contentRect.width))))
	observer.observe(host.value)
})
onBeforeUnmount(() => observer?.disconnect())

const chart = computed(() => burnUpChart(props.data, { ...BOX.value, width: width.value, height: HEIGHT }))
const newestFirst = computed(() => [...props.data.points].reverse())

// The day being read; null shows today
const day = ref(null)
const shownDay = computed(() => day.value || props.data.today)
const shown = computed(() => stateOn(props.data.points, shownDay.value))

function onMove(event) {
	day.value = chart.value.dateAt(event.clientX - host.value.getBoundingClientRect().left)
}

function step(direction) {
	day.value = stepDate(props.data.points, props.data.today, day.value, direction)
}

// Both counts at the line ends, one when they are the same or too close to read apart
const endLabels = computed(() => {
	const ends = series.map((s) => ({ key: s.key, y: chart.value.y(shown.value[s.key]) }))
	return Math.abs(ends[0].y - ends[1].y) < 12 ? ends.slice(0, 1) : ends
})

const markerLabel = computed(() => (props.data.since.kind === "baseline" ? __("Baseline") : __("Set as planned")))
const markerLeft = computed(() => chart.value.x(props.data.since.date) > width.value - 130)
const summary = computed(() => __("Burn-up: {0} of {1} issues closed. Use the arrow keys to read single days.", [shown.value.closed, shown.value.total]))

function formatDate(value) {
	return dayjs(value).format("D MMM YYYY")
}

// Days over a year apart need the year; the full date is in the tooltip and the table
const overAYear = computed(() => dayjs(props.data.today).diff(chart.value.xTicks[0].date, "day") > 365)
function formatDay(value) {
	return dayjs(value).format(overAYear.value ? "MMM YYYY" : "D MMM")
}
</script>

<style scoped>
.axis {
	font-size: 11px;
	fill: var(--ink-gray-5);
	font-variant-numeric: tabular-nums;
}
.end {
	font-size: 12px;
	font-weight: 600;
	fill: var(--ink-gray-8);
	font-variant-numeric: tabular-nums;
}
</style>
