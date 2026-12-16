<template>
	<!-- "How well must it fit your way of working?" (#2376): one row per chosen module or app, four choices,
	     nothing selected. Native radio groups: Tab moves between rows, arrow keys between choices; 1–4 choose in the
	     row that has the focus. -->
	<div class="flex flex-col gap-3">
		<p v-if="!modules.length" class="text-base text-ink-gray-6">{{ __("Choose modules or apps first; then you can say how well each must fit.") }}</p>
		<ul v-else class="flex flex-col divide-y divide-outline-gray-2 rounded-lg border border-outline-gray-2 bg-surface-white">
			<li v-for="(entry, row) in modules" :key="entry.module" class="flex flex-col gap-2 p-3 lg:flex-row lg:items-center lg:gap-4">
				<fieldset class="contents">
					<legend :id="`fit-${row}`" class="w-full text-base font-semibold text-ink-gray-9 lg:w-48 lg:shrink-0">{{ entry.title }}</legend>
					<div class="grid flex-1 grid-cols-2 gap-1 sm:grid-cols-4" role="radiogroup" :aria-labelledby="`fit-${row}`">
						<label
							v-for="option in options"
							:key="option.value"
							class="flex cursor-pointer flex-col rounded border px-2 py-1.5 text-sm focus-within:ring-2 focus-within:ring-outline-gray-4"
							:class="entry.fit === option.value ? 'border-outline-gray-5 bg-surface-gray-2 text-ink-gray-9' : 'border-outline-gray-2 text-ink-gray-7'"
							:title="option.help"
						>
							<input
								:ref="(el) => setInput(row, option.value, el)"
								type="radio"
								class="sr-only"
								:name="`fit-${entry.module}`"
								:value="option.value"
								:checked="entry.fit === option.value"
								@focus="focusedRow = row"
								@change="$emit('fit', entry.module, option.value)"
							/>
							<span class="font-medium">{{ option.label }}</span>
							<span v-if="option.help" class="text-xs text-ink-gray-5">{{ option.help }}</span>
						</label>
					</div>
				</fieldset>
			</li>
		</ul>
	</div>
</template>

<script setup>
import { ref } from "vue"
import { __ } from "../utils/i18n.js"
import { FITS, NOT_SURE } from "./model.js"

const props = defineProps({
	// [{module, title, fit}] in catalog order
	modules: { type: Array, default: () => [] },
})
const emit = defineEmits(["fit"])

// "Not sure" is kept on the page (so it shows as chosen) and stored as "" on the server: the range stays wide.
const options = [
	{ value: FITS[0], label: __("Standard is fine"), help: __("We work the way ERPNext works") },
	{ value: FITS[1], label: __("Adapted"), help: __("Our own fields, print formats, approvals") },
	{ value: FITS[2], label: __("Built for us"), help: __("Special processes, own developments or connections") },
	{ value: NOT_SURE, label: __("Not sure"), help: "" },
]

const focusedRow = ref(0)
const inputs = {}

function setInput(row, value, el) {
	inputs[`${row}:${value}`] = el
}

/** 1–4 from the page's keyboard handler: that choice in the row with the focus. */
function choose(index) {
	const option = options[index]
	const entry = props.modules[focusedRow.value]
	if (!option || !entry) return
	emit("fit", entry.module, option.value)
	inputs[`${focusedRow.value}:${option.value}`]?.focus?.()
}

defineExpose({ choose })
</script>
