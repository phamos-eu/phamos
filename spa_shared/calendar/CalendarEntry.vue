<template>
	<!-- One appointment in the grid. Free time has a dashed edge and no fill, a cancelled one is
	     struck through, a private one carries a lock. -->
	<button
		type="button"
		data-list-item
:data-entry="item.entry.id"
		class="calendar-entry flex min-w-0 overflow-hidden rounded px-1 text-left text-xs leading-tight text-ink-gray-9 focus:outline-none focus-visible:z-10 focus-visible:ring-2 focus-visible:ring-outline-gray-4"
		:class="[
			oneLine ? (item.allDay ? 'items-center' : 'flex-wrap content-start gap-x-1 gap-y-10') : 'flex-col py-0.5',
			item.entry.free ? 'is-free' : '',
			item.entry.cancelled ? 'opacity-60' : '',
			selected ? 'z-10 ring-2 ring-outline-gray-4' : '',
			['draft', 'sending'].includes(item.entry.state) ? 'is-on-its-way' : '',
			movable ? 'touch-manipulation' : '',
		]"
		:style="{ '--entry-color': item.color }"
		:title="label"
		:aria-label="label"
		:aria-expanded="selected"
	>
		<span class="flex min-w-0 max-w-full items-start gap-1 font-medium" :class="item.entry.cancelled ? 'line-through' : ''">
			<FeatherIcon v-if="needsMe" name="alert-circle" class="mt-px h-3 w-3 flex-none text-ink-red-4" />
			<FeatherIcon v-if="item.entry.private" name="lock" class="mt-px h-3 w-3 flex-none" />
			<span :class="oneLine ? 'truncate' : 'min-w-0'">{{ title }}</span>
		</span>
		<!-- on one line the time wraps out of sight when the title needs the room -->
		<span v-if="!item.allDay" class="flex-none tabular-nums text-ink-gray-6">{{ hourMinute(item.start) }}</span>
		<span v-if="!oneLine && item.entry.location" class="max-w-full flex-none truncate text-ink-gray-6">{{ item.entry.location }}</span>
		<!-- the lower edge changes the length (#2483) -->
		<span v-if="movable && !item.allDay" data-resize class="absolute inset-x-0 bottom-0 h-1.5 cursor-ns-resize" />
	</button>
</template>

<script setup>
import { computed } from "vue"
import { FeatherIcon } from "frappe-ui"
import { entryFlags, entryTitle, hourMinute, stateText, whenText } from "./text.js"

const props = defineProps({
	item: { type: Object, required: true },
	selected: { type: Boolean, default: false },
	oneLine: { type: Boolean, default: false },
	/** can be dragged to another time */
	movable: { type: Boolean, default: false },
})

const title = computed(() => entryTitle(props.item.entry))
const needsMe = computed(() => {
	const { state, sync_error } = props.item.entry
	return state ? ["asking", "failed"].includes(state) : Boolean(sync_error)
})
const label = computed(() =>
	[title.value, props.item.person, whenText(props.item), props.item.entry.location, ...entryFlags(props.item.entry), stateText(props.item.entry)]
		.filter(Boolean)
		.join(" · ")
)
</script>

<style scoped>
.calendar-entry {
	border-left: 3px solid var(--entry-color);
	background: color-mix(in srgb, var(--entry-color) 18%, var(--surface-white));
}
.calendar-entry:hover {
	background: color-mix(in srgb, var(--entry-color) 28%, var(--surface-white));
}
.calendar-entry.is-on-its-way {
	opacity: 0.7;
}
.calendar-entry.is-free {
	border: 1px dashed var(--entry-color);
	border-left: 3px solid var(--entry-color);
	background: var(--surface-white);
}
</style>
