<template>
	<div>
		<label v-if="label" :for="inputId" class="mb-1.5 block text-xs text-ink-gray-5">{{ label }}</label>
		<div class="flex flex-wrap items-center gap-1.5">
			<div
				class="flex h-7 items-center rounded border bg-surface-gray-2 px-2 focus-within:border-outline-gray-4 focus-within:bg-surface-white"
				:class="invalid ? 'border-outline-red-3' : 'border-transparent'"
			>
				<input
					:id="inputId"
					class="w-10 border-0 bg-transparent p-0 text-right text-base tabular-nums text-ink-gray-8 focus:ring-0 [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
					type="number"
					min="0"
					max="100"
					step="1"
					inputmode="numeric"
					:value="modelValue"
					:aria-invalid="invalid"
					@focus="$event.target.select()"
					@input="onInput"
				/>
				<span class="ml-0.5 text-xs text-ink-gray-5">%</span>
			</div>
			<div v-if="steps" class="flex flex-wrap gap-1" role="group" :aria-label="label">
				<button
					v-for="step in stepValues"
					:key="step"
					type="button"
					tabindex="-1"
					class="h-6 min-w-[2rem] rounded px-1.5 text-xs tabular-nums"
					:class="parsed === step ? 'bg-surface-gray-7 text-ink-white' : 'bg-surface-gray-2 text-ink-gray-6 hover:bg-surface-gray-3'"
					:aria-pressed="parsed === step"
					@click="emit('update:modelValue', step)"
				>
					{{ step }}
				</button>
			</div>
		</div>
	</div>
</template>

<script setup>
// A whole-number percentage, typed or set with one click on a step from Phamos Settings (#2407).
// Keyboard: Tab reaches only the number field, which selects its value so typing replaces it
// (or ↑/↓ by one); the steps are for the mouse
// and stay out of the tab order so the dialog keeps its few tab stops.
import { computed } from "vue"
import { usePercentSteps } from "@spa/composables/usePercentSteps.js"
import { parsePercent } from "@spa/utils/timesheetRating.js"

const props = defineProps({
	modelValue: { type: [Number, String], default: null },
	label: { type: String, default: "" },
	// Percent Billable shows no steps: 100 is the norm, lowering it stays possible by typing (#2406).
	steps: { type: Boolean, default: true },
})
const emit = defineEmits(["update:modelValue"])

const inputId = `percent-${Math.random().toString(36).slice(2, 9)}`
const stepValues = usePercentSteps()
const parsed = computed(() => parsePercent(props.modelValue))
const invalid = computed(() => props.modelValue !== "" && props.modelValue !== null && parsed.value === null)

function onInput(event) {
	const text = event.target.value
	const n = parsePercent(text)
	emit("update:modelValue", n === null ? text : n)
}
</script>

