<template>
	<!--
		Where a step of the timer (start, pause, stop, break) shows: as a dialog in the cockpits, or
		right below the timer when it sits in a card (Ophice's "Today" menu): there nothing may open
		on top of the page (PM, 2026-12-23). TimerControl provides `timerInline`.
	-->
	<section
		v-if="inline && modelValue"
		ref="panel"
		class="w-full space-y-3 rounded-lg border border-outline-gray-2 p-2.5"
		:aria-label="options.title"
		data-testid="timer-panel"
		@keydown.esc.stop.prevent="emit('update:modelValue', false)"
	>
		<div class="text-sm font-medium text-ink-gray-9">{{ options.title }}</div>
		<slot name="body-content" />
	</section>
	<Dialog v-else-if="!inline" :model-value="modelValue" :options="options" @update:model-value="emit('update:modelValue', $event)">
		<template #body-content><slot name="body-content" /></template>
	</Dialog>
</template>

<script setup>
import { inject, nextTick, ref, watch } from "vue"

const props = defineProps({
	modelValue: { type: Boolean, default: false },
	/** As frappe-ui's Dialog: { title, size } */
	options: { type: Object, default: () => ({}) },
})
const emit = defineEmits(["update:modelValue"])

const inline = inject("timerInline", false)
const panel = ref(null)

// The keyboard goes to the first text that is still empty, else to the button that does it.
watch(
	() => props.modelValue,
	async (open) => {
		if (!inline || !open) return
		await nextTick()
		const texts = [...(panel.value?.querySelectorAll('input[type="text"], textarea') || [])]
		const target = texts.find((el) => !el.value) || panel.value?.querySelector('button[type="submit"]')
		target?.focus({ preventScroll: true })
		panel.value?.scrollIntoView({ block: "nearest" })
	}
)
</script>
