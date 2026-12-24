<template>
	<!-- A place picked in the search: a frame around it that pulses for a moment, so the eye finds it. -->
	<div
		class="found-mark pointer-events-none absolute"
		:class="{ 'found-mark--round': round }"
		:style="{
			left: `${place.x * tile}px`,
			top: `${place.y * tile}px`,
			width: `${place.width * tile}px`,
			height: `${place.height * tile}px`,
		}"
		aria-hidden="true"
		data-testid="found-mark"
	/>
</template>

<script setup>
import { computed } from "vue"

const props = defineProps({
	/** A search result with its place in tiles: {type, x, y, width, height, shape} */
	place: { type: Object, required: true },
	/** Px per tile */
	tile: { type: Number, required: true },
})

const round = computed(() => props.place.shape === "Ellipse" || props.place.type === "flag" || props.place.type === "pin")
</script>

<style scoped>
.found-mark {
	border-radius: 8px;
	box-shadow: 0 0 0 3px #3b82f6, 0 0 24px 8px rgb(59 130 246 / 0.55);
	animation: found-mark 2.6s ease-in-out both;
}
.found-mark--round {
	border-radius: 9999px;
}
@keyframes found-mark {
	0%, 100% { opacity: 0; }
	15%, 45%, 80% { opacity: 1; }
	30%, 62% { opacity: 0.35; }
}
@media (prefers-reduced-motion: reduce) {
	.found-mark {
		animation: none;
	}
}
</style>
