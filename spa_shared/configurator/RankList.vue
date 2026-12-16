<template>
	<!-- The ranking of stage E (#2382): the options as a stack, most important on top. Drag a row by its grip
	     (mouse or touch, pointer events, so it works on phones too) or move it with its ↑/↓ buttons; with the grip
	     focused, ↑/↓ move the row. Nothing counts as answered until the visitor moves a row or confirms the
	     order shown: the default order is never taken as their answer. -->
	<div class="flex flex-col gap-3">
		<p class="text-sm text-ink-gray-6">{{ __("Drag them into order, the most important on top.") }}</p>
		<ol ref="listEl" class="flex flex-col gap-2" :aria-label="label">
			<li
				v-for="(key, index) in rows"
				:key="key"
				:data-key="key"
				class="flex items-center gap-3 rounded-lg border p-3 transition-shadow"
				:class="[
					set ? 'border-outline-gray-5 bg-surface-gray-2' : 'border-outline-gray-2 bg-surface-white',
					dragging === key ? 'relative z-10 shadow-lg' : '',
				]"
				:style="dragging === key ? { transform: `translateY(${offset}px)` } : null"
			>
				<button
					type="button"
					class="flex h-9 w-9 shrink-0 cursor-grab touch-none items-center justify-center rounded text-ink-gray-5 hover:bg-surface-gray-3 active:cursor-grabbing"
					:aria-label="__('Move {0}: use the up and down arrow keys', [labelOf(key)])"
					@pointerdown="startDrag($event, key)"
					@keydown.up.prevent="move(index, index - 1, true)"
					@keydown.down.prevent="move(index, index + 1, true)"
				>
					<FeatherIcon name="menu" class="h-4 w-4" />
				</button>
				<span
					class="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border text-sm font-semibold"
					:class="set ? 'border-outline-gray-5 bg-surface-gray-7 text-ink-white' : 'border-outline-gray-4 text-ink-gray-5'"
					aria-hidden="true"
				>
					{{ index + 1 }}
				</span>
				<span class="flex-1 text-base font-medium text-ink-gray-9">{{ labelOf(key) }}</span>
				<span class="flex shrink-0 gap-1">
					<button
						type="button"
						class="flex h-9 w-9 items-center justify-center rounded border border-outline-gray-2 text-ink-gray-6 hover:bg-surface-gray-3 disabled:opacity-30"
						:disabled="index === 0"
						:aria-label="__('Move {0} up', [labelOf(key)])"
						@click="move(index, index - 1)"
					>
						<FeatherIcon name="arrow-up" class="h-4 w-4" />
					</button>
					<button
						type="button"
						class="flex h-9 w-9 items-center justify-center rounded border border-outline-gray-2 text-ink-gray-6 hover:bg-surface-gray-3 disabled:opacity-30"
						:disabled="index === rows.length - 1"
						:aria-label="__('Move {0} down', [labelOf(key)])"
						@click="move(index, index + 1)"
					>
						<FeatherIcon name="arrow-down" class="h-4 w-4" />
					</button>
				</span>
			</li>
		</ol>
		<div class="flex flex-wrap items-center gap-3 text-sm" aria-live="polite">
			<template v-if="set">
				<span class="text-ink-gray-7">{{ __("Your order: {0}", [rows.map(labelOf).join(" › ")]) }}</span>
			</template>
			<template v-else>
				<span class="text-ink-gray-5">{{ __("Not sorted yet.") }}</span>
				<Button size="sm" @click="emit('update', rows.join(','))">{{ __("This order is right") }}</Button>
			</template>
		</div>
	</div>
</template>

<script setup>
import Button from "frappe-ui/src/components/Button/Button.vue"
import FeatherIcon from "frappe-ui/src/components/FeatherIcon.vue"
import { computed, nextTick, onBeforeUnmount, ref } from "vue"
import { __ } from "../utils/i18n.js"
import { moveItem, shownOrder } from "./model.js"

const props = defineProps({
	// [{value, label}] in the screen's order
	options: { type: Array, required: true },
	// the stored ranking, "budget,time,scope", or "" when not answered yet
	value: { type: String, default: "" },
	label: { type: String, default: "" },
})
const emit = defineEmits(["update"])

const keys = computed(() => props.options.map((option) => option.value))
const set = computed(() => Boolean(props.value))
const rows = computed(() => shownOrder(props.value, keys.value))
const labelOf = (key) => props.options.find((option) => option.value === key)?.label || key
const listEl = ref(null)

/** Move the row at `from` to `to` and store the whole order. */
async function move(from, to, keepFocus = false) {
	if (to < 0 || to >= rows.value.length) return
	const key = rows.value[from]
	emit("update", moveItem(rows.value, from, to).join(","))
	if (!keepFocus) return
	// the row is re-rendered in its new place: keep the keyboard on its grip
	await nextTick()
	listEl.value?.querySelector(`li[data-key="${key}"] button`)?.focus()
}

// Dragging: the slots' middles are measured once at the start. The row's middle follows the pointer, it takes
// the slot whose middle is nearest, and is drawn shifted from that slot, so a fast drag lands in one go.
const dragging = ref("")
const offset = ref(0)
let drag = null

function startDrag(event, key) {
	if (event.button !== 0) return
	event.preventDefault()
	const middles = [...(listEl.value?.children || [])].map((li) => {
		const box = li.getBoundingClientRect()
		return box.top + box.height / 2
	})
	const from = rows.value.indexOf(key)
	drag = { pointer: event.pointerId, startY: event.clientY, middles, from, order: rows.value, at: from }
	dragging.value = key
	offset.value = 0
	// On window, not the grip: Vue moves the row in the DOM while it is dragged, and a moved element loses
	// its pointer capture, so the grip would stop getting the moves.
	window.addEventListener("pointermove", onDrag)
	window.addEventListener("pointerup", endDrag)
	window.addEventListener("pointercancel", endDrag)
}

function onDrag(event) {
	if (!drag || event.pointerId !== drag.pointer) return
	const middle = drag.middles[drag.from] + event.clientY - drag.startY
	let at = 0
	drag.middles.forEach((slot, index) => {
		if (Math.abs(slot - middle) < Math.abs(drag.middles[at] - middle)) at = index
	})
	if (at !== drag.at) {
		drag.at = at
		emit("update", moveItem(drag.order, drag.from, at).join(","))
	}
	offset.value = middle - drag.middles[at]
}

function endDrag(event) {
	if (drag && event && event.pointerId !== drag.pointer) return
	window.removeEventListener("pointermove", onDrag)
	window.removeEventListener("pointerup", endDrag)
	window.removeEventListener("pointercancel", endDrag)
	drag = null
	dragging.value = ""
	offset.value = 0
}

// leaving the screen mid-drag (Esc, back) must not leave listeners behind
onBeforeUnmount(() => endDrag())
</script>
