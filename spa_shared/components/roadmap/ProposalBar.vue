<template>
	<!-- Where a bar would sit with its open date proposal (#2243): a dashed outline over the
	     bar's row. It doesn't take clicks, so the bar under it stays selectable; for the same
	     reason it shows no tooltip, the bar's own says a change is proposed. -->
	<div
		class="roadmap-proposal-bar"
		:style="{ left: `${rect.left}px`, top: `${rect.top}px`, width: `${rect.width}px`, height: `${rect.height}px` }"
		role="img"
		:aria-label="label"
	/>
</template>

<script setup>
import { computed } from "vue"
import { __ } from "@spa/utils/i18n.js"
import { formatDate } from "@spa/utils/datetime.js"
import { isoDay } from "@spa/utils/roadmapLayout.js"

const props = defineProps({
	/** { start, end } of the proposal */
	proposal: { type: Object, required: true },
	/** { left, top, width, height } in px */
	rect: { type: Object, required: true },
})

const label = computed(() =>
	__("Proposed: {0} – {1}", [formatDate(isoDay(props.proposal.start)), formatDate(isoDay(props.proposal.end))])
)
</script>

<style scoped>
.roadmap-proposal-bar {
	position: absolute;
	box-sizing: border-box;
	border: 2px dashed var(--ink-blue-3);
	border-radius: 6px;
	pointer-events: none;
}
</style>
