<template>
	<!-- The colour of a date in the list and in the calendar (#2615). `color`: a number from 0, null for the dark of
	     start and go-live. From the ninth module on the colours come again, as a ring instead of a full dot. -->
	<span class="inline-block h-2.5 w-2.5 shrink-0 rounded-full" :class="color === null ? 'bg-surface-gray-7' : 'border-[3px]'" :style="style" />
</template>

<script setup>
import { computed } from "vue"
import { DATE_COLORS } from "./dateColors.js"

const props = defineProps({ color: { type: Number, default: null } })

const style = computed(() => {
	if (props.color === null) return null
	const color = `var(--date-${(props.color % DATE_COLORS) + 1})`
	return { borderColor: color, backgroundColor: props.color < DATE_COLORS ? color : "transparent" }
})
</script>
