<template>
	<!-- Start and go-live as weeks (#2379): the first click is the start week, the second the go-live week;
	     either can be changed again by choosing it above the calendar.
	     A module that goes live at another time is picked in the same calendar. Stored as Mondays. -->
	<div class="flex flex-col gap-4">
		<div class="flex flex-wrap items-center gap-2">
			<Button size="md" @click="$emit('soon')">{{ __("As soon as possible") }}</Button>
			<Button size="md" @click="$emit('unknown')">{{ __("Don't know yet") }}</Button>
		</div>

		<!-- What the next click sets: the start, the go-live, or a module's go-live. Either of the two can be chosen
		     here to change it again; without a choice the start comes first, then the go-live. -->
		<div v-if="!picking" class="grid gap-2 sm:grid-cols-2" role="radiogroup" :aria-label="__('What the next click sets')">
			<button
				v-for="part in parts"
				:key="part.target"
				type="button"
				role="radio"
				class="flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-left"
				:class="activeTarget === part.target ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2 bg-surface-white hover:bg-surface-gray-1'"
				:aria-checked="activeTarget === part.target"
				@click="target = part.target"
			>
				<span class="flex flex-col">
					<span class="text-sm text-ink-gray-6">{{ part.label }}</span>
					<span class="text-base font-medium text-ink-gray-9">{{ part.value ? weekText(part.value) : __("Not chosen yet") }}</span>
				</span>
				<span v-if="activeTarget === part.target" class="text-xs text-ink-gray-6">{{ __("Next click") }}</span>
			</button>
		</div>
		<p class="rounded border border-outline-gray-2 bg-surface-gray-1 px-3 py-2 text-sm text-ink-gray-8" aria-live="polite">
			<template v-if="picking">
				{{ __("Choose the week {0} should be live.", [picking.title]) }}
				<button type="button" class="ml-2 underline" @click="picking = null">{{ __("Cancel") }}</button>
			</template>
			<template v-else-if="activeTarget === 'start'">{{ __("Click the week you want to start.") }}</template>
			<template v-else-if="!goLive">{{ __("Now click the week you want to be live.") }}</template>
			<template v-else>
				{{ __("About {0} weeks from start to go-live.", [weeksBetween(start, goLive)]) }}
				{{ __("Click a week to move the go-live, or choose Project start above to move the start.") }}
			</template>
		</p>

		<WeekCalendar
			:start="picking ? picking.week : mondayIso(start)"
			:end="picking ? '' : mondayIso(goLive)"
			:marks="marks"
			:today="today"
			@pick="onPick"
			@clear="picking ? (picking = null) : $emit('range', { start: '', goLive: '' })"
		/>

		<section v-if="modules.length" class="flex flex-col gap-2">
			<h2 class="text-base font-semibold text-ink-gray-8">{{ __("Should a module go live at another time?") }}</h2>
			<ul class="flex flex-col divide-y divide-outline-gray-2 rounded-lg border border-outline-gray-2 bg-surface-white">
				<li v-for="row in modules" :key="row.module" class="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
					<span class="font-medium text-ink-gray-9">{{ row.title }}</span>
					<span class="text-sm text-ink-gray-6">{{ row.go_live_date ? weekText(row.go_live_date) : __("Together with the system") }}</span>
					<div class="flex-1" />
					<Button size="sm" @click="picking = { module: row.module, title: row.title, week: mondayIso(row.go_live_date) }">
						{{ __("Pick in calendar") }}
					</Button>
					<Button v-if="row.go_live_date" size="sm" @click="$emit('module', row.module, '')">{{ __("Together with the system") }}</Button>
				</li>
			</ul>
		</section>

		<!-- Staff describing an Implementation (#2571): with every date, colleagues can estimate the project. -->
		<section v-if="wentLive && wentLive.length" class="flex flex-col gap-2">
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
import { computed, ref } from "vue"
import { __ } from "../utils/i18n.js"
import WeekCalendar from "./WeekCalendar.vue"
import { fromIso, isoWeek, mondayIso, nextTarget, pickWeek, weeksBetween } from "./weeks.js"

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

// the module whose go-live week is being picked: {module, title, week}
const picking = ref(null)
// "start" or "goLive" once the visitor chose which to change; null: the start first, then the go-live
const target = ref(null)
const activeTarget = computed(() => target.value || nextTarget({ start: props.start }))
const parts = computed(() => [
	{ target: "start", label: __("Project start"), value: props.start },
	{ target: "goLive", label: __("Live by"), value: props.goLive },
])
const locale = (typeof document !== "undefined" && document.documentElement.lang) || undefined
const marks = computed(() => props.specialDates.filter((d) => d && d.date))

function onPick(monday) {
	if (picking.value) {
		emit("module", picking.value.module, monday)
		picking.value = null
		return
	}
	emit("range", pickWeek({ start: mondayIso(props.start), goLive: mondayIso(props.goLive) }, monday, activeTarget.value))
	// one change at a time: afterwards the next click follows the usual order again
	target.value = null
}

/** "Week 3 (from 11 Jan 2027)" */
function weekText(value) {
	const date = fromIso(mondayIso(value))
	if (!date) return value
	const from = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric" }).format(date)
	return __("Week {0} (from {1})", [isoWeek(date).week, from])
}
</script>
