<template>
	<!-- One quiet line below my timer (#2494): what is off, the button that solves it, and "Not now". -->
	<div class="flex flex-wrap items-center gap-x-1 gap-y-1.5 pb-2.5" role="note" data-testid="timer-reminder">
		<span class="min-w-0 flex-1 basis-28 text-ink-gray-9">{{ text }}</span>
		<span class="flex flex-shrink-0 items-center gap-1">
			<button type="button" class="timer-reminder__button timer-reminder__button--main" :disabled="busy" data-testid="timer-reminder-act" @click="$emit('act')">{{ button }}</button>
			<button type="button" class="timer-reminder__button" :title="__('Not again today')" data-testid="timer-reminder-not-now" @click="$emit('not-now')">{{ __("Not now") }}</button>
		</span>
	</div>
</template>

<script setup>
import { __ } from "@spa/utils/i18n.js"

defineProps({
	text: { type: String, required: true },
	/** What the button does: start, pause or stop */
	button: { type: String, required: true },
	busy: { type: Boolean, default: false },
})
defineEmits(["act", "not-now"])
</script>

<style scoped>
.timer-reminder__button {
	height: 1.75rem;
	white-space: nowrap;
	border: 1px solid transparent;
	border-radius: 0.375rem;
	padding: 0 0.5rem;
	font-size: 0.8125rem;
	color: var(--ink-gray-7);
}
.timer-reminder__button:hover {
	color: var(--ink-gray-9);
	text-decoration: underline;
}
.timer-reminder__button--main,
.timer-reminder__button--main:hover {
	border-color: var(--outline-gray-3);
	background: var(--surface-white);
	font-weight: 500;
	color: var(--ink-gray-9);
	text-decoration: none;
}
.timer-reminder__button--main:hover {
	border-color: var(--outline-gray-4);
}
.timer-reminder__button:disabled {
	opacity: 0.5;
}
</style>
