<template>
	<!-- A module or app in stages B and C (#2246). Catalog texts are shown as text, never as HTML. -->
	<li
		class="flex flex-col gap-3 rounded-lg border p-4"
		:class="chosen ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2 bg-surface-white'"
	>
		<button type="button" class="flex w-full items-start gap-3 text-left" :aria-pressed="chosen" @click="$emit('toggle')">
			<span
				class="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded border"
				:class="chosen ? 'border-outline-gray-5 bg-surface-gray-7 text-ink-white' : 'border-outline-gray-4'"
				aria-hidden="true"
			>
				<FeatherIcon v-if="chosen" name="check" class="h-3.5 w-3.5" />
			</span>
			<span class="min-w-0 flex-1">
				<span class="flex items-baseline justify-between gap-2">
					<span class="text-base font-semibold text-ink-gray-9">{{ module.title }}</span>
					<kbd v-if="shortcut" class="hidden shrink-0 rounded border border-outline-gray-2 px-1 text-xs text-ink-gray-5 sm:inline">
						{{ shortcut }}
					</kbd>
				</span>
				<span v-if="module.short_description" class="mt-1 block text-sm text-ink-gray-6">{{ module.short_description }}</span>
			</span>
		</button>

		<div v-if="module.popularity || partners.length" class="flex flex-col gap-1 pl-8 text-sm text-ink-gray-5">
			<span v-if="module.popularity">
				{{ module.popularity }}<template v-if="module.popularity_count != null"> ({{ module.popularity_count }})</template>
			</span>
			<span v-if="partners.length">{{ __("Works best together with: {0}", [partners.join(", ")]) }}</span>
		</div>

		<label v-if="chosen" class="flex flex-col gap-1 pl-8 text-sm text-ink-gray-7">
			{{ __("How far?") }}
			<select
				class="form-select rounded border-outline-gray-2 bg-surface-white text-base text-ink-gray-9"
				:value="level"
				@change="$emit('level', Number($event.target.value))"
			>
				<option v-for="value in LEVELS" :key="value" :value="value">{{ levelLabels[value] }}</option>
			</select>
		</label>

		<div v-for="hint in hints" :key="hint.module" class="ml-8 rounded border border-outline-gray-2 bg-surface-white p-3 text-sm">
			<p class="text-ink-gray-8">
				{{ __("Usually needs {0} ({1})", [hint.title, hint.strength_label]) }}
				<button
					v-if="hint.reason"
					type="button"
					class="text-ink-gray-6 underline"
					:aria-expanded="openReason === hint.module"
					@click="openReason = openReason === hint.module ? null : hint.module"
				>
					{{ __("Why?") }}
				</button>
			</p>
			<p v-if="openReason === hint.module" class="mt-1 text-ink-gray-6">{{ hint.reason }}</p>
			<Button class="mt-2" size="sm" @click="$emit('add', hint.module)">{{ __("Add {0}", [hint.title]) }}</Button>
		</div>
	</li>
</template>

<script setup>
import Button from "frappe-ui/src/components/Button/Button.vue"
import FeatherIcon from "frappe-ui/src/components/FeatherIcon.vue"
import { computed, ref } from "vue"
import { __ } from "../utils/i18n.js"
import { LEVELS } from "./model.js"

const props = defineProps({
	module: { type: Object, required: true },
	chosen: { type: Boolean, default: false },
	level: { type: Number, default: 4 },
	levelLabels: { type: Object, required: true },
	// titles of all catalog entries by name, for "Works best together with"
	titles: { type: Object, default: () => ({}) },
	// what this module usually needs and is not chosen (model.dependencyHints)
	hints: { type: Array, default: () => [] },
	shortcut: { type: [Number, String], default: null },
})
defineEmits(["toggle", "level", "add"])

const openReason = ref(null)
const partners = computed(() => (props.module.dependencies || []).map((dep) => props.titles[dep.module] || dep.module))
</script>
