<template>
	<!-- Ask one person for (more) access with one click (#2481), or that I have asked. -->
	<span v-if="person.row?.requested" class="flex-none text-xs text-ink-gray-6">{{ __("Asked") }}</span>
	<button
		v-else-if="label"
		type="button"
		class="max-w-full rounded bg-surface-gray-3 px-1.5 py-0.5 text-xs text-ink-gray-8 hover:bg-surface-gray-4 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-4 disabled:opacity-60"
		:class="wrap ? '' : 'truncate'"
		:title="`${label}: ${person.label}`"
		:disabled="Boolean(asking)"
		data-testid="ask-access"
		@click.stop="emit('ask')"
	>
		{{ asking === person.id ? __("Asking…") : label }}
	</button>
</template>

<script setup>
import { computed } from "vue"
import { __ } from "@spa/utils/i18n.js"
import { askLabel } from "./sharing.js"

const props = defineProps({
	/** from `shownPeople`; `row` is what the server said */
	person: { type: Object, required: true },
	/** id of the person who is being asked right now */
	asking: { type: String, default: "" },
	wrap: { type: Boolean, default: true },
})
const emit = defineEmits(["ask"])

const label = computed(() => (props.person.row ? askLabel(props.person.row) : ""))
</script>
