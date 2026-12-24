<template>
	<div class="space-y-1.5">
		<div :id="`${groupName}-label`" class="text-xs text-ink-gray-5">{{ __("Working Mode") }} *</div>
		<div class="grid grid-cols-2 gap-1.5" role="radiogroup" :aria-labelledby="`${groupName}-label`">
			<label
				v-for="option in options"
				:key="option.value"
				class="flex cursor-pointer items-center justify-center rounded border px-2 py-1.5 text-center text-sm leading-tight has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-outline-gray-4"
				:class="
					modelValue === option.value
						? 'border-transparent bg-surface-gray-7 font-medium text-ink-white'
						: 'border-outline-gray-2 text-ink-gray-7 hover:bg-surface-gray-2'
				"
				:title="option.description"
			>
				<input
					type="radio"
					class="sr-only"
					:name="groupName"
					:value="option.value"
					:checked="modelValue === option.value"
					@change="emit('update:modelValue', option.value)"
				/>
				{{ option.label }}
			</label>
		</div>
		<p v-if="loaded && !options.length" class="text-xs text-ink-red-4">
			{{ __("Could not load the working modes. Please reload the page.") }}
		</p>
	</div>
</template>

<script setup>
// Working Mode as a row of buttons (#2408): four values are quicker to click than a dropdown.
// Native radio inputs, so Tab enters the group and the arrow keys move inside it.
import { computed } from "vue"
import { __ } from "@spa/utils/i18n.js"
import { workingModeOptions } from "@spa/utils/workingMode.js"

const props = defineProps({
	modelValue: { type: String, default: "" },
	modes: { type: Array, default: () => [] },
	// Set once the dialog's options call has answered, so no error shows while it loads.
	loaded: { type: Boolean, default: false },
})
const emit = defineEmits(["update:modelValue"])

// Unique per dialog, so two pickers on one page never share a radio group.
const groupName = `working-mode-${Math.random().toString(36).slice(2, 10)}`
const options = computed(() => workingModeOptions(props.modes, __))
</script>
