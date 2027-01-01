<template>
	<!-- Burn-up of one chapter (#2554): the chart, how its scope changed since the baseline, and the
	     pace of the last 7 and 30 days. Loaded when the chapter is opened. -->
	<div class="border-t border-outline-gray-1 px-4 py-3 text-sm">
		<div v-if="error" class="flex items-center gap-2 text-ink-red-4" role="alert">
			<span>{{ error }}</span>
			<Button size="sm" variant="subtle" :loading="loading" @click="load">{{ __("Try again") }}</Button>
		</div>
		<p v-else-if="!data" class="text-ink-gray-5">{{ __("Loading…") }}</p>
		<p v-else-if="!data.points.length" class="text-ink-gray-5">{{ __("No issues in this chapter's milestones yet.") }}</p>
		<div v-else class="flex flex-wrap gap-x-8 gap-y-4">
			<BurnUpChart class="min-w-[min(100%,18rem)] flex-[3_1_28rem]" :data="data" />
			<div class="flex min-w-[min(100%,16rem)] flex-[1_1_16rem] flex-col gap-4">
				<section>
					<h3 class="mb-1 font-medium text-ink-gray-9">{{ sinceTitle }}</h3>
					<p v-if="!data.since" class="text-ink-gray-5">{{ __("Scope changes count from the baseline, or from the day the chapter is set as planned.") }}</p>
					<dl v-else class="grid grid-cols-[1fr_auto] gap-y-0.5 tabular-nums text-ink-gray-7">
						<dt>{{ __("Issues then") }}</dt>
						<dd class="text-right text-ink-gray-9">{{ data.since.before }}</dd>
						<dt>{{ __("Added") }}</dt>
						<dd class="text-right text-ink-gray-9">{{ signed("+", data.since.added) }}</dd>
						<dt>{{ __("Moved out") }}</dt>
						<dd class="text-right text-ink-gray-9">{{ signed("−", data.since.moved_out) }}</dd>
						<template v-for="target in data.since.moved_to" :key="target.chapter || ''">
							<dt class="truncate pl-3 text-xs text-ink-gray-5" :title="target.chapter || undefined">
								{{ target.chapter ? __("to chapter {0}", [target.chapter]) : __("out of the chapters") }}
							</dt>
							<dd class="text-right text-xs text-ink-gray-5">{{ target.issues }}</dd>
						</template>
						<dt class="border-t border-outline-gray-1 pt-0.5">{{ __("Issues now") }}</dt>
						<dd class="border-t border-outline-gray-1 pt-0.5 text-right font-medium text-ink-gray-9">{{ now.total }}</dd>
						<dt class="pt-1.5">{{ __("Closed since then") }}</dt>
						<dd class="pt-1.5 text-right text-ink-gray-9">{{ data.since.closed }}</dd>
					</dl>
				</section>
				<table class="w-full tabular-nums text-ink-gray-7">
					<thead>
						<tr>
							<th scope="col" class="text-left font-medium text-ink-gray-9">{{ __("Issues per day") }}</th>
							<th scope="col" class="pl-4 text-right text-xs font-normal text-ink-gray-5">{{ __("Added") }}</th>
							<th scope="col" class="pl-4 text-right text-xs font-normal text-ink-gray-5">{{ __("Closed") }}</th>
						</tr>
					</thead>
					<tbody>
						<tr v-for="row in data.pace" :key="row.days">
							<td class="py-0.5">{{ __("Last {0} days", [row.days]) }}</td>
							<td v-for="key in ['added', 'closed']" :key="key" class="py-0.5 pl-4 text-right text-ink-gray-9" :title="__('{0} issues in {1} days', [row[key], row.days])">
								{{ perDay(row[key], row.days) }}
							</td>
						</tr>
					</tbody>
				</table>
			</div>
		</div>
		<p v-if="data?.without_history" class="mt-2 text-xs text-ink-gray-5">
			{{ __("{0} issues have no milestone history yet and count from the day they were opened. \"Backfill Milestone History\" in GitLab Settings loads it.", [data.without_history]) }}
		</p>
	</div>
</template>

<script setup>
import { computed, ref } from "vue"
import dayjs from "dayjs"
import { Button, call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import BurnUpChart from "./BurnUpChart.vue"
import spaConfig from "../config"
import { perDay, stateOn } from "../utils/burnUp.js"

const props = defineProps({
	implementation: { type: String, required: true },
	/** name of the Implementation Chapter */
	chapter: { type: String, required: true },
})

const data = ref(null)
const loading = ref(false)
const error = ref("")

const now = computed(() => stateOn(data.value.points, data.value.today))
const sinceTitle = computed(() => {
	const since = data.value.since
	if (!since) return __("Not planned yet")
	const date = dayjs(since.date).format("D MMM YYYY")
	return since.kind === "baseline" ? __("Since the baseline of {0}", [date]) : __("Since it was set as planned on {0}", [date])
})

function signed(sign, count) {
	return count ? `${sign}${count}` : "0"
}

async function load() {
	loading.value = true
	error.value = ""
	try {
		data.value = await call(`${spaConfig.api}.get_chapter_burn_up`, { implementation: props.implementation, chapter: props.chapter })
	} catch (e) {
		error.value = e?.messages?.[0] || e?.message || __("Could not load the burn-up")
	} finally {
		loading.value = false
	}
}
load()
</script>
