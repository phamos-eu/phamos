<template>
	<!-- Start and go-live as weeks (#2379): the first click is the start week, the second the go-live week.
	     A module that goes live at another time is picked in the same calendar. Stored as Mondays. -->
	<div class="flex flex-col gap-4">
		<div class="flex flex-wrap items-center gap-2">
			<Button size="md" @click="$emit('soon')">{{ __("As soon as possible") }}</Button>
			<Button size="md" @click="$emit('unknown')">{{ __("Don't know yet") }}</Button>
		</div>

		<p class="rounded border border-outline-gray-2 bg-surface-gray-1 px-3 py-2 text-sm text-ink-gray-8" aria-live="polite">
			<template v-if="picking">
				{{ __("Choose the week {0} should be live.", [picking.title]) }}
				<button type="button" class="ml-2 underline" @click="picking = null">{{ __("Cancel") }}</button>
			</template>
			<template v-else-if="!start">{{ __("Choose the week you want to start.") }}</template>
			<template v-else-if="!goLive">{{ __("Now choose the week you want to be live.") }}</template>
			<template v-else>{{ __("About {0} weeks from start to go-live.", [weeksBetween(start, goLive)]) }}</template>
		</p>

		<WeekCalendar
			:start="picking ? picking.week : mondayIso(start)"
			:end="picking ? '' : mondayIso(goLive)"
			:marks="marks"
			:today="today"
			@pick="onPick"
			@clear="picking ? (picking = null) : $emit('range', { start: '', goLive: '' })"
		/>

		<dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-base">
			<dt class="text-ink-gray-6">{{ __("Project start") }}</dt>
			<dd class="text-ink-gray-9">{{ start ? weekText(start) : "–" }}</dd>
			<dt class="text-ink-gray-6">{{ __("Live by") }}</dt>
			<dd class="text-ink-gray-9">{{ goLive ? weekText(goLive) : "–" }}</dd>
		</dl>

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
	</div>
</template>

<script setup>
import Button from "frappe-ui/src/components/Button/Button.vue"
import { computed, ref } from "vue"
import { __ } from "../utils/i18n.js"
import WeekCalendar from "./WeekCalendar.vue"
import { fromIso, isoWeek, mondayIso, pickWeek, weeksBetween } from "./weeks.js"

const props = defineProps({
	start: { type: String, default: "" },
	goLive: { type: String, default: "" },
	// [{module, title, go_live_date}]
	modules: { type: Array, default: () => [] },
	// [{date, label}]: the visitor's special dates, marked in the calendar
	specialDates: { type: Array, default: () => [] },
	today: { type: Date, default: () => new Date() },
})
const emit = defineEmits(["range", "module", "soon", "unknown"])

// the module whose go-live week is being picked: {module, title, week}
const picking = ref(null)
const locale = (typeof document !== "undefined" && document.documentElement.lang) || undefined
const marks = computed(() => props.specialDates.filter((d) => d && d.date))

function onPick(monday) {
	if (picking.value) {
		emit("module", picking.value.module, monday)
		picking.value = null
		return
	}
	emit("range", pickWeek({ start: mondayIso(props.start), goLive: mondayIso(props.goLive) }, monday))
}

/** "Week 3 (from 11 Jan 2027)" */
function weekText(value) {
	const date = fromIso(mondayIso(value))
	if (!date) return value
	const from = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric" }).format(date)
	return __("Week {0} (from {1})", [isoWeek(date).week, from])
}
</script>
