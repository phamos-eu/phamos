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

		<div class="min-h-0 flex-1 overflow-y-auto">
			<p v-if="loading && !data" class="text-sm text-ink-gray-5">{{ __("Loading…") }}</p>
			<div v-else-if="data" class="flex flex-col gap-3 pb-4">
				<p v-if="!data.chapters.length && !data.others.length" class="rounded-lg border border-dashed border-outline-gray-2 px-3 py-3 text-sm text-ink-gray-5">
					{{ __("No chapters or milestones yet.") }}
				</p>
				<p v-if="data.hours.total" class="px-1 text-sm tabular-nums text-ink-gray-7">
					{{ __("{0} h spent in total, {1} h of them not attributable to a chapter.", [formatHours(data.hours.total), formatHours(data.hours.not_attributable)]) }}
				</p>
				<section v-for="(chapter, index) in data.chapters" :key="chapter.name" class="rounded-lg border border-outline-gray-2 bg-surface-white" :aria-label="chapter.title">
					<header class="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5">
						<h2 class="text-sm font-semibold text-ink-gray-9">
							<span v-if="chapter.open" class="mr-1 font-normal tabular-nums text-ink-gray-5">{{ index + 1 }}.</span>{{ chapter.title }}
						</h2>
						<StatusBadge :status="chapter.status" />
						<span class="text-xs tabular-nums text-ink-gray-6">{{ formatDate(chapter.planned_start) }} – {{ formatDate(chapter.target_date) }}</span>
						<HoursNote v-if="chapter.estimate_to || chapter.hours_spent" class="text-xs" :of="chapter" />
						<span class="ml-auto" />
						<OrderNote
							v-if="chapter.open && openMilestones(chapter).length > 1"
							:order="chapter.order"
							:implementation="implementation"
							:label="__('Order milestones')"
							:can-rank="Boolean(data.side)"
							@rank="rankMilestones(chapter)"
						/>
						<span v-if="chapter.milestones.length" class="text-xs tabular-nums text-ink-gray-6">{{ sumLabel(chapter.milestones) }}</span>
						<button
							v-if="chapter.milestones.length"
							type="button"
							class="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs text-ink-gray-7 hover:bg-surface-gray-2 hover:text-ink-gray-9"
							:aria-expanded="burnUpOpen.has(chapter.name)"
							:title="__('Issues over time and scope since the baseline')"
							@click="toggleBurnUp(chapter.name)"
						>
							<FeatherIcon name="trending-up" class="h-3.5 w-3.5" />{{ __("Burn-up") }}
							<FeatherIcon :name="burnUpOpen.has(chapter.name) ? 'chevron-up' : 'chevron-down'" class="h-3.5 w-3.5" />
						</button>
					</header>
					<ChapterBurnUp v-if="burnUpOpen.has(chapter.name)" :implementation="implementation" :chapter="chapter.name" />
					<MilestoneTable v-if="chapter.milestones.length" :ranked="chapter.open" :milestones="chapter.milestones" :is-internal="scope.isInternal" />
					<p v-else class="border-t border-outline-gray-1 px-4 py-2 text-sm text-ink-gray-5">{{ __("No milestones in this chapter yet.") }}</p>
				</section>
				<section v-if="data.others.length" class="rounded-lg border border-dashed border-outline-gray-2 bg-surface-white" :aria-label="__('Not in a chapter')">
					<header class="flex items-center px-4 py-2.5">
						<h2 class="text-sm font-semibold text-ink-gray-7">{{ __("Not in a chapter") }}</h2>
						<span class="ml-auto text-xs tabular-nums text-ink-gray-6">{{ sumLabel(data.others) }}</span>
					</header>
					<MilestoneTable :milestones="data.others" :is-internal="scope.isInternal" />
				</section>
			</div>
		</div>

		<RankDialog v-if="ranking" v-model="rankOpen" v-bind="ranking" :implementation="implementation" :is-internal="scope.isInternal" :meetings="data?.meetings" @saved="load" />
	</div>
</template>

<script setup>
import { computed, ref, watch } from "vue"
import dayjs from "dayjs"
import { Button, FeatherIcon, call } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import ChapterBurnUp from "../components/ChapterBurnUp.vue"
import HoursNote from "../components/HoursNote.vue"
import MethodNote from "../components/MethodNote.vue"
import MilestoneTable from "../components/MilestoneTable.vue"
import OrderNote from "../components/OrderNote.vue"
import RankDialog from "../components/RankDialog.vue"
import StatusBadge from "../components/StatusBadge.vue"
import spaConfig from "../config"
import { scope } from "../scopeStore.js"
import { formatHours } from "../utils/hours.js"
import { lastSynced, totals } from "../utils/milestones.js"

const props = defineProps({ implementation: { type: String, required: true } })

const data = ref(null)
const loading = ref(false)
const error = ref("")
const synced = computed(() => lastSynced(data.value?.projects || []))

const openChapters = computed(() => (data.value?.chapters || []).filter((c) => c.open))

function openMilestones(chapter) {
	return chapter.milestones.filter((m) => m.state !== "closed")
}

// Chapters whose burn-up is open (#2554)
const burnUpOpen = ref(new Set())

function toggleBurnUp(chapter) {
	if (!burnUpOpen.value.delete(chapter)) burnUpOpen.value.add(chapter)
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
		__("Each chapter is worked through its GitLab milestones. Here you see how many of their issues are open and closed."),
		__("A milestone belongs to one chapter. Its issues are opened, moved and closed in GitLab; this page only shows them."),
		__("If a lower place means a chapter misses its target date, propose a new date on the Roadmap. Earlier orders are on the Decisions page."),
		__("Hours come from all timesheets of the implementation, billable or not. They count for a chapter when the timesheet names a GitLab issue in one of its milestones; an issue without a milestone counts for its parent's. All other hours are not attributable to a chapter."),
		__("The burn-up shows all issues of a chapter and the closed ones over time. An issue counts from the day it came into the chapter; a reopened issue counts as open for its whole past. The milestones are those the chapter has today."),
		__("Milestones of the implementation's GitLab projects that no chapter lists are at the end, under \"Not in a chapter\"."),
	],
}

function formatDate(value) {
	return value ? dayjs(value).format("D MMM YYYY") : "—"
}

function formatTime(value) {
	return dayjs(value).format("D MMM YYYY, HH:mm")
}

function sumLabel(milestones) {
	const { open, closed } = totals(milestones)
	return __("{0} open, {1} closed", [open, closed])
}

let requestId = 0
watch(
	() => props.implementation,
	() => {
		data.value = null
		burnUpOpen.value.clear()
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
		if (id === requestId) data.value = result
	} catch (e) {
		if (id === requestId) error.value = e?.messages?.[0] || e?.message || __("Could not load the milestones")
	} finally {
		if (id === requestId) loading.value = false
	}
}
</script>
