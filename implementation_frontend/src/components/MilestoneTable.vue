<template>
	<!-- GitLab milestones with dates and issue counts (#2551), for staff also the hours (#2553); each
	     title opens the milestone in GitLab. -->
	<div class="overflow-x-auto">
		<table class="w-full min-w-[40rem] text-sm">
			<thead>
				<tr class="text-left text-xs text-ink-gray-5">
					<th scope="col" class="px-4 py-1.5 font-normal">{{ __("Milestone") }}</th>
					<th scope="col" class="w-56 px-2 py-1.5 font-normal">{{ __("Start – due") }}</th>
					<th scope="col" class="w-20 px-2 py-1.5 text-right font-normal">{{ __("Open") }}</th>
					<th scope="col" class="w-20 px-2 py-1.5 text-right font-normal">{{ __("Closed") }}</th>
					<th scope="col" class="w-40 px-4 py-1.5 font-normal">{{ __("Issues closed") }}</th>
					<th v-if="isInternal" scope="col" class="w-48 px-4 py-1.5 font-normal" :title="__('Only phamos sees the hours per milestone.')">{{ __("Hours") }}</th>
				</tr>
			</thead>
			<tbody>
				<tr v-for="(m, index) in milestones" :key="m.name" class="border-t border-outline-gray-1">
					<td class="px-4 py-2">
						<span v-if="ranked && m.state !== 'closed'" class="mr-1.5 tabular-nums text-ink-gray-5">{{ index + 1 }}.</span>
						<a v-if="m.web_url" :href="m.web_url" target="_blank" rel="noopener noreferrer" class="text-ink-gray-9 hover:underline">
							{{ m.title }}<FeatherIcon name="external-link" class="ml-1.5 inline h-3 w-3 text-ink-gray-5" />
						</a>
						<span v-else class="text-ink-gray-9">{{ m.title }}</span>
						<span v-if="m.state === 'closed'" class="ml-2 rounded bg-surface-gray-2 px-1.5 py-0.5 text-xs text-ink-gray-6">{{ __("Closed") }}</span>
						<span
							v-if="isInternal && m.hidden_from_customer"
							class="ml-2 rounded bg-surface-gray-2 px-1.5 py-0.5 text-xs text-ink-gray-6"
							:title="__('Not shown to the customer: its GitLab project is not linked to this implementation.')"
							>{{ __("Internal") }}</span
						>
					</td>
					<td class="whitespace-nowrap px-2 py-2 tabular-nums" :class="isLate(m) ? 'text-ink-red-4' : 'text-ink-gray-7'" :title="isLate(m) ? __('Past its due date') : undefined">
						{{ dates(m) }}
					</td>
					<td class="px-2 py-2 text-right tabular-nums text-ink-gray-8">{{ m.open }}</td>
					<td class="px-2 py-2 text-right tabular-nums text-ink-gray-8">{{ m.closed }}</td>
					<td class="px-4 py-2"><ProgressBar :value="closedShare(m)" /></td>
					<td v-if="isInternal" class="px-4 py-2"><HoursNote :of="m" /></td>
				</tr>
			</tbody>
		</table>
	</div>
</template>

<script setup>
import dayjs from "dayjs"
import { FeatherIcon } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import HoursNote from "./HoursNote.vue"
import ProgressBar from "./ProgressBar.vue"
import { closedShare, isLate } from "../utils/milestones.js"

defineProps({
	milestones: { type: Array, required: true },
	isInternal: { type: Boolean, default: false },
	/** the open ones come first, in their order: number them (#2552) */
	ranked: { type: Boolean, default: false },
})

function formatDate(value) {
	return value ? dayjs(value).format("D MMM YYYY") : "—"
}

// one dash when a milestone has neither date
function dates(m) {
	return m.start_date || m.due_date ? `${formatDate(m.start_date)} – ${formatDate(m.due_date)}` : "—"
}
</script>
