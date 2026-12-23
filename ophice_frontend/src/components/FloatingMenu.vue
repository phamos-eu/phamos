<template>
	<!--
		One of the menus over the map (PM, 2026-12-23): a single icon, a strip of icons, or open with
		names and explanations. Dragged by its top (or by the icon), a double click there puts it back
		at the right. Size and place are remembered in this browser.
	-->
	<section
		ref="box"
		class="ophice-menu ophice-card pointer-events-auto flex flex-col overflow-hidden text-ink-gray-9"
		:class="{ 'flex-shrink-0': size === 'icon', 'min-h-0': size !== 'icon', 'w-16': size === 'strip', 'w-72': size === 'open', 'ophice-menu--dragging': dragging }"
		:style="docked ? null : style"
		:aria-label="title"
		:data-testid="`menu-${name}`"
		:data-size="size"
		data-no-pan
	>
		<button
			v-if="size === 'icon'"
			type="button"
			class="ophice-menu__handle flex h-10 min-w-10 items-center justify-center text-ink-gray-7 hover:bg-surface-gray-2 hover:text-ink-gray-9"
			:title="title"
			:aria-label="title"
			aria-expanded="false"
			data-testid="menu-icon"
			@pointerdown="docked || start($event, { onButton: true })"
			@click="isClick() && $emit('update:size', before)"
		>
			<!-- "Today" shows the running time here (#2489). -->
			<slot name="icon"><FeatherIcon :name="icon" class="h-4 w-4" /></slot>
		</button>
		<template v-else>
			<header
				class="ophice-menu__handle flex flex-shrink-0 select-none items-center"
				:class="size === 'open' ? 'gap-2 py-2 pl-3 pr-2' : 'flex-wrap justify-center pb-0.5'"
				:title="__('Drag to move, double-click to put it back')"
				data-testid="menu-handle"
				@pointerdown="docked || start($event)"
				@dblclick="$event.target.closest('button') || reset()"
			>
				<template v-if="size === 'open'">
					<FeatherIcon :name="icon" class="h-4 w-4 text-ink-gray-6" />
					<span class="min-w-0 flex-1 truncate text-sm font-semibold">{{ title }}</span>
				</template>
				<span v-else class="flex w-full justify-center pb-0.5 pt-1.5 text-ink-gray-5" aria-hidden="true">
					<span class="h-1 w-6 rounded-full bg-surface-gray-4" />
				</span>
				<button
					type="button"
					class="ophice-menu__button"
					:title="size === 'open' ? __('Only icons') : __('Names and descriptions')"
					:aria-label="size === 'open' ? __('Only icons') : __('Names and descriptions')"
					:aria-expanded="size === 'open'"
					data-testid="menu-widen"
					@click="$emit('update:size', size === 'open' ? 'strip' : 'open')"
				>
					<FeatherIcon :name="(size === 'open') === (docked || place?.x !== 'left') ? 'chevrons-right' : 'chevrons-left'" class="h-3.5 w-3.5" />
				</button>
				<button
					type="button"
					class="ophice-menu__button"
					:title="__('Fold to one icon')"
					:aria-label="__('Fold to one icon')"
					data-testid="menu-fold"
					@click="$emit('update:size', 'icon')"
				>
					<FeatherIcon name="minus" class="h-3.5 w-3.5" />
				</button>
			</header>
			<div class="min-h-0 overflow-y-auto overflow-x-hidden pb-2">
				<slot :open="size === 'open'" />
			</div>
		</template>
	</section>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue"
import { FeatherIcon } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import { useMovable } from "../composables/useMovable.js"

const props = defineProps({
	name: { type: String, required: true },
	title: { type: String, required: true },
	/** Feather icon: the whole menu when folded */
	icon: { type: String, required: true },
	/** "icon", "strip" (icons) or "open" (names too) */
	size: { type: String, required: true },
	/** Stays in its place at the right, wherever it was dragged */
	docked: { type: Boolean, default: false },
	/** (element or null, moved: bool) => void: tells the map which card is where */
	onCard: { type: Function, default: () => {} },
})
defineEmits(["update:size"])

const box = ref(null)
const { place, style, dragging, start, reset, isClick } = useMovable(`phamos_ophice_menu_${props.name}`, box, {
	onMoved: () => props.onCard(box.value, moved.value),
})
const moved = computed(() => Boolean(place.value) && !props.docked)
// The icon unfolds to the size the menu had.
const before = ref(props.size === "icon" ? "strip" : props.size)
watch(
	() => props.size,
	(size) => size !== "icon" && (before.value = size)
)
watch([box, moved], () => props.onCard(box.value, moved.value), { flush: "post" })
onBeforeUnmount(() => props.onCard(null, false))
</script>

<style scoped>
.ophice-menu {
	max-height: calc(100% - 8px);
}
.ophice-menu--dragging {
	opacity: 0.9;
	user-select: none;
}
.ophice-menu__handle {
	cursor: grab;
	touch-action: none;
}
.ophice-menu--dragging .ophice-menu__handle {
	cursor: grabbing;
}
.ophice-menu__button {
	display: flex;
	align-items: center;
	justify-content: center;
	width: 1.5rem;
	height: 1.5rem;
	border-radius: 0.375rem;
	color: var(--ink-gray-6);
}
.ophice-menu__button:hover {
	background: var(--surface-gray-2);
	color: var(--ink-gray-9);
}
</style>
