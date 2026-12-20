<template>
	<div>
		<label v-if="label" :for="inputId" class="mb-1.5 block text-xs text-ink-gray-5">{{ label }}</label>
		<div class="flex items-center gap-1.5">
			<input
				:id="inputId"
				class="h-7 w-14 rounded border bg-surface-gray-2 px-2 text-right text-base tabular-nums text-ink-gray-8 focus:bg-surface-white focus:ring-0 [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
				:class="invalid ? 'border-outline-red-3' : 'border-transparent focus:border-outline-gray-4'"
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
			<span class="text-sm text-ink-gray-5" aria-hidden="true">%</span>
			<template v-if="buttons">
				<button
					v-for="direction in [-1, 1]"
					:key="direction"
					type="button"
					tabindex="-1"
					class="h-6 rounded bg-surface-gray-2 px-2 text-xs text-ink-gray-6 hover:bg-surface-gray-3 disabled:opacity-50 first-of-type:ml-1"
					:title="direction < 0 ? `−${PERCENT_NUDGE}` : `+${PERCENT_NUDGE}`"
					:disabled="parsed === (direction < 0 ? 0 : 100)"
					@click="emit('update:modelValue', nudgePercent(modelValue, direction))"
				>
					{{ direction < 0 ? __("Less") : __("More") }}
				</button>
			</template>
		</div>
	</div>
</template>

<script setup>
// A whole-number percentage, typed (#2407). Value Add also gets Less / More, 10 points per click
// (#2406); Percent Billable passes :buttons="false": 100 is the norm, lowering it stays possible by
// typing. The "%" stands outside the field, so nobody types it. Focus selects the number, so typing
// "35" replaces it (↑/↓ change it by one). The buttons are for the mouse and stay out of the tab
// order so the dialog keeps its few tab stops.
import { computed } from "vue"
import { __ } from "@spa/utils/i18n.js"
import { nudgePercent, parsePercent, PERCENT_NUDGE } from "@spa/utils/timesheetRating.js"

const props = defineProps({
	modelValue: { type: [Number, String], default: null },
	label: { type: String, default: "" },
	buttons: { type: Boolean, default: true },
})
const emit = defineEmits(["update:modelValue"])

const inputId = `percent-${Math.random().toString(36).slice(2, 9)}`
const parsed = computed(() => parsePercent(props.modelValue))
const invalid = computed(() => props.modelValue !== "" && props.modelValue !== null && parsed.value === null)

function onInput(event) {
	const text = event.target.value
	const n = parsePercent(text)
	emit("update:modelValue", n === null ? text : n)
}
</script>
