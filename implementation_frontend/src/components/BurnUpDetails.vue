<template>
	<!-- Details of one line of the Milestones page, a chapter or a milestone (#2554, #2616): the chart,
	     how the scope changed since the baseline, and the pace of the last 7 and 30 days. The counts of
	     today are in the line itself. The figures of the last line stay, faded, until the next are there. -->
	<div class="min-h-[18rem] px-4 py-3 text-sm" :aria-busy="loading">
		<header class="mb-2 flex flex-wrap items-baseline justify-between gap-x-4">
			<h3 class="font-medium text-ink-gray-9">{{ line.title }}</h3>
			<a v-if="line.web_url" :href="line.web_url" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 text-ink-gray-7 underline underline-offset-2 hover:text-ink-gray-9">
				{{ __("Open in GitLab") }}<FeatherIcon name="external-link" class="h-3 w-3" />
			</a>
		</header>
		<div v-if="error" class="flex items-center gap-2 text-ink-red-4" role="alert">
			<span>{{ error }}</span>
			<Button size="sm" variant="subtle" :loading="loading" @click="load">{{ __("Try again") }}</Button>
		</div>
		<p v-else-if="!data" class="text-ink-gray-5">{{ __("Loading…") }}</p>
		<p v-else-if="!data.points.length" class="text-ink-gray-5">{{ line.target.chapter ? __("No issues in this chapter's milestones yet.") : __("No issues in this milestone yet.") }}</p>
		<div v-else class="flex flex-wrap gap-x-8 gap-y-4 transition-opacity" :class="{ 'opacity-40': loading }">
			<BurnUpChart class="min-w-[min(100%,18rem)] flex-[3_1_28rem]" :data="data" />
			<div class="flex min-w-[min(100%,16rem)] flex-[1_1_16rem] flex-col gap-4">
				<section>
					<h4 class="mb-1 font-medium text-ink-gray-9">{{ sinceTitle }}</h4>
					<p v-if="!data.since" class="text-ink-gray-5">{{ noReference }}</p>
					<dl v-else class="grid grid-cols-[1fr_auto] gap-y-0.5 tabular-nums text-ink-gray-7">
						<dt>{{ __("Issues then") }}</dt>
						<dd class="text-right text-ink-gray-9">{{ data.since.before }}</dd>
						<dt>{{ __("Added") }}</dt>
						<dd class="text-right text-ink-gray-9">{{ signed("+", data.since.added) }}</dd>
						<dt>{{ __("Moved out") }}</dt>
						<dd class="text-right text-ink-gray-9">{{ signed("−", data.since.moved_out) }}</dd>
						<template v-for="target in data.since.moved_to" :key="target.chapter || target.milestone || ''">
							<dt class="truncate pl-3 text-xs text-ink-gray-5" :title="target.chapter || target.milestone || undefined">
								{{ movedTo(target) }}
							</dt>
							<dd class="text-right text-xs text-ink-gray-5">{{ target.issues }}</dd>
						</template>
						<dt>{{ __("Closed since then") }}</dt>
						<dd class="text-right text-ink-gray-9">{{ data.since.closed }}</dd>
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
import { computed, ref, watch } from "vue"
import dayjs from "dayjs"
import { Button, FeatherIcon, call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import BurnUpChart from "./BurnUpChart.vue"
import spaConfig from "../config"
import { perDay } from "../utils/burnUp.js"

const props = defineProps({
	implementation: { type: String, required: true },
	/** a line of MilestoneLines: title, web_url and target, {chapter: name} or {milestone: name} */
	line: { type: Object, required: true },
})

const data = ref(null)
const loading = ref(false)
const error = ref("")

const sinceTitle = computed(() => {
	const since = data.value.since
	if (!since) return props.line.inChapter ? __("Not planned yet") : __("Not in a chapter")
	const date = dayjs(since.date).format("D MMM YYYY")
	return since.kind === "baseline" ? __("Since the baseline of {0}", [date]) : __("Since it was set as planned on {0}", [date])
})

const noReference = computed(() =>
	props.line.inChapter
		? __("Scope changes count from the baseline, or from the day the chapter is set as planned.")
		: __("Scope changes count once the milestone is in a chapter.")
)

function movedTo({ chapter, milestone }) {
	if (chapter) return __("to chapter {0}", [chapter])
	if (milestone) return __("to milestone {0}", [milestone])
	return props.line.target.chapter ? __("out of the chapters") : __("out of these milestones")
}

function signed(sign, count) {
	return count ? `${sign}${count}` : "0"
}

let requestId = 0
async function load() {
	const id = ++requestId
	const { chapter } = props.line.target
	loading.value = true
	error.value = ""
	try {
		const result = await call(`${spaConfig.api}.${chapter ? "get_chapter_burn_up" : "get_milestone_burn_up"}`, { implementation: props.implementation, ...props.line.target })
		if (id === requestId) data.value = result
	} catch (e) {
		if (id === requestId) error.value = e?.messages?.[0] || e?.message || __("Could not load the burn-up")
	} finally {
		if (id === requestId) loading.value = false
	}
}
watch(() => props.line.key, load, { immediate: true })
</script>
