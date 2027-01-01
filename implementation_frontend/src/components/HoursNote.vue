<template>
	<!-- Hours spent against the from-to estimate (#2553): "12 h of 40–60 h · 20%". Over the upper figure it turns red. -->
	<span class="whitespace-nowrap tabular-nums" :class="over ? 'font-medium text-ink-red-4' : 'text-ink-gray-6'" :title="title">
		<template v-if="estimate">{{ __("{0} h of {1}", [formatHours(of.hours_spent), estimate]) }} · {{ usedShare(of) }}%</template>
		<template v-else-if="of.hours_spent">{{ __("{0} h spent", [formatHours(of.hours_spent)]) }}</template>
		<template v-else>—</template>
	</span>
</template>

<script setup>
import { computed } from "vue"
import { __ } from "@spa/utils/i18n.js"
import { estimateLabel, formatHours, isOver, usedShare } from "../utils/hours.js"

const props = defineProps({
	/** a chapter or milestone with estimate_from, estimate_to and hours_spent */
	of: { type: Object, required: true },
})

const estimate = computed(() => estimateLabel(props.of))
const over = computed(() => isOver(props.of))
const title = computed(() => {
	if (!estimate.value) return __("No estimate yet")
	return over.value ? __("More hours spent than the upper figure of the estimate") : __("Hours spent, and their share of the upper figure of the estimate")
})
</script>
