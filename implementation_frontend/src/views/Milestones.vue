<template>
	<!-- Milestones (#2551): the chapters of the implementation with their GitLab milestones and how
	     many issues are open and closed. Issues are worked, moved and closed in GitLab; set here is
	     only the order of chapters and milestones (#2552). -->
	<div class="flex h-full min-h-0 flex-col gap-2 bg-surface-gray-1 p-4">
		<header class="flex flex-wrap items-center gap-x-4 gap-y-2">
			<h1 class="text-lg font-semibold text-ink-gray-9">{{ __("Milestones") }}</h1>
			<MethodNote class="min-w-[12rem] flex-1" :summary="note.summary" :details="note.details" />
			<OrderNote
				v-if="data && openChapters.length > 1"
				:order="data.order"
				:implementation="implementation"
				:label="__('Order chapters')"
				:can-rank="Boolean(data.side)"
				@rank="rankChapters"
			/>
		</header>

		<div v-if="error" class="flex items-center gap-2 rounded-lg border border-outline-gray-2 bg-surface-red-1 px-3 py-2 text-sm text-ink-red-4" role="alert">
			<span class="flex-1">{{ error }}</span>
			<Button size="sm" variant="subtle" :loading="loading" @click="load">{{ __("Try again") }}</Button>
		</div>

		<div v-if="data?.projects.length" class="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-outline-gray-2 bg-surface-amber-1 px-3 py-2 text-sm text-ink-gray-8">
			<span>{{ __("Work in progress – please refer to git.phamos.eu for live data") }}</span>
			<template v-for="p in data.projects" :key="p.name">
				<a v-if="p.web_url" :href="p.web_url" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1 underline underline-offset-2">
					{{ p.title || p.name }}<FeatherIcon name="external-link" class="h-3 w-3" />
				</a>
			</template>
			<span class="ml-auto text-xs text-ink-gray-6">
				{{ synced ? __("Last synced: {0}", [formatTime(synced)]) : __("Not synced yet") }}
			</span>
		</div>

		<div ref="scroller" class="min-h-0 flex-1 overflow-y-auto">
			<p v-if="loading && !data" class="text-sm text-ink-gray-5">{{ __("Loading…") }}</p>
			<div v-else-if="data" class="flex flex-col gap-3 pb-4">
				<p v-if="!data.chapters.length && !data.others.length" class="rounded-lg border border-dashed border-outline-gray-2 px-3 py-3 text-sm text-ink-gray-5">
					{{ __("No chapters or milestones yet.") }}
				</p>
				<p v-if="data.hours.total" class="px-1 text-sm tabular-nums text-ink-gray-7">
					{{ __("{0} h spent in total, {1} h of them not attributable to a chapter.", [formatHours(data.hours.total), formatHours(data.hours.not_attributable)]) }}
				</p>
				<div v-if="data.chapters.length || data.others.length" class="ms-list flex flex-col gap-3">
					<div class="ms-row ms-titles -mb-2 border-x border-transparent text-xs text-ink-gray-5">
						<span>{{ __("Chapter / milestone") }}</span>
						<span>{{ __("Start – due") }}</span>
						<span>{{ __("Burn-up") }}</span>
						<span class="text-right">{{ __("Closed") }}</span>
						<span>{{ __("Hours") }}</span>
					</div>
					<section v-for="(chapter, index) in data.chapters" :key="chapter.name" class="rounded-lg border border-outline-gray-2 bg-surface-white" :aria-label="chapter.title">
						<MilestoneLines v-bind="lineProps" :chapter="chapter" :milestones="chapter.milestones" :place="chapter.open ? index + 1 : null" @toggle="toggleLine">
							<template #head>
								<StatusBadge :status="chapter.status" />
								<OrderNote
									v-if="chapter.open && openMilestones(chapter).length > 1"
									class="relative z-10"
									:order="chapter.order"
									:implementation="implementation"
									:label="__('Order milestones')"
									:can-rank="Boolean(data.side)"
									@rank="rankMilestones(chapter)"
								/>
							</template>
						</MilestoneLines>
						<p v-if="!chapter.milestones.length" class="border-t border-outline-gray-1 px-4 py-2 text-sm text-ink-gray-5">{{ __("No milestones in this chapter yet.") }}</p>
					</section>
					<section v-if="data.others.length" class="rounded-lg border border-dashed border-outline-gray-2 bg-surface-white" :aria-label="__('Not in a chapter')">
						<MilestoneLines v-bind="lineProps" :milestones="data.others" @toggle="toggleLine" />
					</section>
					<p class="flex flex-wrap items-center gap-x-4 px-1 text-xs text-ink-gray-6">
						<span class="inline-flex items-center gap-1.5"><i class="inline-block h-0.5 w-4 rounded" style="background: var(--chart-series-1)" />{{ __("All issues") }}</span>
						<span class="inline-flex items-center gap-1.5"><i class="inline-block h-0.5 w-4 rounded" style="background: var(--chart-series-2)" />{{ __("Closed issues") }}</span>
						<span v-if="curvesFailed" class="text-ink-red-4">{{ __("Could not load the burn-up") }}</span>
					</p>
				</div>
			</div>
		</div>

		<RankDialog v-if="ranking" v-model="rankOpen" v-bind="ranking" :implementation="implementation" :is-internal="scope.isInternal" :meetings="data?.meetings" @saved="load" />
	</div>
</template>

<script setup>
import { computed, nextTick, ref, watch } from "vue"
import dayjs from "dayjs"
import { Button, FeatherIcon, call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import MethodNote from "../components/MethodNote.vue"
import MilestoneLines from "../components/MilestoneLines.vue"
import OrderNote from "../components/OrderNote.vue"
import RankDialog from "../components/RankDialog.vue"
import StatusBadge from "../components/StatusBadge.vue"
import spaConfig from "../config"
import { scope } from "../scopeStore.js"
import { formatHours } from "../utils/hours.js"
import { lastSynced } from "../utils/milestones.js"

const props = defineProps({ implementation: { type: String, required: true } })

const data = ref(null)
const loading = ref(false)
const error = ref("")
const synced = computed(() => lastSynced(data.value?.projects || []))

const openChapters = computed(() => (data.value?.chapters || []).filter((c) => c.open))

function openMilestones(chapter) {
	return chapter.milestones.filter((m) => m.state !== "closed")
}

// The small curves of all lines (#2616); they come after the list
const curves = ref(null)
const curvesFailed = ref(false)

// The line whose details are open, one on the page
const openKey = ref(null)
const scroller = ref(null)
const lineProps = computed(() => ({ implementation: props.implementation, curves: curves.value, openKey: openKey.value, isInternal: scope.isInternal }))

// Details that close further up must not move the clicked line away from the pointer
async function toggleLine(key, button) {
	const before = button.getBoundingClientRect().top
	openKey.value = openKey.value === key ? null : key
	await nextTick()
	scroller.value.scrollTop += button.getBoundingClientRect().top - before
}

// What the RankDialog orders: the open chapters, or one chapter's open milestones
const ranking = ref(null)
const rankOpen = ref(false)

function rankChapters() {
	ranking.value = { title: __("Order of chapters"), targetDoctype: "Implementation", targetName: props.implementation, items: openChapters.value }
	rankOpen.value = true
}

function rankMilestones(chapter) {
	ranking.value = {
		title: __("Order of milestones: {0}", [chapter.title]),
		targetDoctype: "Implementation Chapter",
		targetName: chapter.name,
		items: openMilestones(chapter),
	}
	rankOpen.value = true
}

const note = {
	summary: __("When two need the same people in a week, the higher one gets them first. Both can run in parallel, and no dates move."),
	details: [
		__("Each chapter is worked through its GitLab milestones. Here you see how many of their issues are closed. Click a line for its details."),
		__("A milestone belongs to one chapter. Its issues are opened, moved and closed in GitLab; this page only shows them."),
		__("If a lower place means a chapter misses its target date, propose a new date on the Roadmap. Earlier orders are on the Decisions page."),
		__("Hours come from all timesheets of the implementation, billable or not. They count for a chapter when the timesheet names a GitLab issue in one of its milestones; an issue without a milestone counts for its parent's. All other hours are not attributable to a chapter."),
		__("The burn-up shows all issues of a chapter or milestone and the closed ones over time. An issue counts from the day it came in; a reopened issue counts as open for its whole past. A chapter has the milestones it has today."),
		__("Milestones of the implementation's GitLab projects that no chapter lists are at the end, under \"Not in a chapter\"."),
	],
}

function formatTime(value) {
	return dayjs(value).format("D MMM YYYY, HH:mm")
}

let requestId = 0
watch(
	() => props.implementation,
	() => {
		data.value = null
		curves.value = null
		openKey.value = null
		load()
	},
	{ immediate: true }
)

async function load() {
	const id = ++requestId
	loading.value = true
	error.value = ""
	try {
		const result = await call(`${spaConfig.api}.get_milestones`, { implementation: props.implementation })
		if (id !== requestId) return
		data.value = result
		loadCurves(id)
	} catch (e) {
		if (id === requestId) error.value = e?.messages?.[0] || e?.message || __("Could not load the milestones")
	} finally {
		if (id === requestId) loading.value = false
	}
}

async function loadCurves(id) {
	curvesFailed.value = false
	try {
		const result = await call(`${spaConfig.api}.get_burn_ups`, { implementation: props.implementation })
		if (id === requestId) curves.value = result
	} catch {
		if (id === requestId) curvesFailed.value = true
	}
}
</script>
