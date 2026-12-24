<template>
	<!--
		The menus at the right of the map (PM, 2026-12-23), one card each instead of one sidebar:
		the cockpits I may open (Personal Cockpit first; they open inside Ophice), the map's tools, and
		how I see it. Each folds to a single icon and can be dragged anywhere; what is about me is on my
		own chip. The layer spans the map, so a moved menu can go anywhere on it.
	-->
	<div
		class="ophice-z-cards pointer-events-none absolute inset-0 flex gap-2 p-3"
		:class="docked ? 'flex-col items-end' : 'items-start justify-end'"
		data-testid="ophice-menus"
	>
		<!-- My timer and "Today" (#2489), in a column of their own beside the others: they keep their
		     height however many menus there are. In a meeting's tiles they come first in the one column,
		     which is as wide as the strips every meeting starts with. -->
		<div class="flex min-h-0 flex-col items-end gap-2" :class="docked ? 'max-h-full flex-shrink-0' : 'self-stretch'" data-testid="menus-first">
			<slot name="first" />
		</div>
		<div class="flex min-h-0 flex-col items-end gap-2" :class="{ 'self-stretch': !docked }">
		<FloatingMenu
			v-if="cockpits.length"
			v-slot="{ open }"
			name="cockpits"
			icon="grid"
			:title="__('Cockpits')"
			v-bind="menu('cockpits')"
			@update:size="(size) => $emit('size', 'cockpits', size)"
		>
			<nav class="flex flex-col" :class="open ? 'gap-1.5 px-2' : 'items-center'" :aria-label="__('Cockpits')" data-testid="cockpit-bar">
				<button
					v-for="(cockpit, index) in cockpits"
					:key="cockpit.route"
					type="button"
					class="ophice-side__cockpit relative flex items-center gap-3 rounded-xl p-1"
					:class="!open ? 'flex-col' : 'hover:bg-surface-gray-2'"
					:title="cockpit.title"
					:aria-label="__('Open {0}', [cockpit.title])"
					data-testid="cockpit-shortcut"
					@click="$emit('open', cockpit)"
				>
					<img :src="cockpit.logo" alt="" class="flex-shrink-0 rounded-lg" :class="index === 0 ? 'h-11 w-11' : 'h-9 w-9'" />
					<span v-if="open" class="truncate text-sm">{{ cockpit.title }}</span>
					<span v-if="openRoute === cockpit.route" class="absolute -left-0.5 top-1/2 h-1 w-1 -translate-y-1/2 rounded-full bg-ink-gray-7" />
				</button>
			</nav>
		</FloatingMenu>

		<!-- For who may build on the map: my own space, meeting areas, the background; debug. -->
		<FloatingMenu
			v-if="canClaim || canEditMap || canBuild"
			v-slot="{ open }"
			name="tools"
			icon="map"
			:title="__('Map tools')"
			v-bind="menu('tools')"
			@update:size="(size) => $emit('size', 'tools', size)"
		>
			<div class="flex flex-col gap-1" :class="open ? 'px-2' : 'items-center'" data-testid="map-tools">
				<!-- My own space (#2437): claimed once, without the map editor role. -->
				<template v-if="canClaim">
					<button
						type="button"
						class="ophice-side__row"
						:class="{ 'ophice-side__row--icon': !open }"
						:title="__('Claim my space')"
						:aria-label="!open ? __('Claim my space') : undefined"
						data-testid="claim-space-button"
						@click="$emit('claim')"
					>
						<FeatherIcon name="plus-square" class="h-4 w-4 flex-shrink-0" />
						<span v-if="open" class="truncate">{{ __("Claim my space") }}</span>
					</button>
					<p v-if="open" class="ophice-side__hint">{{ __("A piece of land of your own, next to your team. You see the spot before you confirm.") }}</p>
				</template>
				<template v-if="canEditMap || canBuild">
					<!-- Meeting areas (#2060, #2071); in your own spaces without the map editor role (#2437) -->
					<button
						type="button"
						class="ophice-side__row"
						:class="{ 'ophice-side__row--on': editingAreas, 'ophice-side__row--icon': !open }"
						:title="__('Draw and edit meeting areas, for everyone')"
						:aria-label="!open ? __('Draw and edit meeting areas, for everyone') : undefined"
						:aria-pressed="editingAreas"
						data-testid="areas-button"
						@click="$emit('areas')"
					>
						<FeatherIcon name="video" class="h-4 w-4 flex-shrink-0" />
						<span v-if="open" class="truncate">{{ editingAreas ? __("Done") : __("Meeting areas") }}</span>
					</button>
					<p v-if="open" class="ophice-side__hint">{{ __("Drag on the map to draw an area, or click corner by corner for a polygon; click an area to edit it. Everyone sees the changes.") }}</p>
				</template>
				<template v-if="canEditMap">
					<!-- Background (#2053, #2058, #2089) -->
					<button
						type="button"
						class="ophice-side__row"
						:class="{ 'ophice-side__row--icon': !open }"
						:disabled="backgroundBusy"
						:title="__('Upload an image as the background of Ophice, for everyone')"
						:aria-label="!open ? __('Upload an image as the background of Ophice, for everyone') : undefined"
						data-testid="background-button"
						@click="$emit('background')"
					>
						<FeatherIcon :name="backgroundBusy ? 'loader' : 'image'" class="h-4 w-4 flex-shrink-0" :class="{ 'animate-spin': backgroundBusy }" />
						<span v-if="open" class="truncate">{{ __("Background") }}</span>
					</button>
					<p v-if="open" class="ophice-side__hint">{{ __("Upload an image as the background of Ophice, for everyone.") }}</p>
					<button
						type="button"
						class="ophice-side__row"
						:class="{ 'ophice-side__row--on': adjustingBackground, 'ophice-side__row--icon': !open }"
						:title="__('Size and position of the background image on the grid, for everyone')"
						:aria-label="!open ? __('Size and position of the background image on the grid, for everyone') : undefined"
						:aria-pressed="adjustingBackground"
						data-testid="adjust-button"
						@click="$emit('adjust')"
					>
						<FeatherIcon name="maximize-2" class="h-4 w-4 flex-shrink-0" />
						<span v-if="open" class="truncate">{{ __("Adjust") }}</span>
					</button>
					<p v-if="open" class="ophice-side__hint">{{ __("Size and position of the background image, the grid's size and everyone's starting zoom.") }}</p>
					<template v-if="hasBackground">
						<button
							type="button"
							class="ophice-side__row"
							:class="{ 'ophice-side__row--icon': !open }"
							:disabled="backgroundBusy"
							:title="__('Remove the background, for everyone')"
							:aria-label="!open ? __('Remove the background, for everyone') : undefined"
							data-testid="remove-background-button"
							@click="$emit('remove-background')"
						>
							<FeatherIcon name="trash-2" class="h-4 w-4 flex-shrink-0" />
							<span v-if="open" class="truncate">{{ __("Remove background") }}</span>
						</button>
						<p v-if="open" class="ophice-side__hint">{{ __("Removes the background image, for everyone.") }}</p>
					</template>

					<!-- Debug (#2072): on my own screen only -->
					<Dropdown :options="debugOptions" placement="right">
						<button
							type="button"
							class="ophice-side__row"
							:class="{ 'ophice-side__row--icon': !open }"
							:title="__('Debug: simulate things on your own screen only')"
							:aria-label="!open ? __('Debug: simulate things on your own screen only') : undefined"
							data-testid="debug-menu"
						>
							<FeatherIcon name="tool" class="h-4 w-4 flex-shrink-0" />
							<span v-if="open" class="truncate">{{ __("Debug") }}</span>
						</button>
					</Dropdown>
					<p v-if="open" class="ophice-side__hint">{{ __("Simulate a beam-in or a ping, on your own screen only.") }}</p>
				</template>
			</div>
		</FloatingMenu>

		<FloatingMenu
			v-slot="{ open }"
			name="view"
			icon="eye"
			:title="__('View')"
			v-bind="menu('view')"
			@update:size="(size) => $emit('size', 'view', size)"
		>
			<div class="flex flex-col gap-1" :class="open ? 'px-2' : 'items-center'">
				<!-- Text size (#2091) -->
				<div
					class="flex items-center rounded-lg border border-outline-gray-2 p-0.5 text-xs"
					:class="!open ? 'flex-col' : 'self-start'"
					:title="__('Text size of Ophice and the cockpits in it')"
					data-testid="text-size"
				>
					<button type="button" class="ophice-zoom__button" :disabled="uiScale <= scales[0]" :title="__('Smaller text')" data-testid="text-smaller" @click="$emit('text-step', -1)">
						<span class="text-[11px] font-semibold">A−</span>
					</button>
					<button type="button" class="ophice-zoom__button tabular-nums text-ink-gray-7" :class="!open ? 'w-10 text-[10px]' : 'w-11'" :title="__('Normal text size')" data-testid="text-reset" @click="$emit('text-reset')">
						{{ Math.round(uiScale * 100) }} %
					</button>
					<button type="button" class="ophice-zoom__button" :disabled="uiScale >= scales[scales.length - 1]" :title="__('Larger text')" data-testid="text-larger" @click="$emit('text-step', 1)">
						<span class="text-sm font-semibold">A+</span>
					</button>
				</div>
				<p v-if="open" class="ophice-side__hint">{{ __("Text size of Ophice and the cockpits in it. The map has its own zoom.") }}</p>

				<!-- How to move (#2091) -->
				<p v-if="open" class="ophice-side__hint pt-1">{{ moveHint }}</p>
				<span v-else class="ophice-side__icon cursor-help" :title="moveHint" data-testid="move-hint">
					<FeatherIcon name="help-circle" class="h-4 w-4" />
				</span>
			</div>
		</FloatingMenu>
		</div>
	</div>
</template>

<script setup>
import { Dropdown, FeatherIcon } from "frappe-ui"
import { __ } from "@spa/utils/i18n.js"
import FloatingMenu from "./FloatingMenu.vue"

const props = defineProps({
	/** { cockpits, tools, view }: "icon", "strip" or "open" */
	sizes: { type: Object, required: true },
	/** In a meeting's tiles: every menu waits at the right, wherever it was dragged */
	docked: { type: Boolean, default: false },
	/** (name, element or null, moved) => void: which menu is where, for the map */
	onCard: { type: Function, default: () => {} },
	/** [{ route, title, logo }] */
	cockpits: { type: Array, default: () => [] },
	/** the cockpit loaded in the frame (a dot next to its icon) */
	openRoute: { type: String, default: "" },
	uiScale: { type: Number, default: 1 },
	scales: { type: Array, required: true },
	canEditMap: { type: Boolean, default: false },
	/** I may build in at least one space (#2437) / may still claim my own */
	canBuild: { type: Boolean, default: false },
	canClaim: { type: Boolean, default: false },
	editingAreas: { type: Boolean, default: false },
	adjustingBackground: { type: Boolean, default: false },
	hasBackground: { type: Boolean, default: false },
	backgroundBusy: { type: Boolean, default: false },
	debugOptions: { type: Array, default: () => [] },
})
defineEmits(["size", "open", "text-step", "text-reset", "areas", "claim", "background", "adjust", "remove-background"])

// One function per menu, so a render does not hand the menus new ones.
const cardOf = Object.fromEntries(["cockpits", "tools", "view"].map((name) => [name, (el, moved) => props.onCard(name, el, moved)]))
const menu = (name) => ({ size: props.sizes[name], docked: props.docked, onCard: cardOf[name] })
const moveHint = __("Move with WASD, the arrow keys or a right click on the map, Shift to go faster, Space to jump (twice: double jump, hold: fly)")
</script>

<style scoped>
.ophice-side__hint {
	padding: 0 0.5rem 0.375rem;
	font-size: 0.75rem;
	line-height: 1.35;
	color: var(--ink-gray-5);
}
.ophice-side__row {
	display: flex;
	width: 100%;
	align-items: center;
	gap: 0.5rem;
	border-radius: 0.5rem;
	padding: 0.375rem 0.5rem;
	font-size: 0.875rem;
	color: var(--ink-gray-8);
	text-align: left;
}
.ophice-side__row--icon {
	width: auto;
	justify-content: center;
	padding: 0.5rem;
}
.ophice-side__row:hover:not(:disabled) {
	background: var(--surface-gray-2);
	color: var(--ink-gray-9);
}
.ophice-side__row:disabled {
	opacity: 0.5;
}
.ophice-side__row--on,
.ophice-side__row--on:hover:not(:disabled) {
	background: var(--surface-gray-7);
	color: var(--ink-white);
}
.ophice-side__icon {
	display: flex;
	align-items: center;
	justify-content: center;
	border-radius: 0.5rem;
	padding: 0.375rem;
	color: var(--ink-gray-6);
}
.ophice-side__icon:hover {
	background: var(--surface-gray-2);
	color: var(--ink-gray-9);
}
.ophice-zoom__button {
	display: flex;
	align-items: center;
	justify-content: center;
	min-width: 1.5rem;
	height: 1.5rem;
	border-radius: 0.375rem;
	color: var(--ink-gray-7);
}
.ophice-zoom__button:hover:not(:disabled) {
	background: var(--surface-gray-2);
	color: var(--ink-gray-9);
}
.ophice-zoom__button:disabled {
	opacity: 0.4;
}
.ophice-side__cockpit {
	transition: transform 120ms ease-out;
}
.ophice-side__cockpit:hover,
.ophice-side__cockpit:focus-visible {
	transform: translateX(-3px);
}
</style>
