<template>
	<!-- Start and go-live as weeks (#2379). One list of everything that has a date, next to a calendar that stays in
	     view and marks all of them (#2615): a row chooses what the next click in the calendar sets.
	     On a phone the calendar stays at the top and the list scrolls below it. Stored as Mondays. -->
	<div class="date-colors flex flex-col gap-6">
		<div class="flex flex-col gap-4 lg:grid lg:grid-cols-[18rem_minmax(0,1fr)] lg:items-start lg:gap-6">
			<div class="flex flex-col gap-4">
				<div class="flex flex-wrap items-center gap-2">
					<Button size="md" @click="$emit('soon')">{{ __("As soon as possible") }}</Button>
					<Button size="md" @click="$emit('unknown')">{{ __("Don't know yet") }}</Button>
				</div>
				<div class="flex flex-col gap-2" role="radiogroup" :aria-label="__('What the next click sets')">
					<template v-for="(row, i) in rows" :key="row.key">
						<h2 v-if="i === 2" class="mt-2 text-base font-semibold text-ink-gray-8">{{ __("Should a module go live at another time?") }}</h2>
						<div
							class="flex items-center rounded-lg border"
							:class="activeKey === row.key ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2 bg-surface-white hover:bg-surface-gray-1'"
						>
							<button
								type="button"
								role="radio"
								class="flex min-w-0 flex-1 items-center gap-3 px-3 py-2 text-left"
								:aria-checked="activeKey === row.key"
								@click="target = row.key"
							>
								<DateDot v-if="row.monday" :color="row.color" aria-hidden="true" />
								<!-- no date of its own yet -->
								<span v-else class="h-2.5 w-2.5 shrink-0 rounded-full border border-outline-gray-4" aria-hidden="true" />
								<span class="flex min-w-0 flex-col">
									<span class="text-base font-medium text-ink-gray-9">{{ row.label }}</span>
									<span class="text-sm text-ink-gray-6">{{ row.monday ? weekText(row) : row.empty }}</span>
								</span>
							</button>
							<button
								v-if="row.module && row.monday"
								type="button"
								class="mr-1 flex h-8 w-8 shrink-0 items-center justify-center rounded text-ink-gray-6 hover:bg-surface-gray-3"
								:title="__('Together with the system')"
								:aria-label="`${row.label}: ${__('Together with the system')}`"
								@click="$emit('module', row.module, '')"
							>
								<FeatherIcon name="x" class="h-4 w-4" />
							</button>
						</div>
					</template>
				</div>
			</div>

			<!-- Below the page's header. Not on a screen too low for it, such as a phone held sideways. -->
			<div class="z-[1] order-first flex flex-col gap-3 bg-surface-gray-1 pb-2 lg:order-none [@media(min-height:36rem)]:sticky [@media(min-height:36rem)]:top-[4.25rem]">
				<!-- plain text: with a frame it looked like a field to type in -->
				<p class="text-base font-medium text-ink-gray-8 lg:flex lg:min-h-8 lg:items-center" aria-live="polite">{{ hint }}</p>
				<WeekCalendar
					:start="mondayIso(start)"
					:end="mondayIso(goLive)"
					:dates="rows"
					:active="activeKey"
					:marks="marks"
					:today="today"
					@pick="onPick"
					@clear="onClear"
				/>
			</div>
		</div>

		<!-- Staff describing an Implementation (#2571): with every date, colleagues can estimate the project. -->
		<section v-if="wentLive && wentLive.length" class="flex max-w-3xl flex-col gap-2">
			<h2 class="text-base font-semibold text-ink-gray-8">{{ __("When did each module really go live?") }}</h2>
			<p class="text-sm text-ink-gray-6">{{ __("Only for a project that is live. With the date of every module, colleagues can estimate it.") }}</p>
			<ul class="flex flex-col divide-y divide-outline-gray-2 rounded-lg border border-outline-gray-2 bg-surface-white">
				<li v-for="row in wentLive" :key="row.module" class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 py-2">
					<span class="font-medium text-ink-gray-9">{{ row.title }}</span>
					<input
						type="date"
						class="form-input w-full max-w-[12rem] rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
						:value="row.went_live_on"
						:max="todayIso"
						:aria-label="__('Went live on: {0}', [row.title])"
						@change="$emit('went-live', row.module, $event.target.value)"
					/>
				</li>
			</ul>
		</section>
	</div>
</template>

<script setup>
import Button from "frappe-ui/src/components/Button/Button.vue"
import FeatherIcon from "frappe-ui/src/components/FeatherIcon.vue"
import { computed, ref, watch } from "vue"
import { __ } from "../utils/i18n.js"
import DateDot from "./DateDot.vue"
import WeekCalendar from "./WeekCalendar.vue"
import { fromIso, isoWeek, keepColors, mondayIso, nextTarget, pickWeek, weeksBetween } from "./weeks.js"

const props = defineProps({
	start: { type: String, default: "" },
	goLive: { type: String, default: "" },
	// [{module, title, go_live_date}]
	modules: { type: Array, default: () => [] },
	// [{module, title, went_live_on}] when staff describe an Implementation, else null
	wentLive: { type: Array, default: null },
	// [{date, label}]: the visitor's special dates, marked in the calendar
	specialDates: { type: Array, default: () => [] },
	today: { type: Date, default: () => new Date() },
})
const emit = defineEmits(["range", "module", "soon", "unknown", "went-live"])

// the local day, as the date field shows it
const todayIso = computed(() => [props.today.getFullYear(), props.today.getMonth() + 1, props.today.getDate()].map((n) => String(n).padStart(2, "0")).join("-"))

const locale = (typeof document !== "undefined" && document.documentElement.lang) || undefined
const marks = computed(() => props.specialDates.filter((d) => d && d.date))

// The colours of the modules that have a date of their own; each keeps its colour as long as it has a date.
const colors = ref(new Map())
watch(
	() => props.modules.filter((row) => row.go_live_date).map((row) => row.module),
	(dated) => (colors.value = keepColors(colors.value, dated)),
	{ immediate: true }
)

// Everything that has a date. Start and go-live have no colour: they are the system, the modules stand out from it.
const rows = computed(() =>
	[
		{ key: "start", label: __("Project start"), monday: mondayIso(props.start), color: null, empty: __("Not chosen yet") },
		{ key: "goLive", label: __("Live by"), monday: mondayIso(props.goLive), color: null, empty: __("Not chosen yet") },
		...props.modules.map((row) => ({
			key: `module:${row.module}`,
			module: row.module,
			label: row.title,
			monday: mondayIso(row.go_live_date),
			color: colors.value.get(row.module) ?? 0,
			empty: __("Together with the system"),
		})),
	]
)

// the row the visitor chose; null: the start first, then the go-live
const target = ref(null)
const activeRow = computed(
	() => rows.value.find((row) => row.key === target.value) || rows.value.find((row) => row.key === nextTarget({ start: props.start }))
)
const activeKey = computed(() => activeRow.value.key)

const hint = computed(() => {
	if (activeRow.value.module) return __("Choose the week {0} should be live.", [activeRow.value.label])
	if (activeKey.value === "start") return __("Click the week you want to start.")
	if (!props.goLive) return __("Now click the week you want to be live.")
	return `${__("About {0} weeks from start to go-live.", [weeksBetween(props.start, props.goLive)])} ${__("Click a week to move the go-live.")}`
})

/** The row stays chosen, so a wrong click is put right with the next one. Only a first start leads on to the go-live. */
function onPick(monday) {
	const row = activeRow.value
	if (row.module) return emit("module", row.module, monday)
	if (row.key === "start" && !props.goLive) target.value = null
	emit("range", pickWeek({ start: mondayIso(props.start), goLive: mondayIso(props.goLive) }, monday, row.key))
}

/** Esc in the calendar takes back the date of the chosen row. */
function onClear() {
	const row = activeRow.value
	if (row.module) return emit("module", row.module, "")
	emit("range", { start: row.key === "start" ? "" : props.start, goLive: row.key === "goLive" ? "" : props.goLive })
}

/** Keys 1–9 choose a row, counted from the top. */
function choose(index) {
	if (rows.value[index]) target.value = rows.value[index].key
}
defineExpose({ choose })

/** "Week 3 (from 11 Jan 2027)". The year only on the first date of the list and where it differs from the date above (#2615). */
function weekText(row) {
	const dated = rows.value.filter((other) => other.monday)
	const above = dated[dated.findIndex((other) => other.key === row.key) - 1]
	const withYear = above?.monday.slice(0, 4) !== row.monday.slice(0, 4)
	const date = fromIso(row.monday)
	const from = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", ...(withYear && { year: "numeric" }) }).format(date)
	return __("Week {0} (from {1})", [isoWeek(date).week, from])
}
</script>

<style>
/* Eight colours that stay apart next to each other, also for colour-blind people; the dark ones are the same hues. */
.date-colors {
	--date-1: #257de0;
	--date-2: #f47230;
	--date-3: #00b894;
	--date-4: #f2a600;
	--date-5: #ee7fac;
	--date-6: #008a17;
	--date-7: #6a4ce2;
	--date-8: #ec4647;
}
html[data-theme="dark"] .date-colors {
	--date-1: #338ced;
	--date-2: #e76624;
	--date-3: #00a888;
	--date-4: #d28e05;
	--date-5: #e24d8b;
	--date-6: #0aac23;
	--date-7: #9887ef;
	--date-8: #eb6263;
}
</style>
