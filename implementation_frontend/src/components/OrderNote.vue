<template>
	<!-- When the order was set and whether it waits for someone (#2552), and the button to set it. -->
	<div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-gray-6">
		<router-link v-if="order.proposal_open" :to="decisions" class="underline underline-offset-2">{{ __("A new order is proposed") }}</router-link>
		<router-link v-else-if="order.applied_on" :to="decisions" class="hover:underline">{{ setOn }}</router-link>
		<Button v-if="canRank && !order.proposal_open" size="sm" variant="subtle" :label="label" @click="$emit('rank')" />
	</div>
</template>

<script setup>
import { computed } from "vue"
import dayjs from "dayjs"
import { __ } from "@spa/utils/i18n.js"
import { AWAITING } from "../utils/decisions.js"

const props = defineProps({
	/** `order` of get_milestones: applied_on, status, proposal_open */
	order: { type: Object, required: true },
	implementation: { type: String, required: true },
	label: { type: String, required: true },
	canRank: { type: Boolean, default: false },
})
defineEmits(["rank"])

const decisions = computed(() => ({ name: "Decisions", params: { implementation: props.implementation } }))
const setOn = computed(() => {
	const date = dayjs(props.order.applied_on).format("D MMM YYYY")
	if (props.order.status === AWAITING) return __("Order set on {0}, awaiting the customer", [date])
	if (props.order.status === "Disputed") return __("Order set on {0}, disputed", [date])
	return __("Order set on {0}", [date])
})
</script>
