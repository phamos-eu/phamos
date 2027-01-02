<template>
	<!-- Slim header that stays in place: back, stage name and time hint, progress (#2246). -->
	<header class="sticky top-0 z-10 border-b border-outline-gray-2 bg-surface-white">
		<div class="mx-auto flex items-center gap-3 px-4 py-2" :class="width">
			<button
				type="button"
				class="flex h-8 w-8 shrink-0 items-center justify-center rounded text-ink-gray-7 hover:bg-surface-gray-2 disabled:invisible"
				:disabled="!canGoBack"
				:aria-label="__('Back')"
				:title="__('Back') + ' (←)'"
				@click="$emit('back')"
			>
				<FeatherIcon name="arrow-left" class="h-4 w-4" />
			</button>
			<div class="min-w-0 flex-1">
				<p class="truncate text-base font-semibold text-ink-gray-9">
					<span class="text-ink-gray-5">{{ stageIndex + 1 }}/{{ stages.length }}</span>
					{{ stage.title }}
				</p>
				<p class="truncate text-sm text-ink-gray-5">{{ stage.hint }}</p>
			</div>
			<!-- the way back to the website the visitor came from -->
			<a v-if="homeUrl" :href="homeUrl" class="shrink-0 text-sm font-semibold text-ink-gray-8 hover:underline">phamos</a>
			<a v-if="otherLanguage" :href="otherLanguage.url" :lang="otherLanguage.lang" class="shrink-0 text-sm text-ink-gray-6 underline">
				{{ otherLanguage.label }}
			</a>
		</div>
		<div class="h-1 bg-surface-gray-2" role="progressbar" :aria-valuenow="progress" aria-valuemin="0" aria-valuemax="100">
			<div class="h-1 bg-surface-gray-7 transition-all" :style="{ width: `${progress}%` }" />
		</div>
	</header>
</template>

<script setup>
import FeatherIcon from "frappe-ui/src/components/FeatherIcon.vue"
import { computed } from "vue"
import { __ } from "../utils/i18n.js"

const props = defineProps({
	stages: { type: Array, required: true },
	stageIndex: { type: Number, required: true },
	progress: { type: Number, default: 0 },
	canGoBack: { type: Boolean, default: false },
	otherLanguage: { type: Object, default: null },
	// the page's width class, so that the header lines up with the content
	width: { type: String, default: "max-w-3xl" },
	homeUrl: { type: String, default: "" },
})
defineEmits(["back"])

const stage = computed(() => props.stages[props.stageIndex] || props.stages[0])
</script>
