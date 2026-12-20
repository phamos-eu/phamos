<template>
	<!--
		Gantt spaces (spike): open Tasks as bars on a time axis inside the space, four weeks back and
		twelve ahead, with a line for today. As many rows as fit; the rest is counted below. Click a
		bar to open the Task in the Desk in a new tab.
	-->
	<div v-if="!editing" class="pointer-events-none absolute inset-0" data-testid="gantt-layer">
		<div v-for="area in gantts" :key="area.name" class="gantt absolute" :style="boxStyle(area)">
			<template v-if="data[area.name]">
				<div class="gantt__axis">
					<span v-for="m in months(area)" :key="m.key" class="gantt__month" :style="{ left: `${m.left}%` }">{{ m.label }}</span>
				</div>
				<div class="gantt__body">
					<span v-for="m in months(area)" :key="`l-${m.key}`" class="gantt__gridline" :style="{ left: `${m.left}%` }" />
					<span class="gantt__today" :style="{ left: `${todayLeft(area)}%` }" :title="__('Today')" />
					<a
						v-for="(task, row) in shown(area)"
						:key="task.name"
						:href="`/app/task/${encodeURIComponent(task.name)}`"
						target="_blank"
						rel="noopener"
						class="gantt__bar pointer-events-auto"
						:class="{ 'gantt__bar--cut-start': cutStart(area, task), 'gantt__bar--cut-end': cutEnd(area, task), 'gantt__bar--narrow': narrow(area, task) }"
						:style="barStyle(area, task, row)"
						:title="barTitle(task)"
						data-no-pan
						data-testid="gantt-bar"
						@pointerdown.stop
						@click.stop
					>
						<span class="gantt__progress" :style="{ width: `${task.progress || 0}%` }" />
						<span class="gantt__label">
							<span v-if="cutStart(area, task)" class="gantt__since">{{ __("since {0}", [shortDate(task.exp_start_date)]) }}</span>
							{{ task.subject }}
						</span>
					</a>
					<span v-if="hidden(area)" class="gantt__more">{{ __("+{0} more", [hidden(area)]) }}</span>
				</div>
			</template>
		</div>
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, watch } from "vue"
import { call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"

const props = defineProps({
	areas: { type: Array, default: () => [] },
	tile: { type: Number, default: 0 },
	editing: { type: Boolean, default: false },
})

const API = "phamos.api.ophice_board"
const REFRESH_MS = 30000
const DAY = 86400000
// Space for the title (AreaLayer draws it) and the month axis, in px.
const TITLE_PX = 24
const AXIS_PX = 16
const GAP_PX = 3
const HUES = { Open: 215, Working: 30, "Pending Review": 175, Overdue: 0 }

const gantts = computed(() => props.areas.filter((a) => a.kind === "Gantt"))
const data = reactive({})

async function load() {
	for (const area of gantts.value) {
		try {
			data[area.name] = await call(`${API}.get_gantt`, { area: area.name })
		} catch {
			// A chart that fails stays empty; the others still load.
		}
	}
}

const day = (iso) => Date.parse(`${iso}T00:00:00Z`)

function span(area) {
	const d = data[area.name]
	return { from: day(d.start), to: day(d.end) + DAY }
}

function pct(area, ms) {
	const { from, to } = span(area)
	return Math.min(100, Math.max(0, ((ms - from) / (to - from)) * 100))
}

function rowHeight() {
	return Math.max(12, Math.min(props.tile * 0.55, 22))
}

// How many rows fit under the title and the axis; one less when some are left over.
function capacity(area) {
	const body = area.height * props.tile - TITLE_PX - AXIS_PX - 6
	return Math.max(0, Math.floor(body / (rowHeight() + GAP_PX)))
}

function shown(area) {
	const tasks = data[area.name]?.tasks || []
	const fit = capacity(area)
	return tasks.length > fit ? tasks.slice(0, Math.max(0, fit - 1)) : tasks
}

function hidden(area) {
	const d = data[area.name]
	return (d?.tasks.length || 0) - shown(area).length + (d?.more || 0)
}

function months(area) {
	const { from, to } = span(area)
	const out = []
	const d = new Date(from)
	d.setUTCDate(1)
	d.setUTCMonth(d.getUTCMonth() + 1)
	while (d.getTime() < to) {
		out.push({
			key: d.toISOString().slice(0, 7),
			left: pct(area, d.getTime()),
			label: d.toLocaleDateString(undefined, { month: "short", timeZone: "UTC" }),
		})
		d.setUTCMonth(d.getUTCMonth() + 1)
	}
	return out
}

function todayLeft(area) {
	return pct(area, day(data[area.name].today) + DAY / 2)
}

function boxStyle(area) {
	const t = props.tile
	return {
		left: `${area.x * t}px`,
		top: `${area.y * t}px`,
		width: `${area.width * t}px`,
		height: `${area.height * t}px`,
		"--title": `${TITLE_PX}px`,
		"--axis": `${AXIS_PX}px`,
	}
}

function barStyle(area, task, row) {
	const left = pct(area, day(task.exp_start_date))
	const right = pct(area, day(task.exp_end_date) + DAY)
	const h = rowHeight()
	return {
		left: `${left}%`,
		width: `max(6px, ${right - left}%)`,
		top: `${row * (h + GAP_PX)}px`,
		height: `${h}px`,
		fontSize: `${Math.max(10, Math.min(h * 0.6, 12))}px`,
		"--hue": HUES[task.status] ?? 265,
	}
}

// A bar that starts before the window or ends after it is cut by the window's edge: it fades out
// there and says when it really started.
function cutStart(area, task) {
	return task.exp_start_date < data[area.name].start
}

function cutEnd(area, task) {
	return task.exp_end_date > data[area.name].end
}

// Too short for its name: the name goes beside the bar, on the right.
const NARROW_PX = 90
function narrow(area, task) {
	const left = pct(area, day(task.exp_start_date))
	const right = pct(area, day(task.exp_end_date) + DAY)
	return ((right - left) / 100) * (area.width * props.tile - 12) < NARROW_PX
}

function shortDate(iso) {
	return new Date(day(iso)).toLocaleDateString(undefined, { day: "numeric", month: "short", timeZone: "UTC" })
}

function barTitle(task) {
	const parts = [task.subject, `${task.exp_start_date} → ${task.exp_end_date}`, __(task.status)]
	if (task.project) parts.push(task.project)
	if (task.progress) parts.push(`${Math.round(task.progress)} %`)
	return parts.join(" · ")
}

let timer = null
onMounted(() => {
	load()
	timer = setInterval(load, REFRESH_MS)
})
onBeforeUnmount(() => clearInterval(timer))
watch(() => gantts.value.map((a) => a.name).join(), load)
</script>

<style scoped>
.gantt {
	padding: var(--title) 6px 6px;
}
.gantt__axis {
	position: relative;
	height: var(--axis);
	border-bottom: 1px solid rgb(0 0 0 / 0.15);
}
.gantt__month {
	position: absolute;
	bottom: 2px;
	transform: translateX(3px);
	font-size: 10px;
	font-weight: 500;
	color: var(--ink-gray-6, #666);
	white-space: nowrap;
}
.gantt__body {
	position: relative;
	height: calc(100% - var(--axis));
	padding-top: 4px;
}
.gantt__gridline {
	position: absolute;
	top: 0;
	bottom: 0;
	border-left: 1px dashed rgb(0 0 0 / 0.12);
}
.gantt__today {
	position: absolute;
	top: -4px;
	bottom: 0;
	border-left: 2px solid hsl(0 70% 55%);
	z-index: 1;
}
.gantt__bar {
	position: absolute;
	margin-top: 4px;
	display: flex;
	align-items: center;
	overflow: hidden;
	border-radius: 4px;
	background: hsl(var(--hue) 70% 92%);
	border: 1px solid hsl(var(--hue) 60% 55%);
	color: hsl(var(--hue) 60% 22%);
	text-decoration: none;
}
.gantt__bar:hover {
	border-color: hsl(var(--hue) 60% 38%);
	z-index: 2;
}
.gantt__bar--cut-start {
	border-left: none;
	border-top-left-radius: 0;
	border-bottom-left-radius: 0;
	-webkit-mask-image: linear-gradient(to right, transparent, #000 14px);
	mask-image: linear-gradient(to right, transparent, #000 14px);
}
.gantt__bar--cut-end {
	border-right: none;
	border-top-right-radius: 0;
	border-bottom-right-radius: 0;
	-webkit-mask-image: linear-gradient(to left, transparent, #000 14px);
	mask-image: linear-gradient(to left, transparent, #000 14px);
}
.gantt__bar--cut-start.gantt__bar--cut-end {
	-webkit-mask-image: linear-gradient(to right, transparent, #000 14px, #000 calc(100% - 14px), transparent);
	mask-image: linear-gradient(to right, transparent, #000 14px, #000 calc(100% - 14px), transparent);
}
.gantt__bar--cut-start .gantt__label {
	padding-left: 12px;
}
.gantt__bar--narrow {
	overflow: visible;
	-webkit-mask-image: none;
	mask-image: none;
}
.gantt__bar--narrow .gantt__label {
	position: absolute;
	left: 100%;
	padding-left: 4px;
	overflow: visible;
	text-shadow: 0 0 3px rgb(255 255 255 / 0.9);
}
.gantt__bar--narrow .gantt__progress {
	border-radius: inherit;
}
.gantt__since {
	margin-right: 4px;
	font-weight: 600;
	opacity: 0.75;
}
.gantt__progress {
	position: absolute;
	inset: 0 auto 0 0;
	background: hsl(var(--hue) 70% 80%);
}
.gantt__label {
	position: relative;
	padding: 0 4px;
	white-space: nowrap;
	overflow: hidden;
	text-overflow: ellipsis;
}
.gantt__more {
	position: absolute;
	right: 2px;
	bottom: 0;
	font-size: 10px;
	color: var(--ink-gray-6, #666);
}
</style>
