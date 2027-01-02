<template>
	<!-- The two lines of the burn-up, small, without axes: one look in the list (#2616). The details
	     show the same curve in full; the count stands beside it. -->
	<svg :width="BOX.width" :height="BOX.height" class="block" aria-hidden="true">
		<path :d="chart.total" fill="none" stroke="var(--chart-series-1)" stroke-width="1.5" stroke-linejoin="round" />
		<path :d="chart.closed" fill="none" stroke="var(--chart-series-2)" stroke-width="1.5" stroke-linejoin="round" />
	</svg>
</template>

<script setup>
import { computed } from "vue"
import { burnUpChart } from "../utils/burnUp.js"

const BOX = { width: 96, height: 26, left: 1, right: 1, top: 2, bottom: 2 }

const props = defineProps({
	points: { type: Array, required: true },
	today: { type: String, required: true },
})

const chart = computed(() => burnUpChart(props, BOX))
</script>
