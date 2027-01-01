<template>
	<!-- How far visitors get in the configurator, per stage (#2544). Same figures as the Desk report. -->
	<div class="h-full overflow-y-auto bg-surface-gray-1">
		<div class="space-y-5 p-5">
			<div class="flex flex-wrap items-center gap-3">
				<div
					v-for="group in filterGroups"
					:key="group.key"
					class="inline-flex max-w-full overflow-x-auto rounded-md bg-surface-gray-2 p-0.5"
					role="group"
					:aria-label="group.label"
				>
					<button
						v-for="option in group.options"
						:key="option.value"
						type="button"
						class="whitespace-nowrap rounded px-3 py-1 text-sm"
						:class="filters[group.key] === option.value ? 'bg-surface-white font-medium text-ink-gray-9 shadow-sm' : 'text-ink-gray-6 hover:text-ink-gray-9'"
						:aria-pressed="filters[group.key] === option.value"
						@click="setFilter(group.key, option.value)"
					>
						{{ option.label }}
					</button>
				</div>
				<label class="inline-flex cursor-pointer items-center gap-2 text-sm text-ink-gray-7">
					<input
						type="checkbox"
						class="rounded-sm border-outline-gray-3"
						:checked="filters.staff === '1'"
						@change="setFilter('staff', $event.target.checked ? '1' : '')"
					/>
					{{ __("Include Staff Runs") }}
				</label>
				<a :href="reportUrl" class="ml-auto inline-flex items-center gap-1 text-sm text-ink-gray-6 hover:text-ink-gray-9">
					{{ __("Report in Desk") }}<FeatherIcon name="external-link" class="h-3.5 w-3.5" />
				</a>
			</div>

			<div v-if="error" class="rounded-lg border border-outline-gray-2 bg-surface-white p-6 text-sm text-ink-red-3">{{ error }}</div>
			<div v-else-if="!data" class="p-6 text-sm text-ink-gray-5">{{ __("Loading…") }}</div>
			<template v-else>
				<div
					v-if="!data.step_log_enabled"
					class="flex items-center gap-3 rounded-lg border border-outline-amber-2 bg-surface-amber-1 px-4 py-3 text-sm text-ink-amber-4"
				>
					<FeatherIcon name="alert-triangle" class="h-4 w-4 flex-shrink-0" />
					{{ __("The step log is switched off in Configurator Settings: new visits are not counted.") }}
				</div>

				<div class="grid grid-cols-1 gap-4 sm:grid-cols-3">
					<StatCard :label="__('Sessions')" :value="data.sessions" />
					<StatCard :label="__('Sent to phamos')" :value="data.sent" />
					<StatCard
						:label="__('Most sessions end in')"
						:value="data.biggest_loss ? data.biggest_loss.stage : '—'"
						:hint="data.biggest_loss ? __('{0} of {1} sessions went no further', [data.biggest_loss.lost, data.biggest_loss.started]) : ''"
					/>
				</div>

				<section class="rounded-lg border border-outline-gray-2 bg-surface-white p-5">
					<div class="mb-4 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
						<div>
							<h2 class="text-base font-semibold text-ink-gray-9">{{ __("Sessions per stage") }}</h2>
							<p class="mt-1 text-sm text-ink-gray-5">
								{{ __("{0} to {1}. Every opening of the configurator page is a session of its own.", [formatDate(data.from_date), formatDate(data.to_date)]) }}
							</p>
						</div>
						<div v-if="data.sessions" class="flex flex-wrap gap-4 text-xs text-ink-gray-6">
							<span class="inline-flex items-center gap-1.5">
								<span class="h-2 w-2 rounded-sm" :style="{ background: BAR_COLOR }" />{{ __("Sessions Finished") }}
							</span>
							<span class="inline-flex items-center gap-1.5">
								<span class="h-2 w-2 rounded-sm" :style="{ background: BAR_COLOR, opacity: LOST_OPACITY }" />{{ __("Started but not finished") }}
							</span>
						</div>
					</div>

					<p v-if="!data.sessions" class="text-sm text-ink-gray-5">{{ __("No sessions in this period.") }}</p>
					<div v-else class="overflow-x-auto">
						<table class="w-full text-sm">
							<thead>
								<tr class="border-b border-outline-gray-2 text-xs text-ink-gray-5">
									<th class="w-full min-w-44 pb-2 text-left font-medium">{{ __("Configurator Stage") }}</th>
									<th v-for="column in COLUMNS" :key="column.key" class="whitespace-nowrap pb-2 pl-6 text-right font-medium">
										{{ column.label }}
									</th>
								</tr>
							</thead>
							<tbody>
								<tr v-for="row in data.stages" :key="row.stage" class="border-b border-outline-gray-1 last:border-0">
									<td class="py-2.5">
										<div class="mb-1.5 text-ink-gray-8">{{ row.stage }}</div>
										<div
											class="flex h-2 gap-0.5"
											:title="__('{0} of {1} sessions finished this stage', [row.finished, row.started])"
										>
											<div v-if="row.finished" class="rounded-sm" :style="{ width: share(row.finished), background: BAR_COLOR }" />
											<div
												v-if="row.started > row.finished"
												class="rounded-sm"
												:style="{ width: share(row.started - row.finished), background: BAR_COLOR, opacity: LOST_OPACITY }"
											/>
										</div>
									</td>
									<td
										v-for="column in COLUMNS"
										:key="column.key"
										class="whitespace-nowrap py-2.5 pl-6 text-right align-top tabular-nums text-ink-gray-8"
									>
										{{ column.time ? duration(row[column.key]) : row[column.key] }}
									</td>
								</tr>
							</tbody>
						</table>
					</div>
					<p class="mt-4 text-xs text-ink-gray-5">{{ explanation }}</p>
				</section>
			</template>
		</div>
	</div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { call, FeatherIcon } from "frappe-ui"
import StatCard from "@spa/components/dashboard/StatCard.vue"
import { formatDate, formatDurationShort } from "@spa/utils/datetime"
import { __ } from "@spa/utils/i18n.js"

// One hue: the lighter part is the same sessions, only not finished.
const BAR_COLOR = "var(--ink-blue-3)"
const LOST_OPACITY = 0.35

const COLUMNS = [
	{ key: "started", label: __("Sessions Started") },
	{ key: "finished", label: __("Sessions Finished") },
	{ key: "fastest_time", label: __("Fastest Time"), time: true },
	{ key: "median_time", label: __("Median Time"), time: true },
	{ key: "slowest_time", label: __("Slowest Time"), time: true },
]
const filterGroups = [
	{
		key: "days",
		label: __("Period"),
		options: ["7", "30", "90"].map((days) => ({ value: days, label: __("Last {0} days", [days]) })),
	},
	{
		key: "language",
		label: __("Language"),
		options: [
			{ value: "", label: __("All languages") },
			{ value: "de", label: __("German") },
			{ value: "en", label: __("English") },
		],
	},
]
// The same text as above the Desk report.
const explanation = __(
	"Finished: the visitor went on to a later stage, or sent the answers in the summary. Times: only of sessions that finished the stage, all visits to it added up; the median is the one in the middle."
)

const route = useRoute()
const router = useRouter()
const data = ref(null)
const error = ref("")

const filters = computed(() => {
	const { days, language, staff } = route.query
	return {
		days: ["7", "90"].includes(days) ? days : "30",
		language: ["de", "en"].includes(language) ? language : "",
		staff: staff === "1" ? "1" : "",
	}
})

function setFilter(key, value) {
	const next = { ...filters.value, [key]: value }
	if (next.days === "30") next.days = ""
	router.replace({ name: "ConfiguratorFunnel", query: Object.fromEntries(Object.entries(next).filter(([, v]) => v)) })
}

const reportUrl = computed(() => {
	const params = new URLSearchParams()
	if (data.value) {
		params.set("from_date", data.value.from_date)
		params.set("to_date", data.value.to_date)
	}
	if (filters.value.language) params.set("language", filters.value.language)
	if (filters.value.staff) params.set("include_staff", "1")
	return `/app/query-report/Configurator%20Funnel?${params}`
})

const mostStarted = computed(() => Math.max(1, ...(data.value?.stages || []).map((row) => row.started)))

function share(count) {
	return `${(count / mostStarted.value) * 100}%`
}

function duration(seconds) {
	return seconds == null ? "—" : formatDurationShort(seconds)
}

let request = 0

async function load() {
	const mine = ++request
	error.value = ""
	try {
		const result = await call("phamos.api.sales_configurator.get_configurator_funnel", {
			days: filters.value.days,
			language: filters.value.language || null,
			include_staff: filters.value.staff ? 1 : 0,
		})
		if (mine === request) data.value = result
	} catch (e) {
		if (mine === request) error.value = e?.messages?.[0] || e?.message || __("Could not load the configurator funnel")
	}
}

watch(() => JSON.stringify(filters.value), () => route.name === "ConfiguratorFunnel" && load())
onMounted(load)
</script>
