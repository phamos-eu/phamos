<template>
	<!-- Stage H (#2246): everything on one page, each part with a way back to change it. -->
	<div class="flex flex-col gap-6">
		<!-- Website only (#931): until stage G the rough figures on /pricing are the only numbers. -->
		<p v-if="homeUrl" class="text-base text-ink-gray-7">
			<a href="/pricing" class="underline">{{ __("Rough figures for an implementation are on our pricing page.") }}</a>
		</p>
		<section v-for="part in parts" :key="part.stage" class="flex flex-col gap-2">
			<div class="flex items-baseline justify-between gap-2 border-b border-outline-gray-2 pb-1">
				<h2 class="text-lg font-semibold text-ink-gray-9">{{ part.title }}</h2>
				<button type="button" class="text-sm text-ink-gray-6 underline" @click="$emit('edit', part.stage)">{{ __("Change") }}</button>
			</div>
			<dl class="grid gap-x-4 gap-y-1 text-base sm:grid-cols-[minmax(0,14rem)_1fr]">
				<template v-for="row in part.rows" :key="row.label">
					<dt class="text-ink-gray-5">{{ row.label }}</dt>
					<dd class="whitespace-pre-line text-ink-gray-9">{{ row.value }}</dd>
				</template>
			</dl>
			<p v-if="!part.rows.length" class="text-base text-ink-gray-5">{{ __("Nothing chosen yet") }}</p>
		</section>

		<section v-if="skipped.length" class="flex flex-col gap-2">
			<h2 class="border-b border-outline-gray-2 pb-1 text-lg font-semibold text-ink-gray-9">{{ __("Skipped questions") }}</h2>
			<ul class="flex flex-col gap-1 text-base">
				<li v-for="item in skipped" :key="item.key" class="flex flex-wrap items-baseline justify-between gap-2">
					<span class="text-ink-gray-8">{{ item.question }}</span>
					<span class="flex items-baseline gap-3">
						<span class="text-sm text-ink-gray-5">{{ item.unknown ? __("I don't know") : __("Skipped") }}</span>
						<button type="button" class="text-sm text-ink-gray-6 underline" @click="$emit('goto', item.screen)">{{ __("Answer now") }}</button>
					</span>
				</li>
			</ul>
		</section>
	</div>
</template>

<script setup>
import { computed } from "vue"
import { __ } from "../utils/i18n.js"
import { fromIso, isoWeek, mondayIso } from "./weeks.js"

const props = defineProps({
	answers: { type: Object, required: true },
	catalog: { type: Object, required: true },
	screens: { type: Array, required: true },
	stages: { type: Array, required: true },
	lang: { type: String, default: "en" },
	// Set on the website, empty in the cockpit.
	homeUrl: { type: String, default: "" },
})
defineEmits(["edit", "goto"])

const screenById = computed(() => Object.fromEntries(props.screens.map((s) => [s.id, s])))
const stageTitle = (id) => props.stages.find((s) => s.id === id)?.title || id

function optionLabel(screenId, value) {
	return screenById.value[screenId]?.options?.find((o) => o.value === value)?.label || value
}

function formatDate(value) {
	if (!value) return ""
	try {
		return new Intl.DateTimeFormat(props.lang, { dateStyle: "long" }).format(new Date(`${value}T12:00:00`))
	} catch (e) {
		return value
	}
}

/** A start or go-live as its week (#2379): "Week 3 (from 11 January 2027)". */
function formatWeek(value) {
	const monday = fromIso(mondayIso(value))
	return monday ? __("Week {0} (from {1})", [isoWeek(monday).week, formatDate(mondayIso(value))]) : ""
}

function itemName(source, name) {
	return (props.catalog[source] || []).find((i) => i.name === name)?.item_name || name
}

/** The chosen modules (or apps) as one row, one per line, each with its felt depth "7/10" (#2381). */
function moduleRows(apps) {
	const entries = Object.fromEntries((props.catalog.modules || []).map((m) => [m.name, m]))
	const names = props.answers.modules
		.filter((row) => (entries[row.module]?.kind === "ERPNext module") !== apps)
		.map((row) => `${entries[row.module]?.title || row.module}: ${row.felt_depth}/10`)
	return names.length ? [{ label: apps ? __("Add-ons and apps") : __("Modules"), value: names.join("\n") }] : []
}

function moduleGoLive() {
	const titles = Object.fromEntries((props.catalog.modules || []).map((m) => [m.name, m.title]))
	return props.answers.modules
		.filter((r) => r.go_live_date)
		.map((r) => `${titles[r.module] || r.module}: ${formatWeek(r.go_live_date)}`)
		.join("\n")
}

function specialDates() {
	const rows = Array.isArray(props.answers.answers.special_dates) ? props.answers.answers.special_dates : []
	return rows
		.filter((r) => r.date || r.label)
		.map((r) => [formatDate(r.date), r.label].filter(Boolean).join(": "))
		.join("\n")
}

/** A hosting or support answer: the Item, or "Not decided yet" when the visitor chose that row (#2378). */
function operationValue(field, source) {
	const a = props.answers
	if (a[field]) return itemName(source, a[field])
	const undecided = a.answers.unknown.includes(field) && !a.skipped.includes(field)
	return undecided ? __("Not decided yet") : ""
}

function row(label, value) {
	return value === "" || value == null || (Array.isArray(value) && !value.length) ? null : { label, value }
}

const parts = computed(() => {
	const a = props.answers
	const inner = a.answers
	const priorities = (a.priority_order || "")
		.split(",")
		.filter(Boolean)
		.map((key, i) => `${i + 1}. ${optionLabel("priority_order", key)}`)
		.join("\n")
	return [
		{
			stage: "A",
			rows: [
				row(__("Main interest"), a.main_interest && optionLabel("main_interest", a.main_interest)),
				row(__("Worked with ERPNext before"), a.used_erpnext_before && optionLabel("used_erpnext_before", a.used_erpnext_before)),
			],
		},
		{ stage: "B", rows: moduleRows(false) },
		{ stage: "C", rows: [...moduleRows(true), row(__("Other apps"), inner.other_apps.join("\n"))] },
		{
			stage: "D",
			rows: [
				row(__("Number of users"), a.number_of_users),
				row(__("Hosting"), operationValue("hosting", "hosting")),
				row(__("Support"), operationValue("sla", "sla")),
				row(__("Data to take over"), inner.migration && optionLabel("migration", inner.migration)),
				row(__("Other systems"), inner.integrations.join(", ")),
				row(__("Training"), inner.training && optionLabel("training", inner.training)),
			],
		},
		{
			stage: "E",
			rows: [
				row(__("Project start"), formatWeek(a.start_date)),
				row(__("Live by"), formatWeek(a.go_live_target)),
				row(__("Live by, per module"), moduleGoLive()),
				row(__("Dates to know"), specialDates()),
				row(__("Hours a week"), a.planned_hours_per_week),
				row(__("What matters most"), priorities),
			],
		},
		{
			stage: "F",
			rows: [
				row(__("Different from others"), inner.different),
				row(__("Biggest challenge"), inner.challenge),
				row(__("One wish"), inner.wish),
			],
		},
	]
		.filter((part) => props.stages.some((s) => s.id === part.stage))
		.map((part) => ({ ...part, title: stageTitle(part.stage), rows: part.rows.filter(Boolean) }))
})

const skipped = computed(() =>
	props.answers.skipped
		.map((key) => {
			const screen = props.screens.find((s) => s.key === key || (s.blocks || []).some((b) => b.key === key))
			// a block of a screen (hosting, support: #2378) is listed with its own title
			const block = screen && (screen.blocks || []).find((b) => b.key === key)
			return screen && { key, screen: screen.id, question: block ? block.title : screen.question, unknown: props.answers.answers.unknown.includes(key) }
		})
		.filter(Boolean)
)
</script>
