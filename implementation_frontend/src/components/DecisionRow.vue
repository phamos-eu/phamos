<template>
	<!-- One plan change on the Decisions page (#2242): what changes from what to what, why, who
	     proposed and decided, and the buttons the viewer's side may use. -->
	<article class="rounded-lg border border-outline-gray-2 bg-surface-white px-3 py-2.5 text-sm">
		<div class="flex flex-wrap items-start gap-x-2 gap-y-1">
			<span class="rounded bg-surface-gray-2 px-1.5 py-0.5 text-xs text-ink-gray-7">{{ __(change.change_type) }}</span>
			<router-link :to="targetRoute(change, implementation)" class="min-w-0 flex-1 font-medium text-ink-gray-9 hover:underline">
				{{ targetName(change) }}
			</router-link>
			<span class="whitespace-nowrap rounded px-1.5 py-0.5 text-xs" :class="statusTone">{{ __(change.status) }}</span>
		</div>

		<ul v-if="lines.length" class="mt-1.5 flex flex-col gap-0.5">
			<li v-for="line in lines" :key="line.field" class="text-ink-gray-8">
				<span class="text-ink-gray-5">{{ __(line.label) }}:</span>
				{{ line.old }} → <span class="font-medium">{{ line.new }}</span>
				<span v-if="line.shift" class="ml-1" :class="line.shift > 0 ? 'text-ink-amber-3' : 'text-ink-green-3'">({{ shiftLabel(line.shift, __) }})</span>
			</li>
		</ul>

		<p v-if="change.reason" class="mt-1.5 whitespace-pre-line text-ink-gray-7">“{{ change.reason }}”</p>
		<p v-if="change.follows_from" class="mt-1 text-xs text-ink-gray-7">
			<span class="text-ink-gray-5">{{ __("Follows from") }}:</span> {{ change.follows_from.label }}, {{ day(change.follows_from.applied_on) }}
		</p>
		<p class="mt-1 text-xs text-ink-gray-5">{{ byline }}</p>
		<p v-if="change.decision_reason" class="mt-1 text-xs text-ink-gray-7">
			<span class="text-ink-gray-5">{{ __("Reason for the decision") }}:</span> {{ change.decision_reason }}
		</p>
		<p v-if="change.dispute_reason" class="mt-1 text-xs text-ink-red-4">
			<span class="text-ink-gray-5">{{ __("Dispute Reason") }}:</span> {{ change.dispute_reason }}
		</p>
		<p v-if="hint" class="mt-1 text-xs text-ink-gray-5">{{ hint }}</p>

		<div v-if="change.actions?.length" class="mt-2 flex flex-wrap gap-2">
			<Button
				v-for="action in change.actions"
				:key="action"
				size="sm"
				:variant="actionVariant(action)"
				:loading="busy && busyAction === action"
				:disabled="busy && busyAction !== action"
				@click="$emit('act', action)"
			>
				{{ actionLabel(action, __) }}
			</Button>
		</div>
	</article>
</template>

<script setup>
import { computed } from "vue"
import dayjs from "dayjs"
import { __ } from "@spa/utils/i18n.js"
import { actionLabel, actionVariant, AWAITING, shiftLabel, targetName, targetRoute, valueLines } from "../utils/decisions.js"

const props = defineProps({
	/** a row of get_changes (#2241) */
	change: { type: Object, required: true },
	implementation: { type: String, required: true },
	/** this change's decision is on its way (useDecision) */
	busy: { type: Boolean, default: false },
	/** which of its decisions: that button spins, the others wait */
	busyAction: { type: String, default: null },
})
defineEmits(["act"])

const lines = computed(() => valueLines(props.change))

const statusTone = computed(
	() =>
		({
			Proposed: "bg-surface-blue-1 text-ink-blue-3",
			// agreed by both, waiting for its meeting: nothing to decide any more
			Agreed: "bg-surface-gray-2 text-ink-gray-7",
			[AWAITING]: "bg-surface-amber-1 text-ink-amber-3",
			Disputed: "bg-surface-red-1 text-ink-red-4",
			Applied: "bg-surface-green-2 text-ink-green-4",
		})[props.change.status] || "bg-surface-gray-2 text-ink-gray-6"
)

function day(value) {
	return value ? dayjs(value).format("D MMM YYYY") : ""
}

// who asked and when; who agreed on each side
const byline = computed(() => {
	const c = props.change
	const parts = []
	if (c.proposed_by?.name) parts.push(__("Proposed by {0} on {1}", [c.proposed_by.name, day(c.created)]))
	if (c.agreed_by_customer && c.proposed_by?.side !== "customer") parts.push(__("Customer: {0}", [c.agreed_by_customer]))
	if (c.agreed_by_phamos && c.proposed_by?.side !== "phamos") parts.push(__("phamos: {0}", [c.agreed_by_phamos]))
	if (c.decided_on && !["Proposed", AWAITING].includes(c.status)) parts.push(__("Decided on {0}", [day(c.decided_on)]))
	return parts.join(" · ")
})

const hint = computed(() => {
	const c = props.change
	if (c.status === "Agreed" && c.stakeholder_meeting) return __("Both sides agreed; it is applied when its Planning meeting is submitted.")
	if (c.status === "Disputed" && !c.actions?.length) return __("Settle it with the customer, e.g. in the next meeting.")
	return ""
})
</script>
