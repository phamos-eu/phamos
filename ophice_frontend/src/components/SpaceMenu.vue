<template>
	<!-- What a team's or department's space offers when its name is clicked (#2482): its calendar. -->
	<div
		ref="root"
		class="fixed w-56 rounded-lg border border-outline-gray-2 bg-surface-white p-1 text-sm text-ink-gray-9 shadow-xl"
		:style="position"
		role="menu"
		:aria-label="name"
		data-testid="space-menu"
		@keydown="onKeydown"
	>
		<p class="truncate px-2 py-1 text-xs text-ink-gray-6" :title="name">{{ name }}</p>
		<button
			ref="first"
			type="button"
			role="menuitem"
			class="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left hover:bg-surface-gray-2 focus:outline-none focus-visible:bg-surface-gray-2"
			data-testid="space-menu-calendar"
			@click="$emit('calendar')"
		>
			<FeatherIcon name="calendar" class="h-4 w-4 text-ink-gray-6" />
			{{ __("Calendar") }}
		</button>
	</div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from "vue"
import { FeatherIcon } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"

const props = defineProps({
	name: { type: String, required: true },
	/** The space's name on the map: its rectangle in the window */
	at: { type: Object, required: true },
})
const emit = defineEmits(["close", "calendar"])

const WIDTH = 224
const HEIGHT = 72
const root = ref(null)
const first = ref(null)
// Under the name, kept inside the window.
const position = computed(() => ({
	left: `${Math.max(8, Math.min(window.innerWidth - WIDTH - 8, props.at.left))}px`,
	top: `${Math.max(8, Math.min(window.innerHeight - HEIGHT - 8, props.at.bottom + 4))}px`,
}))

function onPointerDown(event) {
	if (!root.value?.contains(event.target)) emit("close")
}
const close = () => emit("close")
/** Walking on, or leaving with Tab, closes it too: the name it belongs to moves away. */
function onKeydown(event) {
	if (event.key === "Escape") {
		event.preventDefault()
		event.stopPropagation()
		close()
	} else if (event.key === "Tab" || event.key.startsWith("Arrow")) close()
}
onMounted(() => {
	first.value?.focus()
	window.addEventListener("pointerdown", onPointerDown, true)
	window.addEventListener("wheel", close, { passive: true })
})
onBeforeUnmount(() => {
	window.removeEventListener("pointerdown", onPointerDown, true)
	window.removeEventListener("wheel", close)
})
</script>
